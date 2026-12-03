from app.feasibility import evaluate_pair


def test_program_type_mismatch_is_infeasible():
    result = evaluate_pair(
        {"programType": "PUBLIC_SERVICE"},
        {"programType": "COMMUNITY", "status": "OPEN"},
    )
    assert result.feasibility == "INFEASIBLE"
    assert result.unmet == ["PROGRAM_TYPE"]


def test_missing_route_data_is_review_not_infeasible():
    result = evaluate_pair(
        {
            "address": "서울시 중구",
            "commuteModes": ["TRANSIT"],
            "answers": {"COMMUTE_CONSTRAINT": False},
        },
        {"status": "OPEN", "address": "서울시 종로구"},
    )
    assert result.feasibility == "REVIEW"
    assert "COMMUTE_DATA" in result.to_check


def test_commute_constraint_blocks_onsite_job():
    result = evaluate_pair(
        {"answers": {"COMMUTE_CONSTRAINT": True}},
        {"status": "OPEN"},
    )
    assert result.feasibility == "INFEASIBLE"
    assert result.unmet == ["COMMUTE_CONSTRAINT"]


def test_preferred_region_does_not_make_pair_infeasible():
    result = evaluate_pair(
        {
            "regionIds": [1],
            "commuteModes": ["TRANSIT"],
            "answers": {"COMMUTE_CONSTRAINT": False},
        },
        {"status": "OPEN", "regionId": 2},
    )
    assert result.feasibility == "REVIEW"
    assert "REGION" not in result.unmet


def test_any_route_that_meets_commute_conditions_is_feasible():
    result = evaluate_pair(
        {
            "commuteModes": ["TRANSIT", "CAR"],
            "answers": {"COMMUTE_CONSTRAINT": False, "COMMUTE_MAX_TIME": 60},
            "commuteByJobId": {
                "31": {
                    "routes": [
                        {"routeMode": "TRANSIT", "durationMinutes": 80},
                        {"routeMode": "CAR", "durationMinutes": 40},
                    ]
                }
            },
        },
        {"id": 31, "status": "OPEN"},
    )
    assert result.feasibility == "FEASIBLE"


def test_stairs_route_is_infeasible_when_senior_cannot_use_stairs():
    result = evaluate_pair(
        {
            "commuteModes": ["WALK"],
            "answers": {
                "COMMUTE_CONSTRAINT": False,
                "COMMUTE_MAX_TIME": 60,
                "WALK_STAIRS": False,
            },
            "commuteByJobId": {
                "31": {
                    "routes": [
                        {"routeMode": "WALK", "durationMinutes": 30, "stairs": True, "slope": False}
                    ]
                }
            },
        },
        {"id": 31, "status": "OPEN"},
    )
    assert result.feasibility == "INFEASIBLE"
    assert "WALK_STAIRS" in result.unmet


def test_unknown_accessibility_is_review():
    result = evaluate_pair(
        {
            "commuteModes": ["WALK"],
            "answers": {
                "COMMUTE_CONSTRAINT": False,
                "COMMUTE_MAX_TIME": 60,
                "WALK_STAIRS": False,
            },
            "commuteByJobId": {
                "31": {
                    "routes": [
                        {"routeMode": "WALK", "durationMinutes": 30, "stairs": None, "slope": None}
                    ]
                }
            },
        },
        {"id": 31, "status": "OPEN"},
    )
    assert result.feasibility == "REVIEW"
    assert "WALK_STAIRS" in result.to_check


def test_car_route_does_not_require_pedestrian_accessibility_metadata():
    result = evaluate_pair(
        {
            "commuteModes": ["CAR"],
            "answers": {
                "COMMUTE_CONSTRAINT": False,
                "COMMUTE_MAX_TIME": 60,
                "WALK_STAIRS": False,
                "WALK_SLOPE": False,
            },
            "commuteByJobId": {
                "31": {
                    "routes": [
                        {"routeMode": "CAR", "durationMinutes": 30, "stairs": None, "slope": None}
                    ]
                }
            },
        },
        {"id": 31, "status": "OPEN"},
    )
    assert result.feasibility == "FEASIBLE"


def test_required_requirement_mismatch_is_infeasible():
    result = evaluate_pair(
        {"answers": {"CARRY_WEIGHT": 2}},
        {
            "status": "OPEN",
            "requirements": [
                {
                    "code": "CARRY_WEIGHT",
                    "level": "REQUIRED",
                    "compareRule": "GTE",
                    "requiredValue": 5,
                }
            ],
        },
    )
    assert result.feasibility == "INFEASIBLE"
    assert result.unmet == ["CARRY_WEIGHT"]


def test_missing_required_requirement_is_review():
    result = evaluate_pair(
        {"answers": {}},
        {
            "status": "OPEN",
            "requirements": [
                {
                    "code": "VISION",
                    "level": "REQUIRED",
                    "compareRule": "EQ",
                    "requiredValue": "GOOD",
                }
            ],
        },
    )
    assert result.feasibility == "REVIEW"
    assert result.to_check == ["VISION"]
