from __future__ import annotations

import re

from openai import OpenAI

from ai_secretary.llm.base import BaseLLM, LLMResponse

OLLAMA_BASE_URL = "http://localhost:11434/v1"

# Qwen3 thinking models use reasoning tokens that count against max_tokens.
# Multiply the requested max_tokens by this factor so the actual answer
# isn't truncated by the internal chain-of-thought.
_THINKING_BUDGET_MULTIPLIER = 4

_THINK_TAG_RE = re.compile(r"<think>.*?</think>\s*", flags=re.DOTALL)


def _strip_think_tags(text: str) -> str:
    """Remove <think>...</think> blocks that may leak into content."""
    return _THINK_TAG_RE.sub("", text).strip()


class OllamaClient(BaseLLM):
    """Ollama client using the OpenAI-compatible API."""

    def __init__(self, model: str = "qwen3:latest", base_url: str = OLLAMA_BASE_URL):
        self._client = OpenAI(api_key="ollama", base_url=base_url)
        self._model_name = model

    def _call(self, messages: list[dict], temperature: float, max_tokens: int) -> LLMResponse:
        response = self._client.chat.completions.create(
            model=self._model_name,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens * _THINKING_BUDGET_MULTIPLIER,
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

    def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> LLMResponse:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        return self._call(messages, temperature, max_tokens)

    def generate_chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> LLMResponse:
        api_messages = []
        if system_prompt:
            api_messages.append({"role": "system", "content": system_prompt})
        for msg in messages:
            api_messages.append({"role": msg["role"], "content": msg["content"]})
        return self._call(api_messages, temperature, max_tokens)

    def name(self) -> str:
        return f"ollama:{self._model_name}"
