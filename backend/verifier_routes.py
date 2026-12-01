"""POST /api/check_step - include in main.py with:

    from verifier_routes import router as verifier_router
    app.include_router(verifier_router)
"""
from fastapi import APIRouter
from pydantic import BaseModel

import verifier

router = APIRouter(prefix="/api")


class CheckStepIn(BaseModel):
    problem_id: str | int | None = None
    previous: str
    current: str


@router.post("/check_step")
def check_step(body: CheckStepIn):
    return verifier.check_step(body.previous, body.current)
