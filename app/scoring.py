"""MVP fit scoring with embedding-first skill similarity and fallback signals."""

import re
import math
import os
from typing import Any

from .embedding import EmbeddingClient, embedding_client
from .feasibility import _answer, _value, evaluate_pair


WEIGHTS = {
    "skill": 0.40,
    "preference": 0.25,
    "commute": 0.25,
    "environment": 0.10,
}


def _tokens(value: Any) -> set[str]:
    if value is None:
        return set()
    text = str(value).upper()
    words = set(re.findall(r"[0-9A-Z가-힣]+", text))
    # A small character n-gram fallback helps Korean phrases match when the
    # same concept is written with different spacing.
    for word in list(words):
        if len(word) > 1 and not word.isascii():
            words.update(word[index : index + 2] for index in range(len(word) - 1))
    return words


def _text(value: Any) -> str:
    if isinstance(value, dict):
        return " ".join(_text(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return " ".join(_text(item) for item in value)
    return "" if value is None else str(value)


def _experience_texts(senior: dict[str, Any]) -> list[tuple[Any, str]]:
    experiences = _value(senior, "experiences", "experienceItems")
    if not isinstance(experiences, list):
        return []
    result: list[tuple[Any, str]] = []
    for experience in experiences:
        if not isinstance(experience, dict):
            continue
        text = _text(
            {
                "title": _value(experience, "title"),
                "description": _value(experience, "description"),
                "skills": _value(experience, "skills"),
            }
        )
        result.append((_value(experience, "id", "experienceId"), text))
    return result


def _job_tasks(job: dict[str, Any]) -> list[str]:
    tasks = _value(job, "tasks", "jobTasks")
    if isinstance(tasks, list):
        return [_text(task) for task in tasks if _text(task)]
    description = _text(_value(job, "description", "title"))
    return [description] if description else []


def _overlap(left: Any, right: Any) -> float | None:
    left_tokens = _tokens(left)
    right_tokens = _tokens(right)
    if not left_tokens or not right_tokens:
        return None
    return len(left_tokens & right_tokens) / len(right_tokens)


def _cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right))
    denominator = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return numerator / denominator if denominator else 0.0


async def _skill_score(
    senior: dict[str, Any],
    job: dict[str, Any],
    embedder: EmbeddingClient,
) -> tuple[float, dict[str, Any]]:
    experiences = _experience_texts(senior)
    tasks = _job_tasks(job)
    if not experiences or not tasks:
        return 0.5, {"status": "MISSING_DATA", "matchedExperiences": []}
    texts = [text for _, text in experiences] + tasks
    vectors = await embedder.embed(texts)
    if vectors and all(text in vectors for text in texts):
        matched: list[dict[str, Any]] = []
        scores: list[float] = []
        for task in tasks:
            best_score, best_id = max(
                (
                    (_cosine(vectors[experience_text], vectors[task]), experience_id)
                    for experience_id, experience_text in experiences
                ),
                key=lambda item: (item[0], str(item[1])),
            )
            scores.append(best_score)
            matched.append({"task": task, "experienceId": best_id, "score": round(best_score, 4)})
        return sum(scores) / len(scores), {
            "status": "CALCULATED",
            "method": "EMBEDDING",
            "model": os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
            "matchedExperiences": matched,
        }
    matched: list[dict[str, Any]] = []
    scores: list[float] = []
    for task in tasks:
        candidates = [(_overlap(text, task) or 0.0, experience_id) for experience_id, text in experiences]
        best_score, best_id = max(candidates, key=lambda item: (item[0], str(item[1])))
        scores.append(best_score)
        matched.append({"task": task, "experienceId": best_id, "score": round(best_score, 4)})
    return sum(scores) / len(scores), {
        "status": "FALLBACK",
        "method": "TOKEN_OVERLAP",
        "matchedExperiences": matched,
    }


def _preference_score(senior: dict[str, Any], job: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    job_text = _text(_value(job, "title", "description", "tasks"))
    preferred = _value(senior, "preferredTasks", "preferred_tasks") or _answer(senior, "PREFERRED_TASKS")
    avoided = _value(senior, "avoidedTasks", "avoided_tasks") or _answer(senior, "AVOIDED_TASKS")
    positive = _overlap(preferred, job_text) if preferred else None
    negative = _overlap(avoided, job_text) if avoided else None
    score = 0.5 if positive is None else 0.5 + 0.5 * positive
    if negative is not None:
        score = max(0.0, score - 0.5 * negative)
    interests = _value(senior, "interestedJobIds", "jobInterestIds") or []
    if _value(job, "id") in interests:
        score = min(1.0, score + 0.25)
    return score, {"preferredMatch": positive, "avoidedMatch": negative, "interested": _value(job, "id") in interests}


def _commute_score(senior: dict[str, Any], job: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    per_job = _value(senior, "commuteByJobId")
    per_job_result = per_job.get(str(_value(job, "id"))) if isinstance(per_job, dict) else None
    minutes = _value(job, "commuteMinutes", "estimatedCommuteMinutes")
    senior_regions = _value(senior, "regionIds") or []
    job_region = _value(job, "regionId")
    route_evaluation = evaluate_pair(senior, job)
    feasible_routes = []
    if route_evaluation.commute:
        feasible_routes = [
            route
            for route in route_evaluation.commute.get("routes", [])
            if isinstance(route, dict) and route.get("status") == "FEASIBLE"
        ]
    if feasible_routes:
        maximum = _answer(senior, "COMMUTE_MAX_TIME", "maxCommuteMinutes")
        walk_limit = _answer(senior, "WALK_DURATION", "maxWalkMinutes")
        region_preference = 0.5
        if _value(senior, "regionAny") is True:
            region_preference = 1.0
        elif job_region is not None and senior_regions:
            region_preference = 1.0 if any(str(item) == str(job_region) for item in senior_regions) else 0.0

        ranked_routes: list[tuple[float, dict[str, Any]]] = []
        for route in feasible_routes:
            duration = route.get("durationMinutes")
            try:
                time_score = (
                    max(0.0, min(1.0, 1 - float(duration) / float(maximum)))
                    if duration is not None and maximum is not None
                    else 0.5
                )
                walk = route.get("longestWalkMinutes")
                walk_score = (
                    max(0.0, min(1.0, 1 - float(walk) / float(walk_limit)))
                    if walk is not None and walk_limit is not None
                    else 0.5
                )
                transfers = route.get("transfers")
                transfer_score = (
                    1 / (1 + max(0.0, float(transfers)))
                    if transfers is not None
                    else 0.5
                )
                burden_score = 0.7 * walk_score + 0.3 * transfer_score
                route_score = 0.6 * time_score + 0.25 * burden_score + 0.15 * region_preference
                ranked_routes.append((route_score, route))
            except (TypeError, ValueError, ZeroDivisionError):
                continue
        if ranked_routes:
            route_score, selected_route = max(
                ranked_routes,
                key=lambda item: (item[0], -float(item[1].get("durationMinutes") or 10_000)),
            )
            return route_score, {
                "status": "CALCULATED",
                "method": "FEASIBLE_ROUTE_BURDEN",
                "durationMinutes": selected_route.get("durationMinutes"),
                "longestWalkMinutes": selected_route.get("longestWalkMinutes"),
                "transfers": selected_route.get("transfers"),
                "regionPreference": region_preference,
                "routeScore": route_score,
            }

    if isinstance(per_job_result, dict):
        routes = _value(per_job_result, "routes")
        if isinstance(routes, list) and routes:
            durations = [
                _value(route, "durationMinutes", "commuteMinutes")
                for route in routes
                if isinstance(route, dict)
            ]
            durations = [value for value in durations if value is not None]
            if durations:
                minutes = min(durations, key=lambda value: float(value))
        else:
            minutes = _value(per_job_result, "durationMinutes", "commuteMinutes")
    if minutes is None:
        minutes = _value(senior, "commuteMinutes", "estimatedCommuteMinutes")
    maximum = _answer(senior, "COMMUTE_MAX_TIME", "maxCommuteMinutes")
    region_preference = 0.5
    if _value(senior, "regionAny") is True:
        region_preference = 1.0
    elif job_region is not None and senior_regions:
        region_preference = 1.0 if any(str(item) == str(job_region) for item in senior_regions) else 0.0
    if minutes is None or maximum is None:
        return region_preference, {
            "status": "MISSING_DATA",
            "regionPreference": region_preference,
        }
    try:
        time_score = max(0.0, min(1.0, 1 - float(minutes) / float(maximum)))
        score = 0.8 * time_score + 0.2 * region_preference
        return score, {
            "status": "CALCULATED",
            "durationMinutes": minutes,
            "maxMinutes": maximum,
            "timeScore": time_score,
            "regionPreference": region_preference,
        }
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.5, {"status": "INVALID_DATA"}


def _environment_score(senior: dict[str, Any], job: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    preferences = _value(senior, "environmentPreferences", "environment_preferences") or {}
    environment = _value(job, "environment", "workEnvironment") or {}
    if not isinstance(preferences, dict) or not isinstance(environment, dict):
        return 0.5, {"status": "MISSING_DATA"}
    comparisons = [key for key in preferences if key in environment]
    if not comparisons:
        return 0.5, {"status": "MISSING_DATA"}
    matches = sum(preferences[key] == environment[key] for key in comparisons)
    return matches / len(comparisons), {"status": "CALCULATED", "matched": matches, "compared": len(comparisons)}


async def score_pair(
    senior: dict[str, Any],
    job: dict[str, Any],
    embedder: EmbeddingClient = embedding_client,
) -> tuple[float, dict[str, Any]]:
    components = {
        "skill": await _skill_score(senior, job, embedder),
        "preference": _preference_score(senior, job),
        "commute": _commute_score(senior, job),
        "environment": _environment_score(senior, job),
    }
    score = 100 * sum(WEIGHTS[name] * value[0] for name, value in components.items())
    breakdown = {name: round(value[0] * 100, 2) for name, value in components.items()}
    detail = {"weights": WEIGHTS, "breakdown": breakdown, "evidence": {name: value[1] for name, value in components.items()}}
    return round(score, 2), detail
