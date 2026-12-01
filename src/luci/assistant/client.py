"""Calls to the model the user picked: chat (with tools), transcription and embeddings.

* OpenAI models: the Responses API (tools, web search, previous_response_id).
* Claude, Gemini and Groq: their OpenAI-compatible Chat Completions endpoints,
  wrapped so the session sees the same kind of answer (``output`` with
  ``function_call`` items, ``output_text``, ``id``, ``status``).

Everything here runs outside the GUI thread (see session.py); there is no Qt here.
"""

from __future__ import annotations

import threading
import types
import uuid

from . import config as cfg
from .providers import PROVIDER_BY_KEY, Provider, split

try:
    from openai import APIConnectionError, APIStatusError, AuthenticationError, OpenAI, RateLimitError
except Exception:  # without the library the assistant explains instead of breaking LUCI
    OpenAI = None
    AuthenticationError = RateLimitError = APIConnectionError = APIStatusError = Exception


class AssistantError(Exception):
    """An error already worded for the user."""


_clients: dict = {}
_lock = threading.Lock()
# Chat Completions conversations of the current question: fake response id -> messages.
_threads: dict[str, list] = {}
MAX_THREADS = 50


def client(provider: str = "openai"):
    if OpenAI is None:
        raise AssistantError("The 'openai' Python package is missing. Install it with: "
                             "python -m pip install openai")
    spec = PROVIDER_BY_KEY[provider]
    key, error = cfg.read_key(provider)
    if error:
        raise AssistantError(error)
    with _lock:
        cache = (provider, key)
        if cache not in _clients:
            for old in [k for k in _clients if k[0] == provider]:
                del _clients[old]
            options = dict(api_key=key, timeout=120, max_retries=2)
            if spec.base_url:
                options["base_url"] = spec.base_url
            _clients[cache] = OpenAI(**options)
        return _clients[cache]


def current() -> tuple[Provider, str]:
    """(provider, model id) the chat uses now."""
    return split(cfg.chosen_model())


def explain_error(error: Exception, provider: Provider | None = None) -> str:
    if isinstance(error, AssistantError):
        return str(error)
    provider = provider or current()[0]
    name = provider.name
    if isinstance(error, AuthenticationError):
        return (f"{name} rejected the key. Check it in Tools > Settings > {name} API key "
                f"(create one at {provider.key_url}).")
    if isinstance(error, RateLimitError):
        text = str(error).lower()
        if "quota" in text or "billing" in text or "insufficient" in text or "credit" in text:
            return f"The {name} account has no credit left (or no quota for this model). Check its billing page."
        if provider.compact:
            return (f"{name}'s free tier allows only a few thousand tokens a minute, and LUCI's questions "
                    "are big (screen, documentation, tools). Wait a minute and ask again, turn Control "
                    "off (fewer tools), or pick another model.")
        return f"{name}'s per-minute limit was reached. Wait a few seconds and ask again."
    if isinstance(error, APIConnectionError):
        return f"No connection to {name}. Check the internet connection (or the proxy/firewall)."
    if isinstance(error, APIStatusError):
        status = getattr(error, "status_code", "?")
        message = getattr(error, "message", error)
        if status == 404:
            return (f"{name} does not offer the model chosen in the chat to this key ({message}). "
                    "Pick another model in the chat.")
        if status == 413 and provider.compact:
            return (f"The question is too big for {name}'s free tier. Turn Control off, start a new "
                    "conversation, or pick another model.")
        return f"{name} returned an error ({status}): {message}"
    return f"Unexpected assistant error: {error}"


def respond(instructions: str, items: list, tools: list, previous_id: str | None = None,
            choice: str | None = None):
    """One call to the model. ``items`` are messages, or the outputs of tool calls."""
    provider, model = split(choice) if choice else current()
    if provider.key != "openai":
        return _chat_completions(provider, model, instructions, items, tools, previous_id)
    params = dict(model=model, instructions=instructions, input=items,
                  reasoning={"effort": cfg.REASONING_EFFORT}, max_output_tokens=cfg.MAX_OUTPUT_TOKENS,
                  text={"verbosity": "low"})
    if tools:
        params["tools"] = tools
        params["parallel_tool_calls"] = True
    if previous_id:
        params["previous_response_id"] = previous_id
    return client("openai").responses.create(**params)


# ---- Chat Completions (Claude, Gemini, Groq) ----------------------------------------
def _messages(items: list) -> list:
    """Responses-style items -> Chat Completions messages."""
    out = []
    for item in items:
        if item.get("type") == "function_call_output":
            out.append({"role": "tool", "tool_call_id": item["call_id"], "content": item["output"]})
            continue
        role = item.get("role", "user")
        out.append({"role": "system" if role == "developer" else role, "content": item.get("content", "")})
    return out


def _tools(tools: list) -> list:
    """Responses-style function schemas -> Chat Completions tools (web search is OpenAI's only)."""
    return [{"type": "function", "function": {
                "name": tool["name"], "description": tool.get("description", ""),
                "parameters": tool.get("parameters", {"type": "object", "properties": {}})}}
            for tool in tools or [] if tool.get("type") == "function"]


def _chat_completions(provider: Provider, model: str, instructions: str, items: list, tools: list,
                      previous_id: str | None):
    with _lock:
        earlier = list(_threads.get(previous_id, [])) if previous_id else []
    if earlier:
        messages = earlier + _messages(items)
    else:
        messages = [{"role": "system", "content": instructions}] + _messages(items)
    params = dict(model=model, messages=messages, max_tokens=provider.max_tokens)
    converted = _tools(tools)
    if converted:
        params["tools"] = converted
        params["tool_choice"] = "auto"
    if model in provider.reasoning:
        params["reasoning_effort"] = cfg.REASONING_EFFORT
    result = client(provider.key).chat.completions.create(**params)
    choice = result.choices[0]
    message = choice.message
    # The assistant message goes back as it came (Gemini needs its thought signatures).
    if hasattr(message, "model_dump"):
        returned = message.model_dump(exclude_none=True)
    else:
        returned = {"content": message.content, "tool_calls": message.tool_calls}
    returned["role"] = "assistant"
    for key in ("refusal", "audio", "annotations", "reasoning", "function_call"):
        returned.pop(key, None)
    if not returned.get("tool_calls"):
        returned.pop("tool_calls", None)
    if returned.get("content") is None:
        returned["content"] = ""
    response_id = "chat-" + uuid.uuid4().hex
    with _lock:
        _threads[response_id] = messages + [returned]
        while len(_threads) > MAX_THREADS:
            _threads.pop(next(iter(_threads)))
    calls = [types.SimpleNamespace(type="function_call", name=call.function.name,
                                   arguments=call.function.arguments or "{}", call_id=call.id)
             for call in (message.tool_calls or [])]
    return types.SimpleNamespace(
        id=response_id, output=calls, output_text=message.content or "",
        status="incomplete" if choice.finish_reason == "length" else "completed")


# ---- audio and embeddings (OpenAI; dictation also with Groq's Whisper) ----------------
def transcribe(audio_path: str, hint: str = "") -> str:
    """Audio (wav) -> text. ``hint`` helps with program names and jargon."""
    if cfg.has_key("openai"):
        api, models = client("openai"), (cfg.MODEL_TRANSCRIPTION, cfg.MODEL_TRANSCRIPTION_FALLBACK)
    elif cfg.has_key("groq"):
        api, models = client("groq"), (cfg.MODEL_TRANSCRIPTION_GROQ,)
    else:
        raise AssistantError("Dictation needs an OpenAI or a Groq API key (Tools > Settings); you can "
                             "still type your question.")
    last = None
    for model in models:
        try:
            with open(audio_path, "rb") as handle:
                result = api.audio.transcriptions.create(model=model, file=handle, prompt=hint[:600])
            text = (result.text or "").strip()
            return "" if _echo(text, hint) else text
        except (AuthenticationError, APIConnectionError, RateLimitError):
            raise
        except Exception as exc:
            last = exc
    raise last


def _echo(text: str, hint: str) -> bool:
    """With near-empty audio some models return the hint itself: that is not what was said."""
    words = [w for w in text.lower().replace(",", " ").split() if len(w) > 2]
    if len(words) < 6:
        return False
    vocabulary = set(hint.lower().replace(",", " ").split())
    return sum(w in vocabulary for w in words) / len(words) > 0.7


def embeddings(texts: list[str]) -> list[list[float]]:
    """OpenAI embeddings for the documentation search (without an OpenAI key: keywords only)."""
    result = client("openai").embeddings.create(model=cfg.MODEL_EMBEDDINGS, input=texts)
    return [item.embedding for item in result.data]
