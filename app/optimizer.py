"""Capacity-aware global matching for the MVP.

The optimizer uses a successive-shortest-path min-cost flow network. A dummy
unassigned job lets every senior flow through the network, while a very large
assignment bonus makes cardinality the first objective. Selection score and
fit score are lower-priority terms in the same lexicographic objective.
"""

from heapq import heappop, heappush
from typing import Any

from .feasibility import evaluate_pair
from .scoring import score_pair


ASSIGNMENT_BONUS = 10**15
SELECTION_WEIGHT = 10**18
FIT_WEIGHT = 10**7
COMMUTE_WEIGHT = 100
BASE_COST = ASSIGNMENT_BONUS + 10**21


class Edge:
    def __init__(self, target: int, capacity: int, cost: int, reverse: int):
        self.target = target
        self.capacity = capacity
        self.cost = cost
        self.reverse = reverse


def _add_edge(graph: list[list[Edge]], source: int, target: int, capacity: int, cost: int) -> None:
    forward = Edge(target, capacity, cost, len(graph[target]))
    reverse = Edge(source, 0, -cost, len(graph[source]))
    graph[source].append(forward)
    graph[target].append(reverse)


def _selection(senior: dict[str, Any]) -> int:
    value = senior.get("seniorSelection", senior.get("officialScore"))
    try:
        return max(0, int(value)) if value is not None else 0
    except (TypeError, ValueError):
        return 0


def _capacity(job: dict[str, Any]) -> int:
    try:
        raw = job.get("remainingCapacity", job.get("capacity", 1))
        occupied = job.get("occupiedCount", job.get("occupied_count", 0))
        if "remainingCapacity" in job:
            return max(0, int(raw))
        return max(0, int(raw) - int(occupied or 0))
    except (TypeError, ValueError):
        return 0


def _commute_minutes(senior: dict[str, Any], job: dict[str, Any]) -> float:
    per_job = senior.get("commuteByJobId")
    result = per_job.get(str(job.get("id"))) if isinstance(per_job, dict) else None
    routes = result.get("routes") if isinstance(result, dict) else None
    if isinstance(routes, list):
        durations = [
            route.get("durationMinutes")
            for route in routes
            if isinstance(route, dict) and route.get("durationMinutes") is not None
        ]
        if durations:
            return min(float(value) for value in durations)
    value = result.get("durationMinutes") if isinstance(result, dict) else None
    if value is None:
        value = job.get("commuteMinutes", job.get("estimatedCommuteMinutes"))
    try:
        return max(0.0, float(value)) if value is not None else 10_000.0
    except (TypeError, ValueError):
        return 10_000.0


def _utility(
    senior: dict[str, Any],
    job: dict[str, Any],
    fit_score: float,
    senior_rank: int,
    job_rank: int,
) -> int:
    # Lexicographic approximation: cardinality > selection > fit > commute.
    # IDs provide a stable final preference when the preceding terms tie.
    commute_bonus = max(0, 10_000 - round(_commute_minutes(senior, job)))
    tie_bonus = -senior_rank * 1_000 - job_rank
    return (
        ASSIGNMENT_BONUS
        + _selection(senior) * SELECTION_WEIGHT
        + round(fit_score * FIT_WEIGHT) * 10_000
        + commute_bonus * COMMUTE_WEIGHT
        + tie_bonus
    )


async def optimize_pairs(
    seniors: list[dict[str, Any]],
    jobs: list[dict[str, Any]],
    excluded_pairs: set[tuple[int, int]],
) -> list[dict[str, Any]]:
    """Return one assigned/unassigned result for every senior."""
    senior_count = len(seniors)
    job_count = len(jobs)
    source = 0
    senior_start = 1
    job_start = senior_start + senior_count
    dummy_job = job_start + job_count
    sink = dummy_job + 1
    graph: list[list[Edge]] = [[] for _ in range(sink + 1)]

    for senior_index in range(senior_count):
        _add_edge(graph, source, senior_start + senior_index, 1, 0)
        _add_edge(graph, senior_start + senior_index, dummy_job, 1, BASE_COST)
    _add_edge(graph, dummy_job, sink, senior_count, 0)

    edge_lookup: dict[tuple[int, int], tuple[int, int, float, dict[str, Any]]] = {}
    evaluations: dict[int, list[tuple[int, Any]]] = {}
    senior_ranks = {
        int(senior["id"]): rank
        for rank, senior in enumerate(sorted(seniors, key=lambda item: int(item["id"])))
    }
    job_ranks = {
        int(job["id"]): rank
        for rank, job in enumerate(sorted(jobs, key=lambda item: int(item["id"])))
    }
    for senior_index, senior in enumerate(seniors):
        senior_id = int(senior["id"])
        for job_index, job in enumerate(jobs):
            job_id = int(job["id"])
            senior_values = {**senior.get("values", senior), "id": senior_id}
            job_values = {**job.get("values", job), "id": job_id}
            evaluation = evaluate_pair(
                senior_values,
                job_values,
                excluded=(senior_id, job_id) in excluded_pairs,
            )
            evaluations.setdefault(senior_id, []).append((job_id, evaluation))
            if evaluation.feasibility != "FEASIBLE":
                continue
            fit_score, score_detail = await score_pair(senior_values, job_values)
            edge_index = len(graph[senior_start + senior_index])
            _add_edge(
                graph,
                senior_start + senior_index,
                job_start + job_index,
                1,
                BASE_COST
                - _utility(
                    senior_values,
                    job_values,
                    fit_score,
                    senior_ranks[senior_id],
                    job_ranks[job_id],
                ),
            )
            edge_lookup[(senior_id, job_id)] = (senior_start + senior_index, edge_index, fit_score, score_detail)
    for job_index, job in enumerate(jobs):
        _add_edge(graph, job_start + job_index, sink, _capacity(job.get("values", job)), 0)

    # All initial costs are non-negative, so potentials can start at zero.
    potentials = [0] * len(graph)
    for _ in range(senior_count):
        distances = [10**30] * len(graph)
        previous: list[tuple[int, int] | None] = [None] * len(graph)
        distances[source] = 0
        queue = [(0, source)]
        while queue:
            distance, node = heappop(queue)
            if distance != distances[node]:
                continue
            for edge_index, edge in enumerate(graph[node]):
                if edge.capacity <= 0:
                    continue
                reduced = edge.cost + potentials[node] - potentials[edge.target]
                candidate = distance + reduced
                if candidate < distances[edge.target]:
                    distances[edge.target] = candidate
                    previous[edge.target] = (node, edge_index)
                    heappush(queue, (candidate, edge.target))
        if previous[sink] is None:
            break
        for node, distance in enumerate(distances):
            if distance < 10**30:
                potentials[node] += distance
        node = sink
        while node != source:
            parent, edge_index = previous[node]  # type: ignore[misc]
            edge = graph[parent][edge_index]
            edge.capacity -= 1
            graph[node][edge.reverse].capacity += 1
            node = parent

    assigned: dict[int, tuple[int, float, dict[str, Any]]] = {}
    for (senior_id, job_id), (node, edge_index, fit_score, score_detail) in edge_lookup.items():
        edge = graph[node][edge_index]
        if edge.capacity == 0:
            assigned[senior_id] = (job_id, fit_score, score_detail)

    results: list[dict[str, Any]] = []
    for senior in sorted(seniors, key=lambda item: int(item["id"])):
        senior_id = int(senior["id"])
        selected = assigned.get(senior_id)
        if selected is None:
            pair_evaluations = evaluations.get(senior_id, [])
            reasons = [
                reason
                for _, evaluation in pair_evaluations
                for reason in evaluation.unmet
            ]
            if not jobs or sum(_capacity(job.get("values", job)) for job in jobs) <= 0:
                unmatched_reason = "NO_CAPACITY"
            elif any(evaluation.feasibility == "REVIEW" for _, evaluation in pair_evaluations):
                unmatched_reason = "REVIEW_REQUIRED"
            elif pair_evaluations and all("EXCLUDED_PAIR" in evaluation.unmet for _, evaluation in pair_evaluations):
                unmatched_reason = "EXCLUDED_PAIR"
            else:
                unmatched_reason = "NO_FEASIBLE_PAIR"
            results.append({
                "seniorId": senior_id,
                "jobId": None,
                "outcome": "UNASSIGNED",
                "fitScore": None,
                "detail": {
                    "reasons": sorted(set(reasons)) or [unmatched_reason],
                    "unmatchedReason": unmatched_reason,
                },
            })
        else:
            job_id, fit_score, score_detail = selected
            results.append({
                "seniorId": senior_id,
                "jobId": job_id,
                "outcome": "ASSIGNED",
                "fitScore": fit_score,
                "detail": {"reasons": ["GLOBAL_OPTIMUM"], "unmatchedReason": None, "score": score_detail},
            })
    return results
