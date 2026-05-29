from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from agent_with_fuctinality import app as agent_app
from observability.context import bind_request_context
from observability.logging_config import get_logger
from observability.tracing import trace_observation, update_observation
from service.redis_service import get_history, save_message, get_all_sessions
from service.agent_node import clean_text as clean_response_text

from service.auth_service import get_current_user
from database.models import UserModel


router = APIRouter(prefix="/agent", tags=["Agent"])
logger = get_logger(__name__)


class QueryRequest(BaseModel):
    session_id: str
    query: str


class QueryResponse(BaseModel):
    session_id: str
    user_id: int
    input: str
    next: str | None = None
    context: list | None = None
    output: str | None = None


def make_chat_key(user_id: int, session_id: str) -> str:
    return f"user:{user_id}:session:{session_id}"


@router.post("/ask", response_model=QueryResponse)
def ask_agent(
    request: QueryRequest,
    current_user: UserModel = Depends(get_current_user)
):
    bind_request_context(user_id=current_user.id, session_id=request.session_id)
    try:
        chat_key = make_chat_key(current_user.id, request.session_id)

        history = get_history(chat_key)

        with trace_observation(
            "agent.ask",
            as_type="span",
            input_data={"query": request.query},
            metadata={"user_id": current_user.id, "session_id": request.session_id},
        ) as span:
            result = agent_app.invoke({
                "input": request.query,
                "history": history,
                "user_id": current_user.id,
                "email": current_user.email,
                "session_id": request.session_id,
            })
            update_observation(
                span,
                output={
                    "next": result.get("next"),
                    "context_count": len(result.get("context", []) or []),
                },
            )

        output = clean_response_text(result.get("output", ""))

        context = [
            clean_response_text(item)
            for item in result.get("context", [])
            if clean_response_text(item)
        ]

        save_message(
            chat_key=chat_key,
            user_query=request.query,
            ai_response=output
        )

        return {
            "session_id": request.session_id,
            "user_id": current_user.id,
            "input": result.get("input", request.query),
            "next": result.get("next"),
            "context": context,
            "output": output,
        }

    except Exception as e:
        logger.exception(
            "agent_ask_failed",
            extra={"user_id": current_user.id, "session_id": request.session_id},
        )
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/history/{session_id}")
def get_chat_history(
    session_id: str,
    current_user: UserModel = Depends(get_current_user)
):
    bind_request_context(user_id=current_user.id, session_id=session_id)
    try:
        chat_key = make_chat_key(current_user.id, session_id)

        history = get_history(chat_key)

        return {
            "session_id": session_id,
            "user_id": current_user.id,
            "email": current_user.email,
            "history": history,
            "total_messages": len(history)
        }

    except Exception as e:
        logger.exception(
            "agent_history_failed",
            extra={"user_id": current_user.id, "session_id": session_id},
        )
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/history")
def get_all_chat_history(
    current_user: UserModel = Depends(get_current_user)
):
    bind_request_context(user_id=current_user.id)
    try:
        data = get_all_sessions()

        user_prefix = f"user:{current_user.id}:session:"

        user_sessions = []

        for key, value in data.items():
            if not key.startswith(user_prefix):
                continue

            session_id = key.replace(user_prefix, "", 1)
            last_message = value[-1] if value else {}
            preview = (
                last_message.get("user_query")
                or last_message.get("user")
                or "New chat"
            )

            user_sessions.append({
                "session_id": session_id,
                "preview": preview,
                "total_messages": len(value),
                "history": value,
            })

        return {
            "user_id": current_user.id,
            "email": current_user.email,
            "total_sessions": len(user_sessions),
            "sessions": user_sessions
        }

    except Exception as e:
        logger.exception("all_agent_history_failed", extra={"user_id": current_user.id})
        raise HTTPException(status_code=500, detail=str(e))
