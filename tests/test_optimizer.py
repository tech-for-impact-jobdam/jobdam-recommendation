import asyncio

from app.optimizer import optimize_pairs


def test_optimizer_maximizes_assignment_count_before_individual_score():
    seniors = [
        {"id": 1, "values": {"experiences": [{"id": 1, "title": "A"}], "answers": {"COMMUTE_MAX_TIME": 60}, "commuteModes": ["TRANSIT"]}},
        {"id": 2, "values": {"experiences": [{"id": 2, "title": "B"}], "answers": {"COMMUTE_MAX_TIME": 60}, "commuteModes": ["TRANSIT"]}},
    ]
    jobs = [
        {"id": 10, "values": {"status": "OPEN", "capacity": 1, "title": "A", "commuteMinutes": 20}},
        {"id": 11, "values": {"status": "OPEN", "capacity": 1, "title": "B", "commuteMinutes": 20}},
    ]
    results = asyncio.run(optimize_pairs(seniors, jobs, set()))
    assert [(row["seniorId"], row["jobId"]) for row in results] == [(1, 10), (2, 11)]


def test_optimizer_honors_capacity_and_exclusions():
    seniors = [{"id": 1, "values": {"programType": "PUBLIC_SERVICE", "answers": {"COMMUTE_MAX_TIME": 60}, "commuteModes": ["TRANSIT"]}}]
    jobs = [{"id": 10, "values": {"programType": "PUBLIC_SERVICE", "status": "OPEN", "capacity": 1, "commuteMinutes": 20}}]
    results = asyncio.run(optimize_pairs(seniors, jobs, {(1, 10)}))
    assert results[0]["outcome"] == "UNASSIGNED"
    assert results[0]["jobId"] is None
    assert results[0]["detail"]["unmatchedReason"] == "EXCLUDED_PAIR"


def test_optimizer_reports_review_required_when_no_pair_is_confirmed():
    seniors = [
        {
            "id": 1,
            "values": {
                "commuteModes": ["TRANSIT"],
                "answers": {"COMMUTE_CONSTRAINT": False},
            },
        }
    ]
    jobs = [{"id": 10, "values": {"status": "OPEN", "capacity": 1}}]
    results = asyncio.run(optimize_pairs(seniors, jobs, set()))
    assert results[0]["outcome"] == "UNASSIGNED"
    assert results[0]["detail"]["unmatchedReason"] == "REVIEW_REQUIRED"
