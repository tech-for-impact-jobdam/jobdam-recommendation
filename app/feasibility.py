"""Deterministic feasibility rules for senior/job pairs.

The BE owns loading and validating database rows. This module deliberately
accepts plain dictionaries so the recommendation service can evolve its input
adapter without coupling the rules to a database model.
"""

from dataclasses import dataclass, field
from typing import Any


BLOCKING_ASSIGNMENT_STATUSES = {"PENDING_APPROVAL", "PROPOSED", "ACCEPTED"}
ONSITE_WORK_MODES = {None, "ONSITE", "HYBRID"}


@dataclass(frozen=True)
class PairEvaluation:
    feasibility: str
    reasons: list[str] = field(default_factory=list)
    unmet: list[str] = field(default_factory=list)
    to_check: list[str] = field(default_factory=list)
    commute: dict[str, Any] | None = None


def _value(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in data:
            return data[key]
    return None


def _answers(senior: dict[str, Any]) -> dict[str, Any]:
    answers = _value(senior, "answers", "profileAnswers")
    return answers if isinstance(answers, dict) else {}


def _answer(senior: dict[str, Any], *keys: str) -> Any:
    answers = _answers(senior)
    for key in keys:
        if key in answers:
            value = answers[key]
            if isinstance(value, dict):
                return _value(value, "value", "level", "answer")
            return value
        if key in senior:
            return senior[key]
    return None


def _as_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().upper()
        if normalized in {"YES", "Y", "TRUE", "예", "1"}:
            return True
        if normalized in {"NO", "N", "FALSE", "아니오", "0"}:
            return False
    return None


def _as_set(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value}
    if isinstance(value, (list, tuple, set)):
        return {str(item) for item in value}
    return set()


def _text(value: Any) -> str:
    if isinstance(value, dict):
        return " ".join(_text(item) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return " ".join(_text(item) for item in value)
    return "" if value is None else str(value)


AVOIDED_TASK_KEYWORDS = {
    "AVOID_HEAVY_CARRY": ("무거운", "운반", "들기", "배송"),
    "AVOID_REPEAT_HAND": ("반복", "손작업", "수작업"),
    "AVOID_SERVICE": ("대인", "응대", "고객", "서비스"),
    "AVOID_OUTDOOR": ("야외", "외부", "옥외", "공원"),
    "AVOID_LONG_TRAVEL": ("장거리", "장시간 이동"),
}


def _avoided_task(senior: dict[str, Any], job: dict[str, Any]) -> str | None:
    job_text = _text(_value(job, "title", "description", "tasks")).upper()
    if not job_text:
        return None
    answers = _answers(senior)
    for code, keywords in AVOIDED_TASK_KEYWORDS.items():
        if _as_bool(answers.get(code)) is True and any(
            keyword.upper() in job_text for keyword in keywords
        ):
            return code
    return None


def _minutes(value: Any) -> int | None:
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and ":" in value:
        hour, minute = value.split(":", 1)
        try:
            return int(hour) * 60 + int(minute)
        except ValueError:
            return None
    return None


def _accessibility_check(
    senior: dict[str, Any], route: dict[str, Any], feature: str, answer_code: str
) -> tuple[str, str] | None:
    """Check a route accessibility feature using tri-state route data.

    Route values are intentionally tri-state: true means confirmed present,
    false means confirmed absent, and null means the provider did not expose
    the information. Unknown accessibility data must be reviewed instead of
    being treated as safe.
    """
    route_mode = str(_value(route, "routeMode") or "").upper()
    route_value = _value(route, feature)
    # Transit stations are treated as having an accessible alternative to
    # stairs (for example elevators or escalators) for this MVP policy. The
    # route provider's missing transfer-level accessibility data therefore
    # must not turn a transit route into REVIEW. Walking routes are checked
    # with ORS metadata; car routes do not use the pedestrian network.
    if route_mode in {"TRANSIT", "CAR"}:
        return None
    if not isinstance(route_value, bool):
        return "REVIEW", answer_code

    senior_can_use = _as_bool(_answer(senior, answer_code))
    if senior_can_use is None:
        return "REVIEW", answer_code
    if route_value and not senior_can_use:
        return "INFEASIBLE", answer_code
    return None


def _schedule(senior: dict[str, Any], job: dict[str, Any]) -> tuple[str | None, str | None]:
    job_days = _as_set(_value(job, "workDays", "days"))
    senior_days = _as_set(
        _answer(senior, "WORK_SCHEDULE_DAYS", "workDays", "availableDays")
    )
    if job_days and senior_days and not job_days.issubset(senior_days):
        return "INFEASIBLE", "WORK_SCHEDULE"
    if job_days and not senior_days:
        return "REVIEW", "WORK_SCHEDULE"

    job_start = _minutes(_value(job, "workStartTime", "startTime"))
    job_end = _minutes(_value(job, "workEndTime", "endTime"))
    senior_start = _minutes(
        _answer(senior, "WORK_START_TIME", "availableFromTime", "startTime")
    )
    senior_end = _minutes(
        _answer(senior, "WORK_END_TIME", "availableToTime", "endTime")
    )
    if job_start is not None and job_end is not None and senior_start is None:
        return "REVIEW", "WORK_SCHEDULE"
    if (
        None not in (job_start, job_end, senior_start, senior_end)
        and (senior_start > job_start or senior_end < job_end)
    ):
        return "INFEASIBLE", "WORK_SCHEDULE"
    return None, None


def _region(senior: dict[str, Any], job: dict[str, Any]) -> tuple[str | None, str | None]:
    # senior_region stores a preferred work area, not a hard exclusion.
    # Region preference is included in the fit score instead.
    return None, None


def _commute(senior: dict[str, Any], job: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    work_mode = _value(job, "workMode")
    constraint = _answer(senior, "COMMUTE_CONSTRAINT", "commuteConstraint")
    constrained = _as_bool(constraint)
    if constrained is True:
        if work_mode == "REMOTE":
            return "FEASIBLE", "REMOTE_ONLY", {
                "constraint": "REMOTE_ONLY",
                "result": "FEASIBLE",
            }
        return "INFEASIBLE", "COMMUTE_CONSTRAINT", {
            "constraint": "REMOTE_ONLY",
            "result": "INFEASIBLE",
            "reasonCode": "COMMUTE_CONSTRAINT",
        }

    if constrained is None and constraint is not None:
        return "REVIEW", "COMMUTE_CONSTRAINT", {
            "result": "REVIEW",
            "reasonCode": "COMMUTE_CONSTRAINT",
        }

    modes = _as_set(_value(senior, "commuteModes"))
    if not modes:
        return "INFEASIBLE", "COMMUTE_MODE", {
            "result": "INFEASIBLE",
            "reasonCode": "COMMUTE_MODE",
        }

    maximum = _answer(senior, "COMMUTE_MAX_TIME", "maxCommuteMinutes")
    walk_limit = _answer(senior, "WALK_DURATION", "maxWalkMinutes")
    per_job = _value(senior, "commuteByJobId")
    per_job_result = per_job.get(str(_value(job, "id"))) if isinstance(per_job, dict) else None
    if not isinstance(per_job_result, dict):
        estimated = _value(job, "commuteMinutes", "estimatedCommuteMinutes")
        if estimated is None:
            estimated = _value(senior, "commuteMinutes", "estimatedCommuteMinutes")
        routes = [{"durationMinutes": estimated}] if estimated is not None else []
    else:
        routes = _value(per_job_result, "routes")
        if not isinstance(routes, list) or not routes:
            routes = [per_job_result]

    route_checks: list[dict[str, Any]] = []
    for route in routes:
        if not isinstance(route, dict):
            continue
        estimated = _value(route, "durationMinutes", "commuteMinutes")
        walk_minutes = _value(
            route,
            "longestWalkMinutes",
            "totalWalkMinutes",
            "walkMinutes",
        )
        if estimated is None or maximum is None:
            route_checks.append({"status": "REVIEW", "reasonCode": "COMMUTE_DATA"})
            continue
        try:
            if float(estimated) > float(maximum):
                route_checks.append({"status": "INFEASIBLE", "reasonCode": "COMMUTE_MAX_TIME", "durationMinutes": estimated})
                continue
            if walk_minutes is not None and walk_limit is not None and float(walk_minutes) > float(walk_limit):
                route_checks.append({"status": "INFEASIBLE", "reasonCode": "WALK_DURATION", "totalWalkMinutes": walk_minutes})
                continue
            accessibility_checks = []
            for feature, answer_code in (("stairs", "WALK_STAIRS"), ("slope", "WALK_SLOPE")):
                check = _accessibility_check(senior, route, feature, answer_code)
                if check:
                    accessibility_checks.append({"status": check[0], "reasonCode": check[1]})
            if any(check["status"] == "INFEASIBLE" for check in accessibility_checks):
                failed = next(check for check in accessibility_checks if check["status"] == "INFEASIBLE")
                route_checks.append({"status": "INFEASIBLE", "reasonCode": failed["reasonCode"]})
                continue
            if any(check["status"] == "REVIEW" for check in accessibility_checks):
                pending = next(check for check in accessibility_checks if check["status"] == "REVIEW")
                route_checks.append({"status": "REVIEW", "reasonCode": pending["reasonCode"]})
                continue
            route_checks.append({
                "status": "FEASIBLE",
                "routeMode": _value(route, "routeMode"),
                "durationMinutes": estimated,
                "longestWalkMinutes": walk_minutes,
                "transfers": _value(route, "transfers", "transferCount"),
                "stairs": _value(route, "stairs"),
                "slope": _value(route, "slope"),
            })
        except (TypeError, ValueError):
            route_checks.append({"status": "REVIEW", "reasonCode": "COMMUTE_DATA"})

    if any(check["status"] == "FEASIBLE" for check in route_checks):
        return "FEASIBLE", "COMMUTE_OK", {
            "result": "FEASIBLE",
            "routes": route_checks,
        }
    if any(check["status"] == "REVIEW" for check in route_checks) or not route_checks:
        review_reason = next(
            (
                str(check.get("reasonCode"))
                for check in route_checks
                if check.get("status") == "REVIEW" and check.get("reasonCode")
            ),
            "COMMUTE_DATA",
        )
        return "REVIEW", review_reason, {
            "result": "REVIEW",
            "reasonCode": review_reason,
            "routes": route_checks,
        }
    reason = str(route_checks[0].get("reasonCode") or "COMMUTE_DATA")
    return "INFEASIBLE", reason, {
        "result": "INFEASIBLE",
        "reasonCode": reason,
        "routes": route_checks,
    }


def _compare(actual: Any, required: Any, rule: str) -> bool | None:
    if actual is None or required is None:
        return None
    if rule == "GTE":
        try:
            return float(actual) >= float(required)
        except (TypeError, ValueError):
            return None
    if rule == "EQ":
        return actual == required
    if rule == "CONFLICT":
        actual_set = _as_set(actual)
        required_set = _as_set(required)
        return not bool(actual_set & required_set)
    if rule == "NONE":
        return True
    return None


def _requirements(
    senior: dict[str, Any], job: dict[str, Any]
) -> tuple[list[str], list[str], list[str]]:
    requirements = _value(job, "requirements", "requirementItems")
    if not isinstance(requirements, list):
        return [], [], []
    unmet: list[str] = []
    to_check: list[str] = []
    reasons: list[str] = []
    answers = _answers(senior)
    for item in requirements:
        if not isinstance(item, dict):
            to_check.append("REQUIREMENT_DATA")
            continue
        code = str(_value(item, "code", "itemCode") or "UNKNOWN")
        level = str(_value(item, "level") or "REQUIRED").upper()
        rule = str(_value(item, "compareRule", "rule") or "NONE").upper()
        required = _value(item, "requiredValue", "value", "expected")
        actual = _value(answers, code)
        if isinstance(actual, dict):
            actual = _value(actual, "value", "level", "answer")
        result = _compare(actual, required, rule)
        if result is None:
            (to_check if level == "REQUIRED" else reasons).append(code)
        elif not result and level == "REQUIRED":
            unmet.append(code)
        elif result:
            reasons.append(code)
    return reasons, unmet, to_check


def evaluate_pair(
    senior: dict[str, Any],
    job: dict[str, Any],
    *,
    excluded: bool = False,
) -> PairEvaluation:
    """Evaluate one pair without making external API calls."""
    if excluded:
        return PairEvaluation("INFEASIBLE", unmet=["EXCLUDED_PAIR"])
    if (
        _value(senior, "programType")
        and _value(job, "programType")
        and _value(senior, "programType") != _value(job, "programType")
    ):
        return PairEvaluation("INFEASIBLE", unmet=["PROGRAM_TYPE"])
    if _value(job, "status") and _value(job, "status") != "OPEN":
        return PairEvaluation("INFEASIBLE", unmet=["JOB_NOT_OPEN"])
    avoided_task = _avoided_task(senior, job)
    if avoided_task:
        return PairEvaluation("INFEASIBLE", unmet=[avoided_task])
    application_status = _value(senior, "applicationStatus")
    if application_status and application_status != "SELECTED":
        return PairEvaluation("INFEASIBLE", unmet=["SENIOR_NOT_SELECTED"])
    assignments = _value(senior, "assignments") or []
    if any(
        isinstance(row, dict)
        and _value(row, "status") in BLOCKING_ASSIGNMENT_STATUSES
        for row in assignments
    ):
        return PairEvaluation("INFEASIBLE", unmet=["EXISTING_ASSIGNMENT"])

    capacity = _value(job, "capacity")
    occupied = _value(job, "occupiedCount", "occupied_count") or 0
    if capacity is not None:
        try:
            if float(capacity) - float(occupied) <= 0:
                return PairEvaluation("INFEASIBLE", unmet=["NO_CAPACITY"])
        except (TypeError, ValueError):
            return PairEvaluation("REVIEW", to_check=["CAPACITY_DATA"])

    reasons: list[str] = []
    to_check: list[str] = []
    region_state, region_code = _region(senior, job)
    if region_state == "INFEASIBLE":
        return PairEvaluation("INFEASIBLE", unmet=[region_code or "REGION"])
    schedule_state, schedule_code = _schedule(senior, job)
    if schedule_state == "INFEASIBLE":
        return PairEvaluation("INFEASIBLE", unmet=[schedule_code or "WORK_SCHEDULE"])
    if schedule_state == "REVIEW":
        to_check.append(schedule_code or "WORK_SCHEDULE")

    commute_state, commute_code, commute_detail = _commute(senior, job)
    if commute_state == "INFEASIBLE":
        return PairEvaluation(
            "INFEASIBLE",
            reasons=reasons,
            unmet=[commute_code],
            commute=commute_detail,
        )
    if commute_state == "REVIEW":
        to_check.append(commute_code)
    else:
        reasons.append(commute_code)

    requirement_reasons, unmet, requirement_checks = _requirements(senior, job)
    reasons.extend(requirement_reasons)
    if unmet:
        return PairEvaluation(
            "INFEASIBLE",
            reasons=reasons,
            unmet=unmet,
            commute=commute_detail,
        )
    to_check.extend(requirement_checks)
    if to_check:
        return PairEvaluation(
            "REVIEW",
            reasons=reasons,
            to_check=to_check,
            commute=commute_detail,
        )
    return PairEvaluation(
        "FEASIBLE",
        reasons=reasons or ["REQUIRED_CONDITIONS_MET"],
        commute=commute_detail,
    )
