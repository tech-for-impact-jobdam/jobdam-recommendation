"""Small async OpenAI Embeddings client with process-local caching."""

import asyncio
import json
import os
import urllib.error
import urllib.request
from typing import Any


class EmbeddingClient:
    def __init__(self) -> None:
        self._cache: dict[str, list[float]] = {}
        self.last_status = "UNCONFIGURED"

    async def embed(self, texts: list[str]) -> dict[str, list[float]] | None:
        unique = [text for text in dict.fromkeys(texts) if text and text not in self._cache]
        if not unique:
            self.last_status = "CACHE"
            return {text: self._cache[text] for text in texts if text in self._cache}
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            self.last_status = "UNCONFIGURED"
            return None

        body = json.dumps(
            {
                "model": os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"),
                "input": unique,
            }
        ).encode()
        request = urllib.request.Request(
            os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
            + "/embeddings",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            response = await asyncio.to_thread(urllib.request.urlopen, request, timeout=10)
            payload = json.loads(response.read())
            rows = sorted(payload.get("data", []), key=lambda row: row.get("index", 0))
            if len(rows) != len(unique):
                raise ValueError("embedding response length mismatch")
            for text, row in zip(unique, rows):
                vector = row.get("embedding")
                if not isinstance(vector, list) or not vector:
                    raise ValueError("embedding vector missing")
                self._cache[text] = [float(value) for value in vector]
            self.last_status = "CALCULATED"
            return {text: self._cache[text] for text in texts if text in self._cache}
        except (OSError, ValueError, TypeError, json.JSONDecodeError, urllib.error.URLError):
            self.last_status = "FALLBACK"
            return None


embedding_client = EmbeddingClient()
