"""Configuration and path definitions for the GSSM Supplier Intelligence GenAI Copilot."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
KB_DIR = BASE_DIR / "knowledge_base"
SQL_DIR = BASE_DIR / "sql"
STATIC_DIR = BASE_DIR / "static"

load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class LLMConfig:
    """Runtime LLM provider settings resolved from environment variables or request overrides."""

    provider: str = os.getenv("LLM_PROVIDER", "auto").strip().lower()
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.1").strip()

    def resolve_active_provider(self) -> str:
        """Select the effective provider based on configured credentials."""
        if self.provider in {"builtin", "built-in", "offline"}:
            return "builtin"
        if self.provider == "gemini" and self.gemini_api_key:
            return "gemini"
        if self.provider == "openai" and self.openai_api_key:
            return "openai"
        if self.provider == "ollama":
            return "ollama"
        if self.provider == "auto":
            if self.gemini_api_key:
                return "gemini"
            if self.openai_api_key:
                return "openai"
            return "builtin"
        return "builtin"
