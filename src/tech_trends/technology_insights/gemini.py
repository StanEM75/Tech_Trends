"""Vertex AI global endpoint for structured TLDR extraction."""

import logging
import random
import re
import threading
import time
from collections import Counter
from typing import Any

import google.auth
from google.auth.transport.requests import AuthorizedSession, Request

MODEL = "gemini-3.5-flash-lite"
logger = logging.getLogger(__name__)


def estimate_usd(tokens: Counter) -> float:
    """Global standard USD rates per million tokens, including reasoning."""
    cached = tokens["cachedContentTokenCount"]
    return (
        (tokens["promptTokenCount"] - cached) * 0.30
        + cached * 0.03
        + (tokens["candidatesTokenCount"] + tokens["thoughtsTokenCount"]) * 2.50
    ) / 1e6


class Gemini:
    def __init__(self, project: str) -> None:
        if not re.fullmatch(r"[a-z0-9-]+", project):
            raise ValueError("Set GCP_PROJECT_ID to a valid Google Cloud project")
        self.url = f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/publishers/google/models/{MODEL}:generateContent"
        self.credentials, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        self.credentials.refresh(Request())
        self.local = threading.local()
        self.lock = threading.Lock()
        self.tokens = Counter()
        self.calls = 0
        self.retries = 0

    def generate(self, prompt: str, body: str, schema: dict[str, Any]) -> str:
        if not hasattr(self.local, "session"):
            self.local.session = AuthorizedSession(self.credentials)
        payload = {
            "systemInstruction": {"parts": [{"text": prompt}]},
            "contents": [{"role": "user", "parts": [{"text": body}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
                "maxOutputTokens": 2048,
                "thinkingConfig": {"thinkingLevel": "MINIMAL"},
            },
        }
        for attempt in range(4):
            response = self.local.session.post(self.url, json=payload, timeout=(10, 90))
            if response.status_code not in (429, 500, 502, 503, 504) or attempt == 3:
                response.raise_for_status()
                break
            with self.lock:
                self.retries += 1
            logger.warning(
                "Vertex AI HTTP %d, retry %d", response.status_code, attempt + 1
            )
            time.sleep(2**attempt + random.random())
        data = response.json()
        usage = data["usageMetadata"]
        with self.lock:
            self.calls += 1
            self.tokens.update({k: v for k, v in usage.items() if isinstance(v, int)})
        candidates = data.get("candidates", [])
        if not candidates or candidates[0].get("finishReason") != "STOP":
            raise ValueError("Vertex AI did not return a complete answer")
        return "".join(
            part.get("text", "")
            for part in candidates[0]["content"]["parts"]
            if not part.get("thought")
        )
