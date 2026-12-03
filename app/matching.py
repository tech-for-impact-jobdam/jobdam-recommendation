from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .feasibility import evaluate_pair
from .scoring import score_pair

router = APIRouter(prefix="/matching", tags=["matching"])

MOCK_ALGORITHM_VERSION = "mock-v1"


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


class CandidateOutput(BaseModel):
    candidateId: int
    runId: int
    seniorId: int
    jobId: int
    feasibility: Literal["FEASIBLE", "REVIEW", "INFEASIBLE"]
    fitScore: float | None
    isExcluded: bool
    exclusionReason: str | None = None
    exclusionNote: str | None = None
    detail: dict[str, Any]


class CheckResponse(BaseModel):
    runId: int
    recruitmentId: int
    operation: Literal["CHECK"]
    mock: Literal[True]
    algorithmVersion: str
    candidates: list[CandidateOutput]


class ResultOutput(BaseModel):
    resultId: int
    runId: int
    seniorId: int
    jobId: int | None
    outcome: Literal["ASSIGNED", "UNASSIGNED"]
    fitScore: float | None
    detail: dict[str, Any]


class OptimizeResponse(BaseModel):
    runId: int
    recruitmentId: int
    operation: Literal["OPTIMIZE"]
    mock: Literal[True]
    algorithmVersion: str
    results: list[ResultOutput]


def candidate_id(run_id: int, senior_id: int, job_id: int) -> int:
    return run_id * 1_000_000 + senior_id * 1_000 + job_id


def excluded_pairs(request: MatchingRequest) -> set[tuple[int, int]]:
    return {(pair.seniorId, pair.jobId) for pair in request.excludedPairs}


def make_candidate(
    request: MatchingRequest,
    senior_id: int,
    job_id: int,
    excluded: bool,
) -> CandidateOutput:
    evaluation = evaluate_pair(senior.values, job.values, excluded=excluded)
    fit_score, score_detail = score_pair(senior.values, job.values)
    return CandidateOutput(
        candidateId=candidate_id(request.runId, senior_id, job_id),
        runId=request.runId,
        seniorId=senior_id,
        jobId=job_id,
        feasibility=evaluation.feasibility,
        fitScore=fit_score if evaluation.feasibility == "FEASIBLE" else None,
        isExcluded=excluded,
        exclusionReason="OTHER" if excluded else None,
        detail={
            "reasons": evaluation.reasons,
            "unmet": evaluation.unmet,
            "toCheck": evaluation.to_check,
            "commute": evaluation.commute,
            "score": score_detail,
        },
    )


@router.post("/check", response_model=CheckResponse)
async def check(request: MatchingRequest) -> CheckResponse:
    """필수조건 검사 API의 mock 응답을 반환한다."""
    excluded = excluded_pairs(request)
    candidates = [
        make_candidate(request, senior.id, job.id, (senior.id, job.id) in excluded)
        for senior in request.seniors
        for job in request.jobs
    ]
    return CheckResponse(
        runId=request.runId,
        recruitmentId=request.recruitmentId,
        operation="CHECK",
        mock=True,
        algorithmVersion=MOCK_ALGORITHM_VERSION,
        candidates=candidates,
    )


@router.post("/optimize", response_model=OptimizeResponse)
async def optimize(request: MatchingRequest) -> OptimizeResponse:
    """최적화 API의 mock 응답을 반환한다."""
    excluded = excluded_pairs(request)
    results: list[ResultOutput] = []
    for index, senior in enumerate(request.seniors):
        job = request.jobs[index % len(request.jobs)]
        pair = (senior.id, job.id)
        assigned = pair not in excluded
        results.append(
            ResultOutput(
                resultId=request.runId * 1_000 + senior.id,
                runId=request.runId,
                seniorId=senior.id,
                jobId=job.id if assigned else None,
                outcome="ASSIGNED" if assigned else "UNASSIGNED",
                fitScore=85.0 if assigned else None,
                detail={
                    "reasons": ["mock response"],
                    "unmatchedReason": "excluded pair" if not assigned else None,
                },
            )
        )
    return OptimizeResponse(
        runId=request.runId,
        recruitmentId=request.recruitmentId,
        operation="OPTIMIZE",
        mock=True,
        algorithmVersion=MOCK_ALGORITHM_VERSION,
        results=results,
    )
