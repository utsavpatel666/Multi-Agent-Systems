from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.concurrency import run_in_threadpool
from jose import JWTError, jwt

from agent_with_fuctinality import app as agent_app
from database.models import UserModel
from observability.context import bind_request_context
from observability.logging_config import get_logger
from observability.tracing import trace_observation, update_observation
from service.auth_service import ALGORITHM, SECRET_KEY, get_current_user
from service.agent_node import clean_text as clean_response_text
from service.redis_service import get_history, save_message
from service.websocket_service import manager, send_agent_response, send_agent_status

router = APIRouter(tags=["WebSocket"])
logger = get_logger(__name__)


def make_chat_key(user_id: str, session_id: str) -> str:
    return f"user:{user_id}:session:{session_id}"


def verify_websocket_token(token: str) -> dict | None:
    """Verify the same access token issued by /auth/login."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("sub")
        user_id = payload.get("user_id")
        token_type = payload.get("type")

        if not email or user_id is None or token_type != "access":
            return None

        return {
            "user_id": str(user_id),
            "email": email,
            "display_name": email.split("@", 1)[0],
        }
    except JWTError as e:
        logger.warning("websocket_token_verification_failed", extra={"error": str(e)})
        return None


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, token: str = ""):
    """
    WebSocket endpoint for real-time agent and RAG updates.

    Connect with: ws://localhost:8010/ws?token=<ACCESS_TOKEN>
    """
    user_data = verify_websocket_token(token)
    if not user_data:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid token")
        return

    user_id = user_data["user_id"]
    display_name = user_data["display_name"]

    await manager.connect(websocket, user_id)

    try:
        await websocket.send_json({
            "type": "connection_established",
            "message": f"Welcome {display_name}!",
            "timestamp": datetime.now().isoformat(),
            "user_id": user_id,
        })

        while True:
            try:
                data = await websocket.receive_json()
            except ValueError:
                await websocket.send_json({
                    "type": "error",
                    "message": "Invalid JSON message",
                    "timestamp": datetime.now().isoformat(),
                })
                continue

            message_type = data.get("type")

            if message_type == "ping":
                await websocket.send_json({
                    "type": "pong",
                    "timestamp": datetime.now().isoformat(),
                })

            elif message_type == "agent_request":
                query = data.get("query") or data.get("request")
                session_id = data.get("session_id")

                if not query or not session_id:
                    await websocket.send_json({
                        "type": "error",
                        "message": "agent_request requires session_id and query",
                        "timestamp": datetime.now().isoformat(),
                    })
                    continue

                bind_request_context(user_id=user_id, session_id=session_id)
                logger.info(
                    "websocket_agent_request",
                    extra={"user_id": user_id, "session_id": session_id},
                )
                await send_agent_status(user_id, "processing", {
                    "session_id": session_id,
                    "query": query,
                })

                try:
                    chat_key = make_chat_key(user_id, session_id)
                    history = get_history(chat_key)

                    with trace_observation(
                        "websocket.agent_request",
                        as_type="span",
                        input_data={"query": query},
                        metadata={"user_id": user_id, "session_id": session_id},
                    ) as span:
                        result = await run_in_threadpool(
                            agent_app.invoke,
                            {
                                "input": query,
                                "history": history,
                                "user_id": int(user_id),
                                "email": user_data["email"],
                                "session_id": session_id,
                            },
                        )
                        update_observation(
                            span,
                            output={"context_count": len(result.get("context", []) or [])},
                        )

                    output = clean_response_text(result.get("output", ""))
                    context = [
                        clean_response_text(item)
                        for item in result.get("context", [])
                        if clean_response_text(item)
                    ]

                    save_message(
                        chat_key=chat_key,
                        user_query=query,
                        ai_response=output,
                    )

                    await send_agent_response(user_id, {
                        "session_id": session_id,
                        "user_id": int(user_id),
                        "input": result.get("input", query),
                        "next": result.get("next"),
                        "context": context,
                        "output": output,
                    })
                except Exception as e:
                    logger.exception(
                        "websocket_agent_error",
                        extra={"user_id": user_id, "session_id": session_id},
                    )
                    await websocket.send_json({
                        "type": "error",
                        "message": str(e),
                        "timestamp": datetime.now().isoformat(),
                    })

            elif message_type == "rag_query":
                logger.info("websocket_rag_query", extra={"user_id": user_id})
                await send_agent_status(user_id, "querying_rag", {
                    "query": data.get("query"),
                })

            elif message_type == "custom":
                logger.info("websocket_custom_message", extra={"user_id": user_id})
                await websocket.send_json({
                    "type": "custom_echo",
                    "message": data.get("message"),
                    "timestamp": datetime.now().isoformat(),
                })

            else:
                await websocket.send_json({
                    "type": "error",
                    "message": f"Unsupported message type: {message_type}",
                    "timestamp": datetime.now().isoformat(),
                })

    except WebSocketDisconnect:
        await manager.disconnect(user_id, websocket)
        logger.info("websocket_disconnected", extra={"user_id": user_id})
    except Exception as e:
        logger.exception("websocket_error", extra={"user_id": user_id, "error": str(e)})
        await manager.disconnect(user_id, websocket)


@router.get("/ws/active-users")
def get_active_users(current_user: UserModel = Depends(get_current_user)):
    """
    Get list of currently active WebSocket users.
    Protected endpoint: requires authentication.
    """
    active_users = manager.get_active_users()
    return {
        "status": "success",
        "active_users": active_users,
        "count": len(active_users),
    }


@router.get("/ws/user-connections/{user_id}")
def get_user_connections(
    user_id: str,
    current_user: UserModel = Depends(get_current_user),
):
    """
    Get number of active WebSocket connections for the current user.
    Protected endpoint: requires authentication.
    """
    if str(current_user.id) != str(user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unauthorized",
        )

    connection_count = manager.get_user_connection_count(user_id)
    return {
        "status": "success",
        "user_id": str(user_id),
        "active_connections": connection_count,
    }
