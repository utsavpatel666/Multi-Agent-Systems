from contextvars import ContextVar


request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
user_id_var: ContextVar[str | None] = ContextVar("user_id", default=None)
session_id_var: ContextVar[str | None] = ContextVar("session_id", default=None)


def bind_request_context(
    request_id: str | None = None,
    user_id: str | int | None = None,
    session_id: str | None = None,
) -> None:
    if request_id is not None:
        request_id_var.set(str(request_id))
    if user_id is not None:
        user_id_var.set(str(user_id))
    if session_id is not None:
        session_id_var.set(str(session_id))


def get_context() -> dict:
    return {
        "request_id": request_id_var.get(),
        "user_id": user_id_var.get(),
        "session_id": session_id_var.get(),
    }

