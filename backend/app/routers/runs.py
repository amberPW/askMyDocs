"""Cooperative cancellation endpoint for in-flight streaming runs."""

from __future__ import annotations

from fastapi import APIRouter

from app.schemas import RunCancelOut
from app.services.chat_runtime import RUNS

router = APIRouter(tags=["runs"])


@router.post("/runs/{run_id}/cancel", response_model=RunCancelOut)
async def cancel_run(run_id: str) -> RunCancelOut:
    control = RUNS.get(run_id)
    if control is None:
        return RunCancelOut(cancelled=False)
    control.cancel()
    return RunCancelOut(cancelled=True)
