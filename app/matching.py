from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/matching", tags=["matching"])


class SeniorInput(BaseModel):
    id: int
    values: dict[str, Any] = Field(default_factory=dict)


class JobInput(BaseModel):
    id: int
    values: dict[str, Any] = Field(default_factory=dict)


class PairInput(BaseModel):
    seniorId: int
    jobId: int


class MatchingRequest(BaseModel):
    runId: int
    recruitmentId: int
    seniors: list[SeniorInput] = Field(min_length=1)
    jobs: list[JobInput] = Field(min_length=1)
    excludedPairs: list[PairInput] = Field(default_factory=list)


class MatchingError(BaseModel):
    code: Literal["MATCHING_ALGORITHM_NOT_READY"]
    message: str


@router.post("/check", status_code=501, response_model=MatchingError)
async def check(_: MatchingRequest) -> MatchingError:
    """필수조건 검사 입력 계약. 실제 계산기는 별도 구현한다."""
    raise HTTPException(
        status_code=501,
        detail={
            "code": "MATCHING_ALGORITHM_NOT_READY",
            "message": "Matching check algorithm is not implemented.",
        },
    )


@router.post("/optimize", status_code=501, response_model=MatchingError)
async def optimize(_: MatchingRequest) -> MatchingError:
    """최적화 입력 계약. 실제 계산기는 별도 구현한다."""
    raise HTTPException(
        status_code=501,
        detail={
            "code": "MATCHING_ALGORITHM_NOT_READY",
            "message": "Matching optimize algorithm is not implemented.",
        },
    )
