"""Tests for CLI chat backend infrastructure."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ai_secretary.chat.backend import (
    BackendType,
    CLIResponse,
    ClaudeCLIBackend,
    GeminiCLIBackend,
    create_backend,
)
from ai_secretary.chat.context import (
    prepare_context_file,
    strip_vault_access_tags,
)


# ---------------------------------------------------------------------------
# Backend availability
# ---------------------------------------------------------------------------

class TestBackendAvailability:
    def test_gemini_available(self):
        with patch("shutil.which", return_value="/usr/bin/gemini"):
            backend = GeminiCLIBackend()
            assert backend.is_available() is True

    def test_gemini_not_available(self):
        with patch("shutil.which", return_value=None):
            backend = GeminiCLIBackend()
            assert backend.is_available() is False

    def test_claude_available(self):
        with patch("shutil.which", return_value="/usr/bin/claude"):
            backend = ClaudeCLIBackend()
            assert backend.is_available() is True

    def test_claude_not_available(self):
        with patch("shutil.which", return_value=None):
            backend = ClaudeCLIBackend()
            assert backend.is_available() is False


# ---------------------------------------------------------------------------
# Backend factory
# ---------------------------------------------------------------------------

class TestCreateBackend:
    def test_create_gemini(self):
        backend = create_backend("gemini")
        assert isinstance(backend, GeminiCLIBackend)
        assert backend.name == "Gemini"

    def test_create_claude(self):
        backend = create_backend("claude")
        assert isinstance(backend, ClaudeCLIBackend)
        assert backend.name == "Claude"

    def test_create_api_raises(self):
        with pytest.raises(ValueError, match="API backend"):
            create_backend("api")

    def test_create_unknown_raises(self):
        with pytest.raises(ValueError, match="Unknown backend"):
            create_backend("openai")

    def test_create_case_insensitive(self):
        backend = create_backend("GEMINI")
        assert isinstance(backend, GeminiCLIBackend)


# ---------------------------------------------------------------------------
# Command building
# ---------------------------------------------------------------------------

class TestGeminiCommand:
    def test_interactive_cmd(self):
        backend = GeminiCLIBackend(approval_mode="yolo")
        cmd = backend.build_interactive_cmd(
            Path("/tmp/ctx.md"), Path("/vault"),
        )
        assert cmd[0] == "gemini"
        assert "--approval-mode" in cmd
        assert "yolo" in cmd

    def test_env_has_system_md(self):
        backend = GeminiCLIBackend()
        env = backend.get_env(Path("/tmp/ctx.md"))
        assert env["GEMINI_SYSTEM_MD"] == "/tmp/ctx.md"


class TestClaudeCommand:
    def test_interactive_cmd(self, tmp_path):
        ctx_file = tmp_path / "ctx.md"
        ctx_file.write_text("test context")
        backend = ClaudeCLIBackend(tools=["Read", "WebSearch"])
        cmd = backend.build_interactive_cmd(ctx_file, Path("/vault"))
        assert cmd[0].endswith("claude")
        assert "--system-prompt-file" in cmd
        assert str(ctx_file) in cmd
        assert "--allowedTools" in cmd
        assert "Read,WebSearch" in cmd

    def test_system_prompt_file(self, tmp_path):
        ctx_file = tmp_path / "ctx.md"
        ctx_file.write_text("test context")
        backend = ClaudeCLIBackend()
        cmd = backend.build_interactive_cmd(ctx_file, Path("/vault"))
        assert "--system-prompt-file" in cmd
        assert str(ctx_file) in cmd


# ---------------------------------------------------------------------------
# Response parsing
# ---------------------------------------------------------------------------

class TestGeminiResponseParsing:
    def test_parse_json_response(self):
        result = MagicMock()
        result.stdout = json.dumps({
            "response": "Hello world",
            "session": {"id": "abc123"},
        })
        result.stderr = ""
        resp = GeminiCLIBackend._parse_response(result)
        assert resp.content == "Hello world"
        assert resp.session_id == "abc123"

    def test_parse_plain_text_fallback(self):
        result = MagicMock()
        result.stdout = "Just plain text"
        result.stderr = ""
        resp = GeminiCLIBackend._parse_response(result)
        assert resp.content == "Just plain text"

    def test_parse_empty_output(self):
        result = MagicMock()
        result.stdout = ""
        result.stderr = "some error"
        resp = GeminiCLIBackend._parse_response(result)
        assert resp.content == "some error"


class TestClaudeResponseParsing:
    def test_parse_json_response(self):
        result = MagicMock()
        result.stdout = json.dumps({
            "result": "Claude says hello",
            "session_id": "sess-123",
            "cost_usd": 0.05,
            "model": "claude-sonnet-4-20250514",
        })
        result.stderr = ""
        resp = ClaudeCLIBackend._parse_response(result)
        assert resp.content == "Claude says hello"
        assert resp.session_id == "sess-123"
        assert resp.cost_usd == 0.05
        assert resp.model == "claude-sonnet-4-20250514"

    def test_parse_plain_text_fallback(self):
        result = MagicMock()
        result.stdout = "Plain response"
        result.stderr = ""
        resp = ClaudeCLIBackend._parse_response(result)
        assert resp.content == "Plain response"


# ---------------------------------------------------------------------------
# Context file generation
# ---------------------------------------------------------------------------

class TestContextFile:
    def test_prepare_context_file(self):
        path = prepare_context_file(
            system_prompt="You are a helpful assistant.\nPROJECT: Test",
            persona_text="You think deeply.",
            vault_path="/vault",
            project_name="TestProject",
            digest_folder="ArXiv_Digest",
            include_custom_commands=True,
        )
        try:
            content = path.read_text()
            assert "You are a helpful assistant" in content
            assert "You think deeply" in content
            assert "/vault" in content
            assert "TestProject" in content
            assert "/challenge" in content
            assert "/decompose" in content
        finally:
            path.unlink(missing_ok=True)

    def test_prepare_without_custom_commands(self):
        path = prepare_context_file(
            system_prompt="System prompt",
            persona_text="",
            vault_path="/v",
            project_name="P",
            include_custom_commands=False,
        )
        try:
            content = path.read_text()
            assert "/challenge" not in content
        finally:
            path.unlink(missing_ok=True)


class TestStripVaultAccessTags:
    def test_strips_vault_access_section(self):
        prompt = (
            "Some instructions.\n\n"
            "VAULT ACCESS (use sparingly — only when you genuinely need more detail):\n"
            "- <<LOOKUP: Paper Name>> — loads a specific paper from Reference/.\n"
            "- <<SEARCH: query>> — semantic search across the vault.\n"
            "- <<ARXIV: search query>> — searches ArXiv for recent papers.\n"
            "  Place these tags at the END of your response.\n"
            "- The researcher can also use /add [[Paper Name]].\n"
        )
        result = strip_vault_access_tags(prompt)
        assert "Some instructions" in result
        assert "<<LOOKUP>>" not in result

    def test_no_tags_no_change(self):
        prompt = "Just some instructions with no tags."
        result = strip_vault_access_tags(prompt)
        assert result == prompt


# ---------------------------------------------------------------------------
# CLIResponse dataclass
# ---------------------------------------------------------------------------

class TestCLIResponse:
    def test_defaults(self):
        resp = CLIResponse(content="test")
        assert resp.session_id is None
        assert resp.cost_usd is None
        assert resp.input_tokens == 0
        assert resp.raw_json == {}


# ---------------------------------------------------------------------------
# Config integration
# ---------------------------------------------------------------------------

class TestConfigIntegration:
    def test_chat_config_defaults(self):
        from ai_secretary.config import ChatConfig
        cfg = ChatConfig()
        assert cfg.default_backend == "claude"
        assert cfg.evaluate_primary == "claude"
        assert cfg.evaluate_secondary == "api"

    def test_config_has_chat(self):
        from ai_secretary.config import Config
        cfg = Config(vault_path="/tmp/vault")
        assert cfg.chat.default_backend == "claude"
