"""Configuration for LLM API keys, model settings, and paths."""

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv():
    """Load .env file from project root (if exists)."""
    env_file = PROJECT_ROOT / ".env"
    if not env_file.exists():
        return
    with open(env_file, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key not in os.environ:
                os.environ[key] = val


@dataclass
class Config:
    # LLM settings
    llm_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    llm_base_url: str = field(default_factory=lambda: os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "gpt-4o"))
    llm_max_tokens: int = 8192
    llm_timeout: int = 120

    # Embedding settings (reserved for future use)
    embedding_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    embedding_base_url: str = field(default_factory=lambda: os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    embedding_model: str = field(default_factory=lambda: os.getenv("EMBEDDING_MODEL", "text-embedding-3-small"))

    # Paths
    raw_dir: Path = PROJECT_ROOT / "raw"
    wiki_dir: Path = PROJECT_ROOT / "wiki"
    concepts_dir: Path = PROJECT_ROOT / "wiki" / "concepts"
    people_dir: Path = PROJECT_ROOT / "wiki" / "people"
    index_dir: Path = PROJECT_ROOT / "wiki" / "index"
    outputs_dir: Path = PROJECT_ROOT / "outputs"
    sessions_dir: Path = PROJECT_ROOT / "outputs" / "sessions"
    export_dir: Path = PROJECT_ROOT / "outputs" / "export"
    graph_dir: Path = PROJECT_ROOT / "outputs" / "graph"

    # Compiler settings
    chunk_size: int = 2000
    chunk_overlap: int = 200

    @classmethod
    def from_env(cls) -> "Config":
        _load_dotenv()
        return cls()
