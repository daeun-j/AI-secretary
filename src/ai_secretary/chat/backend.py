"""Chat backend abstraction — API, Gemini CLI, Claude CLI, and Codex CLI."""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)
from pathlib import Path


class BackendType(Enum):
    API = "api"
    GEMINI = "gemini"
    CLAUDE = "claude"
    CODEX = "codex"


@dataclass
class CLIResponse:
    """Response from a CLI backend invocation."""
    content: str
    session_id: str | None = None
    cost_usd: float | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""
    raw_json: dict = field(default_factory=dict)


class ChatBackend(ABC):
    """Abstract base for chat backends."""

    name: str = ""

    @abstractmethod
    def is_available(self) -> bool:
        """Check if this backend is installed and usable."""
        ...

    @abstractmethod
    def build_interactive_cmd(
        self,
        system_prompt_path: Path,
        working_dir: Path,
    ) -> list[str]:
        """Build the command list for interactive (passthrough) mode.

        Returns the command + args to launch. Environment variables are
        handled separately via ``get_env()``.
        """
        ...

    @abstractmethod
    def get_env(self, system_prompt_path: Path) -> dict[str, str]:
        """Return extra environment variables needed for this backend."""
        ...

    @abstractmethod
    def send_message(
        self,
        prompt: str,
        system_prompt_path: Path,
        working_dir: Path,
        session_id: str | None = None,
        timeout: int = 900,
    ) -> CLIResponse:
        """Send a single message in non-interactive (-p) mode.

        Used by evaluate mode. Returns parsed response.
        """
        ...


# ---------------------------------------------------------------------------
# Gemini CLI backend
# ---------------------------------------------------------------------------

class GeminiCLIBackend(ChatBackend):
    """Backend using the ``gemini`` CLI."""

    name = "Gemini"

    def __init__(self, approval_mode: str = "yolo") -> None:
        self.approval_mode = approval_mode

    def is_available(self) -> bool:
        return shutil.which("gemini") is not None

    def build_interactive_cmd(
        self,
        system_prompt_path: Path,
        working_dir: Path,
    ) -> list[str]:
        cmd = ["gemini"]
        if self.approval_mode:
            cmd += ["--approval-mode", self.approval_mode]
        return cmd

    def get_env(self, system_prompt_path: Path) -> dict[str, str]:
        env = os.environ.copy()
        env["GEMINI_SYSTEM_MD"] = str(system_prompt_path)
        return env

    def send_message(
        self,
        prompt: str,
        system_prompt_path: Path,
        working_dir: Path,
        session_id: str | None = None,
        timeout: int = 900,
    ) -> CLIResponse:
        cmd = [
            "gemini", "-p", prompt,
            "--output-format", "json",
        ]
        if self.approval_mode:
            cmd += ["--approval-mode", self.approval_mode]
        if session_id:
            cmd += ["--resume", session_id]

        env = self.get_env(system_prompt_path)
        result = subprocess.run(
            cmd, capture_output=True, text=True,
            cwd=working_dir, env=env, timeout=timeout,
        )
        return self._parse_response(result)

    @staticmethod
    def _parse_response(result: subprocess.CompletedProcess) -> CLIResponse:
        """Parse Gemini CLI JSON output."""
        text = result.stdout.strip()
        if not text:
            return CLIResponse(
                content=result.stderr.strip() or "(no response)",
            )
        # Try JSON parse
        try:
            data = json.loads(text)
            return CLIResponse(
                content=data.get("response", data.get("text", text)),
                session_id=str(data.get("session", {}).get("id", "")),
                raw_json=data,
            )
        except (json.JSONDecodeError, TypeError):
            # Fallback: treat entire output as plain text
            return CLIResponse(content=text)


# ---------------------------------------------------------------------------
# Claude CLI backend
# ---------------------------------------------------------------------------

class ClaudeCLIBackend(ChatBackend):
    """Backend using the ``claude`` CLI (Claude Code)."""

    name = "Claude"

    # Known install locations for the claude binary (fallback when not in PATH).
    _KNOWN_PATHS = [
        "/Applications/cmux.app/Contents/Resources/bin/claude",
        os.path.expanduser("~/.claude/local/claude"),
        os.path.expanduser("~/.local/bin/claude"),
        "/usr/local/bin/claude",
    ]

    def __init__(
        self,
        tools: list[str] | None = None,
    ) -> None:
        self.tools = tools or [
            "WebSearch", "WebFetch", "Read", "Bash", "Glob", "Grep",
        ]
        self._claude_bin: str | None = None

    def _resolve_binary(self) -> str | None:
        """Find the claude binary, caching the result."""
        if self._claude_bin is not None:
            return self._claude_bin
        found = shutil.which("claude")
        if not found:
            for path in self._KNOWN_PATHS:
                if os.path.isfile(path) and os.access(path, os.X_OK):
                    found = path
                    break
        self._claude_bin = found or ""
        return found

    def is_available(self) -> bool:
        return bool(self._resolve_binary())

    def build_interactive_cmd(
        self,
        system_prompt_path: Path,
        working_dir: Path,
    ) -> list[str]:
        claude = self._resolve_binary() or "claude"
        cmd = [
            claude,
            "--system-prompt-file", str(system_prompt_path),
        ]
        if self.tools:
            cmd += ["--allowedTools", ",".join(self.tools)]
        return cmd

    def get_env(self, system_prompt_path: Path) -> dict[str, str]:
        return os.environ.copy()

    def send_message(
        self,
        prompt: str,
        system_prompt_path: Path,
        working_dir: Path,
        session_id: str | None = None,
        timeout: int = 900,
        max_retries: int = 3,
    ) -> CLIResponse:
        claude = self._resolve_binary() or "claude"
        cmd = [
            claude, "-p", prompt,
            "--system-prompt-file", str(system_prompt_path),
            "--output-format", "json",
            "--verbose",
            "--max-turns", "30",
        ]
        if self.tools:
            cmd += ["--allowedTools", ",".join(self.tools)]
        if session_id:
            cmd += ["--resume", session_id]

        for attempt in range(max_retries):
            result = subprocess.run(
                cmd, capture_output=True, text=True,
                cwd=working_dir, timeout=timeout,
            )
            response = self._parse_response(result)

            # Retry on transient API errors (500, 529 overloaded)
            if response.content and (
                "API Error: 5" in response.content
                or '"overloaded_error"' in response.content
                or '"api_error"' in response.content
            ):
                if attempt < max_retries - 1:
                    wait = 2 ** (attempt + 1)  # 2s, 4s
                    logger.warning(
                        "Claude CLI returned API error (attempt %d/%d), "
                        "retrying in %ds...",
                        attempt + 1, max_retries, wait,
                    )
                    time.sleep(wait)
                    continue
            return response

        return response  # return last attempt's response

    @staticmethod
    def _parse_response(result: subprocess.CompletedProcess) -> CLIResponse:
        """Parse Claude CLI JSON output.

        With ``--verbose``, output is a JSON array of events. The last
        ``type=result`` entry contains metadata; assistant text lives in
        ``type=assistant`` entries.  Without ``--verbose``, output is a
        single JSON object with a ``result`` field.
        """
        text = result.stdout.strip()
        if not text:
            return CLIResponse(
                content=result.stderr.strip() or "(no response)",
            )
        try:
            data = json.loads(text)

            # --verbose: JSON array of events
            if isinstance(data, list):
                result_item = {}
                assistant_texts: list[str] = []
                for item in data:
                    if item.get("type") == "result":
                        result_item = item
                    elif item.get("type") == "assistant":
                        for block in item.get("message", {}).get("content", []):
                            if block.get("type") == "text" and block.get("text"):
                                assistant_texts.append(block["text"])
                content = result_item.get("result") or "\n\n".join(assistant_texts)
                return CLIResponse(
                    content=content or "(no response)",
                    session_id=result_item.get("session_id", ""),
                    cost_usd=result_item.get("cost_usd") or result_item.get("total_cost_usd"),
                    input_tokens=result_item.get("usage", {}).get("input_tokens", 0),
                    output_tokens=result_item.get("usage", {}).get("output_tokens", 0),
                    model=result_item.get("model", ""),
                    raw_json=result_item,
                )

            # Non-verbose: single JSON object
            return CLIResponse(
                content=data.get("result", text),
                session_id=data.get("session_id", ""),
                cost_usd=data.get("cost_usd") or data.get("total_cost_usd"),
                input_tokens=data.get("input_tokens", 0),
                output_tokens=data.get("output_tokens", 0),
                model=data.get("model", ""),
                raw_json=data,
            )
        except (json.JSONDecodeError, TypeError):
            return CLIResponse(content=text)


# ---------------------------------------------------------------------------
# Codex CLI backend
# ---------------------------------------------------------------------------

class CodexCLIBackend(ChatBackend):
    """Backend using the OpenAI ``codex`` CLI.

    Uses ``codex exec`` for non-interactive mode with ``--json`` for JSONL
    output. System prompt is passed via ``-c instructions="..."``.
    """

    name = "Codex"

    def __init__(self, approval_mode: str = "full-auto") -> None:
        self.approval_mode = approval_mode

    def is_available(self) -> bool:
        return shutil.which("codex") is not None

    def build_interactive_cmd(
        self,
        system_prompt_path: Path,
        working_dir: Path,
    ) -> list[str]:
        cmd = ["codex"]
        if system_prompt_path and system_prompt_path.exists():
            instructions = system_prompt_path.read_text(encoding="utf-8")
            cmd += ["-c", f"instructions={instructions}"]
        return cmd

    def get_env(self, system_prompt_path: Path) -> dict[str, str]:
        return os.environ.copy()

    def send_message(
        self,
        prompt: str,
        system_prompt_path: Path,
        working_dir: Path,
        session_id: str | None = None,
        timeout: int = 900,
        max_retries: int = 3,
    ) -> CLIResponse:
        cmd = ["codex", "exec", "--json"]
        if self.approval_mode:
            cmd += [f"--{self.approval_mode}"]

        # System prompt via -c instructions="..."
        if system_prompt_path and system_prompt_path.exists():
            instructions = system_prompt_path.read_text(encoding="utf-8")
            cmd += ["-c", f"instructions={instructions}"]

        # Session resume
        if session_id:
            cmd += ["resume", session_id]
            cmd.append(prompt)
        else:
            cmd.append(prompt)

        for attempt in range(max_retries):
            result = subprocess.run(
                cmd, capture_output=True, text=True,
                cwd=working_dir, timeout=timeout,
            )
            response = self._parse_response(result)

            # Retry on transient errors
            if response.content and (
                "rate" in response.content.lower()
                or "overloaded" in response.content.lower()
                or "server error" in response.content.lower()
            ):
                if attempt < max_retries - 1:
                    wait = 2 ** (attempt + 1)
                    logger.warning(
                        "Codex CLI returned error (attempt %d/%d), "
                        "retrying in %ds...",
                        attempt + 1, max_retries, wait,
                    )
                    time.sleep(wait)
                    continue
            return response

        return response  # return last attempt's response

    @staticmethod
    def _parse_response(result: subprocess.CompletedProcess) -> CLIResponse:
        """Parse Codex CLI JSONL output.

        Output is JSONL (one JSON object per line). We look for:
        - ``type=item.completed`` with ``item.type=agent_message`` for text
        - ``type=turn.completed`` for usage stats
        - ``type=thread.started`` for session/thread ID
        """
        text = result.stdout.strip()
        if not text:
            return CLIResponse(
                content=result.stderr.strip() or "(no response)",
            )

        thread_id = ""
        assistant_texts: list[str] = []
        input_tokens = 0
        output_tokens = 0

        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue

            event_type = event.get("type", "")

            if event_type == "thread.started":
                thread_id = event.get("thread_id", "")

            elif event_type in ("item.completed", "item.updated"):
                item = event.get("item", {})
                if item.get("type") == "agent_message":
                    msg_text = item.get("text", "")
                    if msg_text:
                        assistant_texts.append(msg_text)

            elif event_type == "turn.completed":
                usage = event.get("usage", {})
                input_tokens = usage.get("input_tokens", 0)
                output_tokens = usage.get("output_tokens", 0)

            elif event_type == "turn.failed":
                error = event.get("error", {})
                error_msg = error.get("message", "") if isinstance(error, dict) else str(error)
                if error_msg:
                    return CLIResponse(content=f"(codex error: {error_msg})")

        content = "\n\n".join(assistant_texts) if assistant_texts else "(no response)"
        return CLIResponse(
            content=content,
            session_id=thread_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            raw_json={},
        )


# ---------------------------------------------------------------------------
# API backend (wraps LLMRouter for use in evaluate mode)
# ---------------------------------------------------------------------------

class APIBackend(ChatBackend):
    """Backend that wraps the existing LLMRouter for evaluate mode.

    This allows the API (Gemini/OpenAI SDKs) to participate as a primary
    or secondary in evaluate mode alongside CLI backends.
    """

    name = "API"

    def __init__(self, router=None, role: str = "evaluator") -> None:
        self._router = router
        self._role = role
        self._history: list[dict[str, str]] = []

    def is_available(self) -> bool:
        return self._router is not None

    def build_interactive_cmd(self, system_prompt_path, working_dir):
        raise NotImplementedError("API backend does not support interactive mode")

    def get_env(self, system_prompt_path):
        return os.environ.copy()

    def send_message(
        self,
        prompt: str,
        system_prompt_path: Path,
        working_dir: Path,
        session_id: str | None = None,
        timeout: int = 900,
    ) -> CLIResponse:
        system_text = ""
        if system_prompt_path and system_prompt_path.exists():
            system_text = system_prompt_path.read_text(encoding="utf-8")

        self._history.append({"role": "user", "content": prompt})

        response = self._router.generate_chat(
            messages=self._history,
            role=self._role,
            system_prompt=system_text,
            max_tokens=4096,
        )

        self._history.append({"role": "assistant", "content": response.content})

        return CLIResponse(
            content=response.content,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
        )


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_backend(backend_type: str, cfg=None, router=None) -> ChatBackend:
    """Create a chat backend from type string.

    Args:
        backend_type: One of "api", "gemini", "claude", "codex".
        cfg: Optional Config object for backend-specific settings.
        router: LLMRouter instance (required for "api" backend).
    """
    bt = backend_type.lower()
    if bt == "gemini":
        approval = "yolo"
        if cfg and hasattr(cfg, "chat"):
            approval = getattr(cfg.chat, "gemini_approval_mode", "yolo")
        return GeminiCLIBackend(approval_mode=approval)
    elif bt == "claude":
        tools = None
        if cfg and hasattr(cfg, "chat"):
            tools = getattr(cfg.chat, "claude_tools", None)
        return ClaudeCLIBackend(tools=tools)
    elif bt == "codex":
        approval = "full-auto"
        if cfg and hasattr(cfg, "chat"):
            approval = getattr(cfg.chat, "codex_approval_mode", "full-auto")
        return CodexCLIBackend(approval_mode=approval)
    elif bt == "api":
        if router is None:
            raise ValueError("API backend requires a router instance")
        role = "evaluator"
        return APIBackend(router=router, role=role)
    else:
        raise ValueError(f"Unknown backend type: {backend_type!r}")
