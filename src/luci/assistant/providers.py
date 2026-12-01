"""The companies whose models the assistant can talk to, and their models.

Every user brings their own API key (Tools > Settings). OpenAI models use the
Responses API (with web search); Claude, Gemini and Groq are reached through
their OpenAI-compatible Chat Completions endpoints, so the ``openai`` package is
the only library needed.

To change the models offered, edit ``models`` below; any other model ID can
also be typed in the chat ("Other model...").
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Model:
    id: str
    label: str
    note: str = ""


@dataclass(frozen=True)
class Provider:
    key: str                      # "openai", "anthropic", "gemini", "groq"
    name: str                     # shown to the user
    setting: str                  # field of luci.settings.Settings holding the key
    env: tuple[str, ...]          # environment variables read for the key
    key_file: str                 # <key_file> in the LUCI folder or the LUCI data folder
    key_prefix: str               # what keys usually start with (placeholder, file sniffing)
    key_url: str                  # where to create a key
    models: tuple[Model, ...]
    default: str
    base_url: str = ""            # "" = OpenAI itself (Responses API)
    web_search: bool = False      # the globe button works with this provider
    # Small context for small per-minute limits (Groq's free tier: 8,000 tokens a minute).
    compact: bool = False
    # Models that accept reasoning_effort on the Chat Completions endpoint.
    reasoning: tuple[str, ...] = ()
    max_tokens: int = 6000

    def model(self, model_id: str) -> Model:
        return next((m for m in self.models if m.id == model_id), Model(model_id, model_id))


PROVIDERS: tuple[Provider, ...] = (
    Provider(
        key="openai", name="OpenAI", setting="openai_api_key",
        env=("LUCI_OPENAI_API_KEY", "OPENAI_API_KEY"), key_file="openai_key.txt", key_prefix="sk-",
        key_url="https://platform.openai.com/api-keys",
        models=(Model("gpt-6-luna", "GPT-6 Luna", "fast and cheap (LUCI's default)"),
                Model("gpt-6.2-sol", "GPT-6.2 Sol", "everyday work and agents"),
                Model("gpt-6.2-astra", "GPT-6.2 Astra", "most capable, slower")),
        default="gpt-6-luna", web_search=True),
    Provider(
        key="anthropic", name="Claude", setting="anthropic_api_key",
        env=("LUCI_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"), key_file="anthropic_key.txt",
        key_prefix="sk-ant-", key_url="https://platform.claude.com/settings/keys",
        models=(Model("claude-haiku-5-5", "Claude Haiku 5.5", "fastest"),
                Model("claude-sonnet-5-5", "Claude Sonnet 5.5", "speed and intelligence"),
                Model("claude-opus-5-5", "Claude Opus 5.5", "recommended"),
                Model("claude-fable-5-2", "Claude Fable 5.2", "most capable, slower")),
        default="claude-opus-5-5", base_url="https://api.anthropic.com/v1/", max_tokens=8000),
    Provider(
        key="gemini", name="Gemini", setting="gemini_api_key",
        env=("LUCI_GEMINI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"), key_file="gemini_key.txt",
        key_prefix="AIza", key_url="https://aistudio.google.com/apikey",
        models=(Model("gemini-4-hydrogen", "Gemini 4 Hydrogen", "fast (like Luna)"),
                Model("gemini-4-argon", "Gemini 4 Argon", "efficient reasoning"),
                Model("gemini-4-neon", "Gemini 4 Neon", "frontier, fast"),
                Model("gemini-4-carbon", "Gemini 4 Carbon", "strongest, slower")),
        default="gemini-4-hydrogen", base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        reasoning=("gemini-4-hydrogen", "gemini-4-argon", "gemini-4-neon", "gemini-4-carbon"),
        max_tokens=8000),
    Provider(
        key="groq", name="Groq (free)", setting="groq_api_key",
        env=("LUCI_GROQ_API_KEY", "GROQ_API_KEY"), key_file="groq_key.txt", key_prefix="gsk_",
        key_url="https://console.groq.com/keys",
        models=(Model("openai/gpt-oss-120b", "GPT-OSS 120B", "free tier"),
                Model("openai/gpt-oss-20b", "GPT-OSS 20B", "free tier, faster"),
                Model("qwen/qwen3.8-27b", "Qwen 3.8 27B", "free tier, preview")),
        default="openai/gpt-oss-120b", base_url="https://api.groq.com/openai/v1",
        compact=True, reasoning=("openai/gpt-oss-120b", "openai/gpt-oss-20b"), max_tokens=3000),
)

PROVIDER_BY_KEY = {p.key: p for p in PROVIDERS}
# With no choice saved, the first provider with a key, in this order.
DEFAULT_ORDER = ("openai", "gemini", "anthropic", "groq")


def split(choice: str) -> tuple[Provider, str]:
    """'gemini:gemini-4-neon' -> (Gemini, 'gemini-4-neon'). Unknown providers fall back to OpenAI."""
    key, _, model = (choice or "").partition(":")
    provider = PROVIDER_BY_KEY.get(key.strip().lower())
    if provider is None:
        provider = PROVIDER_BY_KEY["openai"]
        model = ""
    return provider, (model.strip() or provider.default)


def join(provider: Provider, model_id: str) -> str:
    return f"{provider.key}:{model_id}"


def label(choice: str) -> str:
    provider, model_id = split(choice)
    return f"{provider.model(model_id).label} ({provider.name})"


__all__ = ["DEFAULT_ORDER", "Model", "PROVIDERS", "PROVIDER_BY_KEY", "Provider", "join", "label", "split"]
