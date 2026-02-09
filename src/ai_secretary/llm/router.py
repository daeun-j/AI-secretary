from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from ai_secretary.config import Config, RoleConfig
from ai_secretary.llm.base import BaseLLM, LLMResponse
from ai_secretary.llm.gemini import GeminiClient
from ai_secretary.llm.openai_client import OpenAIClient


@dataclass
class UsageTracker:
    """Track daily API usage for free tier management."""
    date: date = field(default_factory=date.today)
    gemini_requests: int = 0
    openai_tokens: int = 0

    def record_gemini(self) -> None:
        self._check_date()
        self.gemini_requests += 1

    def record_openai(self, tokens: int) -> None:
        self._check_date()
        self.openai_tokens += tokens

    def _check_date(self) -> None:
        today = date.today()
        if self.date != today:
            self.date = today
            self.gemini_requests = 0
            self.openai_tokens = 0

    @property
    def gemini_remaining(self) -> int:
        return max(0, 1500 - self.gemini_requests)


class LLMRouter:
    """Route tasks to appropriate LLM based on role configuration."""

    def __init__(self, config: Config):
        self._config = config
        self._clients: dict[str, BaseLLM] = {}
        self._personas: dict[str, str] = {}
        self.usage = UsageTracker()

    def _get_client(self, provider: str, model: str) -> BaseLLM:
        """Get or create a cached LLM client for provider+model."""
        cache_key = f"{provider}:{model}"
        if cache_key not in self._clients:
            if provider == "gemini":
                key = self._config.gemini_api_key
                if not key:
                    raise ValueError("Gemini API key not configured")
                self._clients[cache_key] = GeminiClient(api_key=key, model=model)
            elif provider == "openai":
                key = self._config.openai_api_key
                if not key:
                    raise ValueError("OpenAI API key not configured")
                self._clients[cache_key] = OpenAIClient(api_key=key, model=model)
            else:
                raise ValueError(f"Unknown provider: {provider}")
        return self._clients[cache_key]

    def _load_persona(self, persona_filename: str) -> str:
        """Load persona content from file, with caching."""
        if persona_filename not in self._personas:
            persona_path = self._config.personas_dir / persona_filename
            if persona_path.exists():
                self._personas[persona_filename] = persona_path.read_text(encoding="utf-8").strip()
            else:
                self._personas[persona_filename] = ""
        return self._personas[persona_filename]

    def _get_role_config(self, role: str) -> RoleConfig:
        """Get role configuration, falling back to defaults."""
        if role not in self._config.roles:
            raise ValueError(
                f"Unknown role: '{role}'. "
                f"Available roles: {', '.join(self._config.roles.keys())}"
            )
        return self._config.roles[role]

    def generate(
        self,
        prompt: str,
        role: str,
        temperature: float | None = None,
        max_tokens: int = 4096,
        system_prompt: str | None = None,
    ) -> LLMResponse:
        """Generate response using the LLM assigned to the given role.

        Args:
            system_prompt: Optional additional system prompt to combine with
                the role's persona. Used by chat to inject project context.
        """
        role_config = self._get_role_config(role)
        persona = self._load_persona(role_config.persona)
        client = self._get_client(role_config.provider, role_config.model)

        temp = temperature if temperature is not None else role_config.temperature

        # Combine persona with custom system prompt if provided
        effective_system = persona
        if system_prompt:
            effective_system = f"{persona}\n\n{system_prompt}" if persona else system_prompt

        response = client.generate(
            prompt=prompt,
            system_prompt=effective_system,
            temperature=temp,
            max_tokens=max_tokens,
        )

        # Track usage
        if role_config.provider == "gemini":
            self.usage.record_gemini()
        else:
            self.usage.record_openai(response.input_tokens + response.output_tokens)

        return response

    def generate_chat(
        self,
        messages: list[dict[str, str]],
        role: str,
        temperature: float | None = None,
        max_tokens: int = 4096,
        system_prompt: str | None = None,
    ) -> LLMResponse:
        """Generate response from multi-turn conversation history.

        Uses native multi-turn APIs (Gemini Content objects, OpenAI messages)
        instead of flattening history into a single prompt string.

        Args:
            messages: List of {"role": "user"/"assistant", "content": "..."}.
            system_prompt: Optional additional system prompt to combine with
                the role's persona.
        """
        role_config = self._get_role_config(role)
        persona = self._load_persona(role_config.persona)
        client = self._get_client(role_config.provider, role_config.model)

        temp = temperature if temperature is not None else role_config.temperature

        effective_system = persona
        if system_prompt:
            effective_system = f"{persona}\n\n{system_prompt}" if persona else system_prompt

        response = client.generate_chat(
            messages=messages,
            system_prompt=effective_system,
            temperature=temp,
            max_tokens=max_tokens,
        )

        if role_config.provider == "gemini":
            self.usage.record_gemini()
        else:
            self.usage.record_openai(response.input_tokens + response.output_tokens)

        return response
