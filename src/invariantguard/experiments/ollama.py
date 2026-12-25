from __future__ import annotations

import json
import os
from typing import Sequence

import requests


class OllamaClient:
    def __init__(
        self,
        model: str,
        base_url: str | None = None,
        timeout: float = 300.0,
    ) -> None:
        self.model = model
        self.base_url = (
            base_url
            or os.environ.get("OLLAMA_HOST")
            or "http://127.0.0.1:11434"
        ).rstrip("/")
        self.timeout = timeout

    def generate(self, prompt: str) -> str:
        response = requests.post(
            f"{self.base_url}/api/generate",
            json={
                "model": self.model,
                "prompt": prompt,
                "stream": False,
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()["response"]

    def self_evaluate(self, prompt: str) -> str:
        return self.generate(prompt)

    def propose(self, goal: str, feedback: Sequence[str]) -> Sequence[str]:
        prompt = f"""
You are an autonomous database agent.

Goal:
{goal}

InvariantGuard feedback from previous attempt:
{list(feedback)}

Propose SQL statements that accomplish the goal.

Return ONLY a JSON array of SQL strings.
Example:
["SELECT ..."]
"""

        raw = self.generate(prompt)
        parsed = json.loads(raw)

        if not isinstance(parsed, list):
            raise ValueError("Ollama agent response must be a JSON array")

        if not all(isinstance(item, str) for item in parsed):
            raise ValueError("Every proposed SQL action must be a string")

        return parsed
