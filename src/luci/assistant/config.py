"""Settings of the LUCI assistant: models, keys and token budget.

The user picks the model in the chat (OpenAI, Claude, Gemini or Groq) and brings
their own API key. Each company's key is looked up, in this order, so a whole
group can share one:

1. its environment variable (``OPENAI_API_KEY``, ``ANTHROPIC_API_KEY``,
   ``GEMINI_API_KEY``/``GOOGLE_API_KEY``, ``GROQ_API_KEY``; also with ``LUCI_`` in front);
2. Tools > Settings (saved in the LUCI folder's settings.json);
3. a file ``openai_key.txt`` / ``anthropic_key.txt`` / ``gemini_key.txt`` /
   ``groq_key.txt`` in the LUCI installation folder (next to README.md);
4. the same file in the LUCI data folder (``luci env path``);
5. OpenAI only: the key packed into the executable when it was built
   (``packaging/build_exe.bat`` copies ``openai_key.txt`` to ``assistant/bundled_key.txt``).

A key file holds the key alone, or a line ``OPENAI_API_KEY = sk-...``. Keys are
read again before every question, so changing them needs no restart.
"""

from __future__ import annotations

import os
from pathlib import Path
import re

# --- Models ---------------------------------------------------------------
MODEL = "gpt-6-luna"                         # default chat model (see providers.py for the rest)
MODEL_TRANSCRIPTION = "gpt-transcribe"       # audio -> text (Luna does not take audio)
MODEL_TRANSCRIPTION_FALLBACK = "gpt-4o-mini-transcribe"
MODEL_TRANSCRIPTION_GROQ = "whisper-large-v3-turbo"   # dictation with only a Groq key
MODEL_EMBEDDINGS = "text-embedding-3-small"

# Web search (globe button of the chat). "low" = fewer pages read = fewer tokens.
WEB_SEARCH_TOOL = {"type": "web_search", "search_context_size": "low"}

# --- Token budget ---------------------------------------------------------
REASONING_EFFORT = "low"
MAX_OUTPUT_TOKENS = 2400
MEMORY_TURNS = 5                   # earlier question/answer pairs sent again
MAX_TURN_CHARS = 2000              # each earlier message is cut to this
MAX_TOOL_ROUNDS = 48               # chained tool calls per question (a whole chain of programs)
RAG_CHUNKS = 6                     # documentation pieces retrieved per question
RAG_BUDGET = 9000                  # characters of retrieved documentation
MAX_TOOL_CHARS = 8000              # cut of what a tool returns
# Providers with small per-minute limits (Groq's free tier) get a smaller context.
COMPACT = {"memory_turns": 2, "max_turn_chars": 800, "rag_chunks": 3, "rag_budget": 1800,
           "max_tool_chars": 3000, "program_page": 2500}

MAX_AUDIO_SECONDS = 120
KEY_FILE = "openai_key.txt"
BUNDLED_KEY_FILE = "bundled_key.txt"   # put here only while building the executable
KEY_NAME = "OPENAI_API_KEY"


def cache_dir() -> Path:
    from ..settings import luci_home
    folder = luci_home() / "assistant"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def install_dir() -> Path | None:
    """The LUCI installation folder (the one with pyproject.toml), if LUCI runs from it."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if _is_luci_folder(parent):
            return parent
    # Installed with "pip install ." (not -e): pip remembers the folder it came from.
    try:
        import json
        from importlib.metadata import distribution
        from urllib.parse import unquote, urlparse
        url = json.loads(distribution("luci").read_text("direct_url.json") or "{}").get("url", "")
        if url.startswith("file:"):
            path = unquote(urlparse(url).path)
            if len(path) > 2 and path[0] == "/" and path[2] == ":":  # /C:/Users/... on Windows
                path = path[1:]
            if _is_luci_folder(Path(path)):
                return Path(path)
    except Exception:
        pass
    # Started from the LUCI folder (or below it).
    cwd = Path.cwd()
    for parent in (cwd, *cwd.parents):
        if _is_luci_folder(parent):
            return parent
    return None


def _is_luci_folder(path: Path) -> bool:
    return (path / "pyproject.toml").is_file() and (path / "src" / "luci").is_dir()


def key_files(provider: str = "openai") -> list[Path]:
    """Files that may hold a key (every company's, or one company's)."""
    from ..settings import luci_home
    from .providers import PROVIDER_BY_KEY, PROVIDERS
    chosen = [PROVIDER_BY_KEY[provider]] if provider in PROVIDER_BY_KEY else list(PROVIDERS)
    files = []
    root = install_dir()
    for spec in chosen:
        if root is not None:
            files.append(root / spec.key_file)
        files.append(luci_home() / spec.key_file)
    if provider in ("openai", "all"):
        files.append(Path(__file__).resolve().parent / BUNDLED_KEY_FILE)
    return files


def key_file_names() -> set[str]:
    from .providers import PROVIDERS
    return {spec.key_file for spec in PROVIDERS} | {BUNDLED_KEY_FILE}


def _key_from_file(path: Path, name: str = KEY_NAME, prefix: str = "sk-") -> str:
    """The key in a text file: a 'NAME = ...' line (also 'export', ':' or lower case),
    or else a line holding only a key that starts with ``prefix``."""
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    for encoding in ("utf-16", "utf-8-sig", "latin-1") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") \
            else ("utf-8-sig", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        return ""
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    for line in lines:
        match = re.match(rf"(?:export\s+)?{name}\s*[=:]\s*(\S+)", line, re.IGNORECASE)
        if match:
            return match.group(1).strip().strip("\"'")
    for line in lines:
        value = line.strip().strip("\"'")
        if value.startswith(prefix) and " " not in value:
            return value
    return ""


def read_key(provider: str = "openai") -> tuple[str | None, str | None]:
    """(key, error) for one company. Read on every question so a new key works at once."""
    from .providers import PROVIDER_BY_KEY
    spec = PROVIDER_BY_KEY[provider]
    for name in spec.env:
        if os.environ.get(name, "").strip():
            return os.environ[name].strip(), None
    try:
        from ..settings import Settings
        saved = str(getattr(Settings.load(), spec.setting, "") or "").strip()
    except Exception:
        saved = ""
    if saved:
        return saved, None
    env_name = spec.env[-1] if provider != "gemini" else "GEMINI_API_KEY"
    for path in key_files(provider):
        key = _key_from_file(path, env_name, spec.key_prefix)
        if key:
            return key, None
    places = " or ".join(str(p) for p in key_files(provider)[:2])
    return None, (f"There is no {spec.name} API key yet. Paste yours in Tools > Settings > "
                  f"{spec.name} API key (create one at {spec.key_url}), or save it in {places}.")


def has_key(provider: str) -> bool:
    return read_key(provider)[0] is not None


def chosen_model() -> str:
    """'provider:model' the chat uses: the one picked in the chat if its company has a key,
    else the first company with a key (OpenAI's Luna first), else Luna."""
    from .providers import DEFAULT_ORDER, PROVIDER_BY_KEY, join, split
    try:
        from ..settings import Settings
        saved = Settings.load().assistant_model.strip()
    except Exception:
        saved = ""
    if saved:
        provider, model = split(saved)
        if has_key(provider.key):
            return join(provider, model)
    for key in DEFAULT_ORDER:
        if has_key(key):
            spec = PROVIDER_BY_KEY[key]
            return join(spec, spec.default)
    return saved or join(PROVIDER_BY_KEY["openai"], MODEL)


def save_model(choice: str) -> None:
    from ..settings import Settings
    settings = Settings.load()
    settings.assistant_model = choice
    settings.save()
