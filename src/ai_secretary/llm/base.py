from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class LLMResponse:
    content: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


class BaseLLM(ABC):
    """Abstract LLM interface."""

    @abstractmethod
    def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> LLMResponse:
        ...

    def generate_chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str = "",
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> LLMResponse:
        """Generate response from multi-turn conversation history.

        Args:
            messages: List of {"role": "user"/"assistant", "content": "..."}.
            system_prompt: System instructions for the model.
        """
        # Default: flatten to single prompt (subclasses override for native support)
        parts = []
        for msg in messages:
            role_label = "User" if msg["role"] == "user" else "Assistant"
            parts.append(f"{role_label}: {msg['content']}")
        prompt = "\n\n".join(parts)
        return self.generate(prompt, system_prompt, temperature, max_tokens)

    @abstractmethod
    def name(self) -> str:
        ...
