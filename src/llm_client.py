"""Unified multi-provider LLM client (Gemini, OpenAI-compatible, Ollama) with safe fallback."""

from __future__ import annotations

from dataclasses import dataclass
import requests

from src.config import LLMConfig


@dataclass
class LLMResponse:
    """Normalized completion payload from any configured LLM backend."""

    text: str
    provider: str
    model: str
    error: str | None = None


class LLMClient:
    """Dispatches chat completions across Gemini, OpenAI-compatible APIs, or local Ollama."""

    def __init__(self, config: LLMConfig | None = None) -> None:
        self.config = config or LLMConfig()

    def active_provider(self) -> str:
        return self.config.resolve_active_provider()

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        max_tokens: int = 1000,
    ) -> LLMResponse:
        provider = self.active_provider()
        if provider == "builtin":
            return LLMResponse(
                text="",
                provider="builtin",
                model="deterministic-copilot",
                error=None,
            )

        if provider == "gemini":
            return self._call_gemini(system_prompt, user_prompt, temperature, max_tokens)
        if provider == "openai":
            return self._call_openai(system_prompt, user_prompt, temperature, max_tokens)
        if provider == "ollama":
            return self._call_ollama(system_prompt, user_prompt, temperature)

        return LLMResponse(text="", provider="builtin", model="deterministic-copilot")

    def _call_gemini(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        try:
            import google.generativeai as genai

            genai.configure(api_key=self.config.gemini_api_key)
            model = genai.GenerativeModel(
                model_name=self.config.gemini_model,
                system_instruction=system_prompt,
            )
            resp = model.generate_content(
                user_prompt,
                generation_config=genai.types.GenerationConfig(
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                ),
            )
            return LLMResponse(
                text=(resp.text or "").strip(),
                provider="gemini",
                model=self.config.gemini_model,
            )
        except Exception as exc:
            return LLMResponse(
                text="",
                provider="gemini",
                model=self.config.gemini_model,
                error=f"Gemini error: {exc}",
            )

    def _call_openai(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse:
        url = f"{self.config.openai_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.openai_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.config.openai_model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"].strip()
            return LLMResponse(text=text, provider="openai", model=self.config.openai_model)
        except Exception as exc:
            return LLMResponse(
                text="",
                provider="openai",
                model=self.config.openai_model,
                error=f"OpenAI-compatible error: {exc}",
            )

    def _call_ollama(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> LLMResponse:
        url = f"{self.config.ollama_base_url.rstrip('/')}/api/chat"
        payload = {
            "model": self.config.ollama_model,
            "stream": False,
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            resp = requests.post(url, json=payload, timeout=45)
            resp.raise_for_status()
            data = resp.json()
            text = data.get("message", {}).get("content", "").strip()
            return LLMResponse(text=text, provider="ollama", model=self.config.ollama_model)
        except Exception as exc:
            return LLMResponse(
                text="",
                provider="ollama",
                model=self.config.ollama_model,
                error=f"Ollama error: {exc}",
            )
