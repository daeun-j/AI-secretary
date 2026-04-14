from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"
DEFAULT_PERSONAS_DIR = PROJECT_ROOT / "config" / "personas"
DEFAULT_SECRETS_PATH = PROJECT_ROOT / ".env" / "secrets.yaml"


class RoleConfig(BaseModel):
    """Configuration for a single LLM role."""
    provider: str  # "gemini", "openai", or "ollama"
    model: str
    persona: str  # filename in personas/ dir
    temperature: float = 0.7


DEFAULT_ROLES = {
    "searcher": RoleConfig(provider="ollama", model="gemma4:26b", persona="searcher.md", temperature=0.1),
    "summarizer": RoleConfig(provider="ollama", model="gemma4:26b", persona="summarizer.md", temperature=0.3),
    "connector": RoleConfig(provider="ollama", model="gemma4:26b", persona="connector.md", temperature=0.4),
    "thinker": RoleConfig(provider="gemini", model="gemini-3.1-pro-preview", persona="thinker.md", temperature=0.5),
    "evaluator": RoleConfig(provider="gemini", model="gemini-3.1-pro-preview", persona="evaluator.md", temperature=0.3),
    "context_builder": RoleConfig(provider="ollama", model="gemma4:26b", persona="context_builder.md", temperature=0.3),
}


class ArxivConfig(BaseModel):
    default_categories: list[str] = Field(
        default_factory=lambda: ["cs.CV", "cs.AI", "cs.LG", "cs.SD", "cs.RO"]
    )
    search_window_days: int = 7
    max_results_per_project: int = 20
    relevance_threshold: int = 6
    search_sources: list[str] = Field(
        default_factory=lambda: ["arxiv", "scholar"]
    )


class ProjectConfig(BaseModel):
    main_keywords: list[str] = Field(default_factory=list)   # Core terms - each generates a query
    extra_keywords: list[str] = Field(default_factory=list)   # Broadening terms - combined with OR
    categories: list[str] | None = None
    archived: bool = False


class OutputConfig(BaseModel):
    arxiv_digest_folder: str = "ArXiv_Digest"
    analysis_folder: str = "AI_Analysis"
    context_file: str = "1. AI_Context.md"
    questions_file: str = "4. Questions.md"
    idea_potential_folder: str = "idea/potential"
    discussion_folder: str = "AI_Discussion"
    template_folder: str = "Template"
    tracker_file: str = "2. Project Tracker.md"
    idea_file: str = "0. Idea.md"
    reference_file: str = "3. Reference.md"
    todo_file: str = "5. TODO.md"
    progression_folder: str = "Progression"
    info_folder: str = "Info"


class ChatConfig(BaseModel):
    """Configuration for chat backends."""
    default_backend: str = "claude"       # "api", "gemini", "claude", "codex"
    report_backend: str = "claude"        # CLI backend for AI insights in reports
    evaluate_primary: str = "claude"      # answerer in evaluate mode
    evaluate_secondary: str = "api"       # critic in evaluate mode
    claude_tools: list[str] = Field(
        default_factory=lambda: ["WebSearch", "WebFetch", "Read", "Bash", "Glob", "Grep"]
    )
    gemini_approval_mode: str = "yolo"    # auto-approve tools in Gemini CLI
    codex_approval_mode: str = "full-auto"  # auto-approve tools in Codex CLI


class ScheduleConfig(BaseModel):
    papers_search: str | None = "monday 09:00"
    idea_analysis: str | None = None


class APIKeys(BaseModel):
    gemini: str | None = None
    openai: str | None = None


class InterestConfig(BaseModel):
    """Configuration for a personal interest / future project idea."""
    main_keywords: list[str] = Field(default_factory=list)
    extra_keywords: list[str] = Field(default_factory=list)
    categories: list[str] | None = None


class Config(BaseModel):
    vault_path: str
    vault_name: str | None = None  # obsidian-cli vault name (e.g., "Study")
    user_description: str = ""
    calendar_ids: list[str] = Field(default_factory=lambda: ["primary"])
    api_keys: APIKeys = Field(default_factory=APIKeys)
    roles: dict[str, RoleConfig] = Field(default_factory=lambda: dict(DEFAULT_ROLES))
    arxiv: ArxivConfig = Field(default_factory=ArxivConfig)
    projects: dict[str, ProjectConfig] = Field(default_factory=dict)
    interests: dict[str, InterestConfig] = Field(default_factory=dict)
    output: OutputConfig = Field(default_factory=OutputConfig)
    chat: ChatConfig = Field(default_factory=ChatConfig)
    schedule: ScheduleConfig = Field(default_factory=ScheduleConfig)

    @property
    def gemini_api_key(self) -> str | None:
        return self.api_keys.gemini or os.environ.get("GEMINI_API_KEY")

    @property
    def openai_api_key(self) -> str | None:
        return self.api_keys.openai or os.environ.get("OPENAI_API_KEY")

    @property
    def personas_dir(self) -> Path:
        return DEFAULT_PERSONAS_DIR

    @field_validator("vault_path")
    @classmethod
    def expand_vault_path(cls, v: str) -> str:
        return str(Path(v).expanduser().resolve())


def get_user_description(config: Config) -> str:
    """Return user description from config, or 'a researcher' as default."""
    return config.user_description or "a researcher"


def get_vault_agent_dir(config: Config) -> Path:
    """Return the vault's Agent/ directory (source of truth for profiles)."""
    return Path(config.vault_path) / "Agent"


def get_behavioral_profile_path(config: Config) -> Path:
    """Return the path to behavioral_profile.md in the vault."""
    return get_vault_agent_dir(config) / "behavioral_profile.md"


def get_interest_profile_path(config: Config) -> Path:
    """Return the path to interest_profile.md in the vault."""
    return get_vault_agent_dir(config) / "interest_profile.md"


def get_research_status_path(config: Config) -> Path:
    """Return the path to research_status.md in the vault."""
    return get_vault_agent_dir(config) / "research_status.md"


def get_vault_logs_dir(config: Config) -> Path:
    """Return the vault's 99. Logs/ directory."""
    return Path(config.vault_path) / "99. Logs"


def load_config(path: Path | None = None) -> Config:
    config_path = path or DEFAULT_CONFIG_PATH
    if not config_path.exists():
        raise FileNotFoundError(
            f"Config not found at {config_path}. "
            "Run 'namoo-ai init' to create one."
        )
    with open(config_path) as f:
        data = yaml.safe_load(f)

    # Merge API keys from secrets file if available
    secrets_path = DEFAULT_SECRETS_PATH
    if secrets_path.exists():
        with open(secrets_path) as f:
            secrets = yaml.safe_load(f) or {}
        if "api_keys" in secrets:
            data.setdefault("api_keys", {}).update(secrets["api_keys"])

    return Config(**data)


def save_config(config: Config, path: Path | None = None) -> Path:
    """Save config back to YAML file."""
    target = path or DEFAULT_CONFIG_PATH
    data = config.model_dump(mode="json")
    with open(target, "w") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
    return target


def init_config(vault_path: str, config_path: Path | None = None) -> Path:
    target = config_path or DEFAULT_CONFIG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    default = Config(vault_path=vault_path)
    data = default.model_dump(mode="json")
    with open(target, "w") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False)
    return target
