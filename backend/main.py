import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes.agent_respons import router as agent_routes
from api.routes.auth_routes import router as auth_routes
from api.routes.document import router as document_routes
from api.routes.websocket_routes import router as websocket_routes
from database.db import Base, engine
from observability import (
    ObservabilityMiddleware,
    configure_logging,
    metrics_response,
    setup_opentelemetry,
)


configure_logging()

app = FastAPI(
    title="Multi-Agent + RAG API",
    version="2.0.0",
)

Base.metadata.create_all(bind=engine)

app.add_middleware(ObservabilityMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

setup_opentelemetry(app)

app.include_router(auth_routes)
app.include_router(agent_routes)
app.include_router(document_routes)
app.include_router(websocket_routes)


@app.get("/metrics", include_in_schema=False)
def metrics():
    return metrics_response()


@app.get("/")
def home():
    return {
        "message": "API is running",
        "docs": "http://127.0.0.1:8010/docs",
        "routes": [
            "/auth/register",
            "/auth/login",
            "/auth/refresh",
            "/auth/me",
            "/auth/delete-account",
            "/agent/ask",
            "/agent/history",
            "/agent/history/{session_id}",
            "/document/upload",
            "/document/files",
            "/document/query",
            "/document/health",
            "/ws (WebSocket - connect with token)",
            "/ws/active-users",
            "/ws/user-connections/{user_id}",
            "/metrics",
        ],
    }


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8010, reload=True)
