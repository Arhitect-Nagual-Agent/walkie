"""The models the brain thinks with: one call in, tool calls (or text) out.

Two wire formats cover almost everything: Gemini's own (``generateContent``) and the OpenAI one (OpenRouter, Groq,
NVIDIA, Ollama, vLLM, LM Studio…). With tools the model *must* call one (Gemini «ANY», OpenAI «required»): a spoken
answer is itself a tool, ``reply``, so walkie always knows whether something is to be done. A failure is logged and
returns None — the caller decides what to say.

To add a provider: a class with ``name`` and ``call(system, turns, tools, timeout) -> Reply | None``, and a line in
``make_models``.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

import httpx

if TYPE_CHECKING:
    from walkie.speech import Speech

log = logging.getLogger("walkie")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
MAX_TOKENS = 1024
TEMPERATURE = 0.2
# Your own words go to your own sessions as you said them, swearing included: no filter between you and your agent
GEMINI_SAFETY = [{"category": f"HARM_CATEGORY_{name}", "threshold": "BLOCK_NONE"}
                 for name in ("HARASSMENT", "HATE_SPEECH", "SEXUALLY_EXPLICIT", "DANGEROUS_CONTENT")]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict  # JSON schema of an object


@dataclass
class Reply:
    calls: list[tuple[str, dict]] = field(default_factory=list)
    text: str = ""
    stream: Speech | None = None  # words said as the brain writes them (walkie.claude_live): the rest comes later


class Model(Protocol):
    name: str

    def call(self, system: str, turns: list[tuple[str, str]], tools: list[Tool], timeout: float) -> Reply | None:
        """``turns`` — (role, text) with role «user» or «model», the newest last."""


class Gemini:
    def __init__(self, model: str, key: str, client: httpx.Client | None = None, thinking: str = "minimal") -> None:
        self.name, self._key, self._thinking = model, key, thinking
        self._client = client or httpx.Client(timeout=30)

    def call(self, system: str, turns: list[tuple[str, str]], tools: list[Tool], timeout: float) -> Reply | None:
        generation: dict = {"maxOutputTokens": MAX_TOKENS, "temperature": TEMPERATURE}
        if self.name.startswith("gemini-3"):  # the thinking level is Gemini 3's; older models refuse the field
            generation["thinkingConfig"] = {"thinkingLevel": self._thinking}
        body: dict = {"systemInstruction": {"parts": [{"text": system}]},
                      "contents": [{"role": role, "parts": [{"text": text}]} for role, text in turns],
                      "generationConfig": generation, "safetySettings": GEMINI_SAFETY}
        if tools:
            body["tools"] = [{"functionDeclarations": [_gemini_tool(t) for t in tools]}]
            body["toolConfig"] = {"functionCallingConfig": {"mode": "ANY"}}
        try:
            answer = self._client.post(GEMINI_URL.format(self.name), headers={"x-goog-api-key": self._key},
                                       json=body, timeout=timeout)
            if answer.status_code != 200:
                log.warning("%s: HTTP %s %s", self.name, answer.status_code, answer.text[:200])
                return None
            parts = answer.json()["candidates"][0].get("content", {}).get("parts", [])
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as error:
            log.warning("%s: %s %s", self.name, type(error).__name__, error)
            return None
        reply = Reply(calls=[(p["functionCall"]["name"], p["functionCall"].get("args") or {})
                             for p in parts if "functionCall" in p],
                      text="".join(p.get("text", "") for p in parts if not p.get("thought")).strip())
        if not reply.calls and not reply.text:
            log.warning("%s: an empty answer", self.name)
            return None
        return reply


class OpenAICompatible:
    def __init__(self, base_url: str, model: str, key: str, client: httpx.Client | None = None) -> None:
        self.name, self._key = model, key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._client = client or httpx.Client(timeout=30)

    def call(self, system: str, turns: list[tuple[str, str]], tools: list[Tool], timeout: float) -> Reply | None:
        messages = [{"role": "system", "content": system}]
        messages += [{"role": "assistant" if role == "model" else "user", "content": text} for role, text in turns]
        body: dict = {"model": self.name, "messages": messages, "temperature": TEMPERATURE, "max_tokens": MAX_TOKENS}
        if tools:
            body["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                               "parameters": t.parameters}} for t in tools]
            body["tool_choice"] = "required"
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        try:
            answer = self._client.post(self._url, headers=headers, json=body, timeout=timeout)
            if answer.status_code != 200:
                log.warning("%s: HTTP %s %s", self.name, answer.status_code, answer.text[:200])
                return None
            message = answer.json()["choices"][0]["message"]
            calls = [(c["function"]["name"], json.loads(c["function"].get("arguments") or "{}"))
                     for c in message.get("tool_calls") or []]
        except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as error:
            log.warning("%s: %s %s", self.name, type(error).__name__, error)
            return None
        reply = Reply(calls=calls, text=(message.get("content") or "").strip())
        if not reply.calls and not reply.text:
            log.warning("%s: an empty answer", self.name)
            return None
        return reply


def make_models(config) -> list[Model]:
    """The brain's models from the settings, main first: an OpenAI-compatible endpoint when one is set, else
    Gemini; then the spare one, if set."""
    models: list[Model] = []
    if config.llm_url and config.llm_model:
        models.append(OpenAICompatible(config.llm_url, config.llm_model, config.llm_key))
    elif config.gemini_key:
        models.append(Gemini(config.gemini_model, config.gemini_key))
    if config.spare_url and config.spare_model:
        models.append(OpenAICompatible(config.spare_url, config.spare_model, config.spare_key))
    return models


def _gemini_tool(tool: Tool) -> dict:
    declared = {"name": tool.name, "description": tool.description}
    if tool.parameters.get("properties"):
        declared["parameters"] = _gemini_schema(tool.parameters)
    return declared


def _gemini_schema(schema: dict) -> dict:
    """JSON schema → Gemini's OpenAPI subset: upper-case types, «format: enum» beside an enum."""
    out = {key: value for key, value in schema.items() if key not in ("type", "properties", "items")}
    if "type" in schema:
        out["type"] = schema["type"].upper()
    if "properties" in schema:
        out["properties"] = {name: _gemini_schema(sub) for name, sub in schema["properties"].items()}
    if "items" in schema:
        out["items"] = _gemini_schema(schema["items"])
    if "enum" in schema:
        out["format"] = "enum"
    return out
