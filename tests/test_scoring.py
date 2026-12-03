import asyncio

from app.scoring import score_pair


def test_score_is_deterministic_and_contains_breakdown():
    score, detail = asyncio.run(score_pair(
        {
            "experiences": [{"id": 7, "title": "방문객 안내", "skills": ["응대"]}],
            "preferredTasks": ["안내"],
            "answers": {"COMMUTE_MAX_TIME": 60},
            "commuteMinutes": 20,
            "environmentPreferences": {"setting": "INDOOR"},
        },
        {
            "id": 31,
            "title": "방문객 안내",
            "tasks": ["방문객 안내"],
            "environment": {"setting": "INDOOR"},
        },
    ))
    assert 0 <= score <= 100
    assert set(detail["breakdown"]) == {"skill", "preference", "commute", "environment"}
    assert detail["evidence"]["skill"]["matchedExperiences"][0]["experienceId"] == 7
