"""Small, repeatable evaluation harness for experience–task embeddings.

Run with ``python -m app.embedding_evaluation``.  The benchmark is deliberately
separate from matching so a model can be compared before it affects allocation.
The bundled examples are smoke-test data, not a production quality claim; the
team should replace them with anonymized, human-labeled Jobdam examples.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any, Protocol

from .embedding import EmbeddingClient, embedding_client
from .scoring import _cosine, _overlap


@dataclass(frozen=True)
class LabeledPair:
    task: str
    experience: str
    label: int


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> dict[str, list[float]] | None: ...


SMOKE_PAIRS = [
    LabeledPair("복지관 방문객 안내와 문의 응대", "식당에서 손님 응대와 주문 접수", 1),
    LabeledPair("복지관 방문객 안내와 문의 응대", "공원 화단의 잡초 제거와 물주기", 0),
    LabeledPair("행정 서류 입력과 문서 작성", "컴퓨터로 문서 작성과 엑셀 정리", 1),
    LabeledPair("행정 서류 입력과 문서 작성", "건물 외부 청소와 쓰레기 수거", 0),
    LabeledPair("어르신 말벗과 일상생활 지원", "손주를 돌보고 식사와 안전을 지원", 1),
    LabeledPair("어르신 말벗과 일상생활 지원", "택배 상하차와 무거운 물품 운반", 0),
    LabeledPair("물품 분류와 진열", "매장에서 재고를 정리하고 상품을 진열", 1),
    LabeledPair("물품 분류와 진열", "컴퓨터 기초 사용법을 교육", 0),
]


def _metrics(rows: list[dict[str, Any]]) -> dict[str, float | int | None]:
    if not rows:
        return {"count": 0, "accuracy": None, "positiveMean": None, "negativeMean": None, "pairwiseAccuracy": None}
    predicted = [row["score"] >= 0.5 for row in rows]
    labels = [row["label"] == 1 for row in rows]
    positives = [row["score"] for row in rows if row["label"] == 1]
    negatives = [row["score"] for row in rows if row["label"] == 0]
    grouped: dict[str, dict[int, list[float]]] = {}
    for row in rows:
        grouped.setdefault(row["task"], {}).setdefault(row["label"], []).append(row["score"])
    comparisons = [
        (positive, negative)
        for values in grouped.values()
        for positive in values.get(1, [])
        for negative in values.get(0, [])
    ]
    return {
        "count": len(rows),
        "accuracy": sum(a == b for a, b in zip(predicted, labels)) / len(rows),
        "positiveMean": sum(positives) / len(positives) if positives else None,
        "negativeMean": sum(negatives) / len(negatives) if negatives else None,
        "pairwiseAccuracy": (
            sum(positive > negative for positive, negative in comparisons) / len(comparisons)
            if comparisons
            else None
        ),
    }


def _baseline_rows(pairs: list[LabeledPair]) -> list[dict[str, Any]]:
    return [
        {"task": pair.task, "label": pair.label, "score": _overlap(pair.experience, pair.task) or 0.0}
        for pair in pairs
    ]


async def evaluate_embedding(
    pairs: list[LabeledPair] = SMOKE_PAIRS,
    embedder: Embedder = embedding_client,
) -> dict[str, Any]:
    texts = [text for pair in pairs for text in (pair.task, pair.experience)]
    started = time.perf_counter()
    vectors = await embedder.embed(texts)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    if not vectors or any(text not in vectors for text in texts):
        return {
            "status": "UNAVAILABLE",
            "elapsedMs": elapsed_ms,
            "metrics": None,
            "reason": getattr(embedder, "last_status", "EMBEDDING_UNAVAILABLE"),
        }
    rows = [
        {
            "task": pair.task,
            "label": pair.label,
            "score": max(0.0, min(1.0, _cosine(vectors[pair.task], vectors[pair.experience]))),
        }
        for pair in pairs
    ]
    return {"status": "CALCULATED", "elapsedMs": elapsed_ms, "metrics": _metrics(rows)}


async def benchmark() -> dict[str, Any]:
    baseline_started = time.perf_counter()
    baseline = _metrics(_baseline_rows(SMOKE_PAIRS))
    baseline_elapsed_ms = round((time.perf_counter() - baseline_started) * 1000, 2)
    embedding = await evaluate_embedding(SMOKE_PAIRS)
    return {
        "dataset": "bundled-smoke-v1",
        "datasetWarning": "Replace smoke examples with human-labeled anonymized data before choosing a threshold.",
        "baselineTokenOverlap": {"elapsedMs": baseline_elapsed_ms, "metrics": baseline},
        "embedding": embedding,
    }


def main() -> None:
    print(json.dumps(asyncio.run(benchmark()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
