"""
Turns a raw transcript into a summary, key decisions, and structured
action items — using either OpenAI or Gemini behind one shared interface.

Design: a tiny strategy pattern (LLMProvider) so app.py never needs to
know which vendor is active. Swapping providers is a one-line config
change (config.LLM_PROVIDER / the sidebar dropdown), not a rewrite.
"""
import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date


class LLMUnavailable(RuntimeError):
    """Raised when the chosen provider's SDK isn't installed or key is missing."""


# ---------------------------------------------------------------------
# Provider strategy
# ---------------------------------------------------------------------
class LLMProvider(ABC):
    @abstractmethod
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Return the raw text completion for a system + user prompt pair."""


class OpenAIProvider(LLMProvider):
    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise LLMUnavailable("No OpenAI API key was provided.")
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise LLMUnavailable("Run: pip install -U openai") from exc
        self._client = OpenAI(api_key=api_key)
        self._model = model

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        resp = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
        )
        return resp.choices[0].message.content or ""


class GeminiProvider(LLMProvider):
    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise LLMUnavailable("No Gemini API key was provided.")
        try:
            import google.generativeai as genai
        except ImportError as exc:
            raise LLMUnavailable("Run: pip install -U google-generativeai") from exc
        genai.configure(api_key=api_key)
        self._model = genai.GenerativeModel(model)

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        resp = self._model.generate_content(f"{system_prompt}\n\n{user_prompt}")
        return resp.text or ""


def get_provider(name: str, api_key: str, model: str) -> LLMProvider:
    if name == "OpenAI":
        return OpenAIProvider(api_key, model)
    if name == "Gemini":
        return GeminiProvider(api_key, model)
    raise ValueError(f"Unknown provider: {name}")


# ---------------------------------------------------------------------
# Data shapes
# ---------------------------------------------------------------------
@dataclass
class ActionItemDraft:
    task: str
    owner: str = "Unassigned"
    deadline: str = ""   # ISO date string, "" if none mentioned
    priority: str = "Medium"


@dataclass
class MeetingAnalysis:
    title: str
    summary: str
    key_decisions: list[str] = field(default_factory=list)
    action_items: list[ActionItemDraft] = field(default_factory=list)


# ---------------------------------------------------------------------
# Prompting
# ---------------------------------------------------------------------
_SYSTEM_PROMPT = """You are an exacting executive assistant who turns raw meeting \
transcripts into structured minutes. You never invent facts that aren't supported \
by the transcript. If the transcript doesn't mention a deadline or owner for a task, \
leave that field blank rather than guessing.

Always respond with a single valid JSON object and nothing else (no markdown fences, \
no commentary), matching exactly this schema:

{
  "title": "short descriptive meeting title, max 8 words",
  "summary": "3-6 sentence executive summary of what was discussed and decided",
  "key_decisions": ["decision 1", "decision 2"],
  "action_items": [
    {"task": "...", "owner": "name or 'Unassigned'", "deadline": "YYYY-MM-DD or ''", "priority": "High|Medium|Low"}
  ]
}
"""


def _build_user_prompt(transcript: str) -> str:
    today = date.today().isoformat()
    return (
        f"Today's date is {today}, in case the transcript references relative "
        f"dates like 'next Friday' or 'by end of month' — resolve those to real "
        f"calendar dates in the deadline field when you can.\n\n"
        f"TRANSCRIPT:\n{transcript}"
    )


def _extract_json(raw: str) -> dict:
    """LLMs sometimes wrap JSON in prose or code fences despite instructions; recover it."""
    raw = raw.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", raw, re.DOTALL)
    if fence_match:
        raw = fence_match.group(1)
    else:
        brace_match = re.search(r"\{.*\}", raw, re.DOTALL)
        if brace_match:
            raw = brace_match.group(0)
    return json.loads(raw)


def analyze_transcript(transcript: str, provider: LLMProvider) -> MeetingAnalysis:
    """Single LLM call that returns summary + decisions + action items together,
    so they stay consistent with each other (and it's one API call, not four)."""
    raw = provider.complete(_SYSTEM_PROMPT, _build_user_prompt(transcript))

    try:
        data = _extract_json(raw)
    except (json.JSONDecodeError, AttributeError) as exc:
        raise ValueError(
            f"The model's response wasn't valid JSON, so it couldn't be parsed:\n{raw[:500]}"
        ) from exc

    items = [
        ActionItemDraft(
            task=item.get("task", "").strip(),
            owner=(item.get("owner") or "Unassigned").strip(),
            deadline=(item.get("deadline") or "").strip(),
            priority=item.get("priority") if item.get("priority") in ("High", "Medium", "Low") else "Medium",
        )
        for item in data.get("action_items", [])
        if item.get("task")
    ]

    return MeetingAnalysis(
        title=data.get("title", "Untitled Meeting").strip(),
        summary=data.get("summary", "").strip(),
        key_decisions=[d.strip() for d in data.get("key_decisions", []) if d.strip()],
        action_items=items,
    )
