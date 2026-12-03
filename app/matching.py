import asyncio
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .feasibility import evaluate_pair
from .optimizer import optimize_pairs
from .scoring import score_pair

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
    mock: bool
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
    mock: bool
    algorithmVersion: str
    results: list[ResultOutput]


def candidate_id(run_id: int, senior_id: int, job_id: int) -> int:
    return run_id * 1_000_000 + senior_id * 1_000 + job_id


def excluded_pairs(request: MatchingRequest) -> set[tuple[int, int]]:
    return {(pair.seniorId, pair.jobId) for pair in request.excludedPairs}


async def make_candidate(
    request: MatchingRequest,
    senior: SeniorInput,
    job: JobInput,
    excluded: bool,
) -> CandidateOutput:
    evaluation = evaluate_pair(senior.values, job.values, excluded=excluded)
    fit_score, score_detail = (
        await score_pair(senior.values, job.values)
        if evaluation.feasibility == "FEASIBLE"
        else (None, {})
    )
    return CandidateOutput(
        candidateId=candidate_id(request.runId, senior.id, job.id),
        runId=request.runId,
        seniorId=senior.id,
        jobId=job.id,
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
    """Return feasibility and fit information for every requested pair."""
    excluded = excluded_pairs(request)
    candidates = await asyncio.gather(
        *(
            make_candidate(request, senior, job, (senior.id, job.id) in excluded)
            for senior in request.seniors
            for job in request.jobs
        )
    )
    return CheckResponse(
        runId=request.runId,
        recruitmentId=request.recruitmentId,
        operation="CHECK",
        mock=False,
        algorithmVersion="mvp-v1",
        candidates=candidates,
    )


@router.post("/optimize", response_model=OptimizeResponse)
async def optimize(request: MatchingRequest) -> OptimizeResponse:
    """Return a capacity-aware global matching result."""
    results = [
        ResultOutput(
            resultId=request.runId * 1_000 + row["seniorId"],
            runId=request.runId,
            seniorId=row["seniorId"],
            jobId=row["jobId"],
            outcome=row["outcome"],
            fitScore=row["fitScore"],
            detail=row["detail"],
        )
        for row in await optimize_pairs(
            [item.model_dump() for item in request.seniors],
            [item.model_dump() for item in request.jobs],
            excluded_pairs(request),
        )
    ]
    return OptimizeResponse(
        runId=request.runId,
        recruitmentId=request.recruitmentId,
        operation="OPTIMIZE",
        mock=False,
        algorithmVersion="mvp-v1",
        results=results,
    )
