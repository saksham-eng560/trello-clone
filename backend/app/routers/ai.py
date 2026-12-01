from fastapi import APIRouter, Depends

from app.ai import board_assistant
from app.auth import CurrentUser
from app.db import SessionDep
from app.ratelimit import limit
from app.schemas import AskBody, AskOut, IdPath

router = APIRouter(prefix="/boards", tags=["ai"])


@router.post(
    "/{board_id}/ai",
    response_model=AskOut,
    dependencies=[
        Depends(limit("ai", attempts=10)),  # per person
        Depends(limit("ai-all", attempts=300, window=24 * 3600, per_client=False)),  # whole app
    ],
)
def ask_about_board(board_id: IdPath, body: AskBody, user: CurrentUser, session: SessionDep):
    """Summarize the board (no question) or answer a question about it."""
    result = board_assistant.invoke(
        {"board_id": board_id, "user_id": user.id, "question": body.question},
        config={"configurable": {"session": session}},
    )
    return {"reply": result["reply"], "kind": result["kind"]}
