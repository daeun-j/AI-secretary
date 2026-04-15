from __future__ import annotations

import json as _json
import re

import requests
from openai import OpenAI

from ai_secretary.llm.base import BaseLLM, LLMResponse

OLLAMA_BASE_URL = "http://localhost:11434/v1"
OLLAMA_NATIVE_URL = "http://localhost:11434"

# Models that use internal thinking tokens (e.g. Qwen3) need a larger
# max_tokens budget so the visible answer isn't truncated by chain-of-thought.
_THINKING_MODELS = {"qwen3"}
_THINKING_BUDGET_MULTIPLIER = 4

_THINK_TAG_RE = re.compile(r"<think>.*?</think>\s*", flags=re.DOTALL)


def _strip_think_tags(text: str) -> str:
    """Remove <think>...</think> blocks that may leak into content."""
    return _THINK_TAG_RE.sub("", text).strip()


def _is_thinking_model(model: str) -> bool:
    """Check if the model uses internal thinking tokens."""
    return any(t in model.lower() for t in _THINKING_MODELS)


class OllamaClient(BaseLLM):
    """Ollama client using the OpenAI-compatible API.

    For tasks that don't need reasoning, pass ``think=False`` to
    ``generate()`` / ``generate_chat()`` to disable thinking mode.
    This uses Ollama's native API (the OpenAI-compat endpoint ignores
    the think parameter).
    """

    def __init__(self, model: str = "gemma4:26b", base_url: str = OLLAMA_BASE_URL):
        self._client = OpenAI(api_key="ollama", base_url=base_url)
        self._model_name = model
        self._native_url = OLLAMA_NATIVE_URL

    def _call(self, messages: list[dict], temperature: float, max_tokens: int) -> LLMResponse:
        effective_max = max_tokens
        if _is_thinking_model(self._model_name):
            effective_max = max_tokens * _THINKING_BUDGET_MULTIPLIER

        response = self._client.chat.completions.create(
            model=self._model_name,
            messages=messages,
            temperature=temperature,
            max_tokens=effective_max,
        )
        choice = response.choices[0]
        text = _strip_think_tags(choice.message.content or "")
        usage = response.usage
        return LLMResponse(
            content=text,
            model=self._model_name,
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
        )

    def _call_native(self, messages: list[dict], temperature: float, max_tokens: int) -> LLMResponse:
        """Call Ollama's native API with think=false (no thinking overhead)."""
        payload = {
            "model": self._model_name,
            "messages": messages,
            "think": False,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        resp = requests.post(
            f"{self._native_url}/api/chat",
            json=payload,
            timeout=300,
        )
        resp.raise_for_status()
        data = resp.json()
        text = data.get("message", {}).get("content", "")
        return LLMResponse(
            content=text,
            model=self._model_name,
            input_tokens=data.get("prompt_eval_count", 0),
            output_tokens=data.get("eval_count", 0),
        )

    def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        think: bool = True,
    ) -> LLMResponse:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        if think:
            return self._call(messages, temperature, max_tokens)
        return self._call_native(messages, temperature, max_tokens)

    def generate_chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
        think: bool = True,
    ) -> LLMResponse:
        api_messages = []
        if system_prompt:
            api_messages.append({"role": "system", "content": system_prompt})
        for msg in messages:
            api_messages.append({"role": msg["role"], "content": msg["content"]})
        if think:
            return self._call(api_messages, temperature, max_tokens)
        return self._call_native(api_messages, temperature, max_tokens)

    def name(self) -> str:
        return f"ollama:{self._model_name}"
