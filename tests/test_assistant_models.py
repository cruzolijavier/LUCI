"""The assistant's model choice: keys of several companies, the default model, the
Chat Completions bridge (Claude, Gemini, Groq) and the model dropdown."""

import json
import os
import time
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from luci.assistant import client, config  # noqa: E402
from luci.assistant.providers import PROVIDER_BY_KEY, PROVIDERS, label, split  # noqa: E402


@pytest.fixture
def no_keys(luci_home, monkeypatch, tmp_path):
    for provider in PROVIDERS:
        for name in provider.env:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(config, "install_dir", lambda: tmp_path / "install")
    return tmp_path


def _save(**values):
    from luci.settings import Settings
    settings = Settings.load()
    for name, value in values.items():
        setattr(settings, name, value)
    settings.save()


def test_every_company_has_its_own_key(no_keys, monkeypatch):
    for provider in PROVIDERS:
        key, error = config.read_key(provider.key)
        assert key is None and f"{provider.name} API key" in error and provider.key_url in error
    _save(gemini_api_key="AIza-settings")
    assert config.read_key("gemini") == ("AIza-settings", None)
    assert config.read_key("openai")[0] is None
    install = no_keys / "install"
    install.mkdir()
    (install / "groq_key.txt").write_text("GROQ_API_KEY = gsk_file\n")
    assert config.read_key("groq") == ("gsk_file", None)
    (install / "anthropic_key.txt").write_text("sk-ant-bare\n")
    assert config.read_key("anthropic") == ("sk-ant-bare", None)
    monkeypatch.setenv("GOOGLE_API_KEY", "AIza-env")
    assert config.read_key("gemini") == ("AIza-env", None)
    # Every key file is private: the assistant never reads it for the model.
    from luci.assistant.data_tools import read_file
    assert "error" in read_file(str(install / "groq_key.txt"))


def test_default_model_is_luna_then_the_first_company_with_a_key(no_keys):
    assert config.chosen_model() == "openai:gpt-6-luna"
    _save(gemini_api_key="AIza-x")
    assert config.chosen_model() == "gemini:gemini-4-hydrogen"
    _save(openai_api_key="sk-x")
    assert config.chosen_model() == "openai:gpt-6-luna"
    _save(assistant_model="gemini:gemini-4-carbon")
    assert config.chosen_model() == "gemini:gemini-4-carbon"
    # A saved choice whose key was removed falls back to a company with a key.
    _save(assistant_model="anthropic:claude-opus-5-5")
    assert config.chosen_model() == "openai:gpt-6-luna"
    assert label("anthropic:claude-opus-5-5") == "Claude Opus 5.5 (Claude)"
    assert split("nonsense") == (PROVIDER_BY_KEY["openai"], "gpt-6-luna")


class FakeCompletions:
    """chat.completions.create of an OpenAI-compatible endpoint: a tool call, then text."""

    def __init__(self):
        self.calls = []

    def create(self, **params):
        self.calls.append(json.loads(json.dumps(params)))
        from openai.types.chat import ChatCompletion
        if len(self.calls) == 1:
            message = {"role": "assistant", "content": None, "tool_calls": [
                {"id": "call_1", "type": "function",
                 "function": {"name": "list_folder", "arguments": "{\"folder\": \"/tmp\"}"},
                 "extra_content": {"google": {"thought_signature": "sig=="}}}]}
            finish = "tool_calls"
        else:
            message = {"role": "assistant", "content": "Done."}
            finish = "stop"
        return ChatCompletion.model_validate({
            "id": "x", "object": "chat.completion", "created": 0, "model": params["model"],
            "choices": [{"index": 0, "finish_reason": finish, "message": message}]})


def test_chat_completions_bridge(no_keys, monkeypatch):
    pytest.importorskip("openai")
    fake = FakeCompletions()
    monkeypatch.setattr(client, "client", lambda provider="openai": types.SimpleNamespace(
        chat=types.SimpleNamespace(completions=fake)))
    tools = [{"type": "function", "name": "list_folder", "description": "List.",
              "parameters": {"type": "object", "properties": {"folder": {"type": "string"}}}},
             {"type": "web_search", "search_context_size": "low"}]
    items = [{"role": "user", "content": "before"}, {"role": "assistant", "content": "earlier answer"},
             {"role": "developer", "content": "CONTEXT"}, {"role": "user", "content": "list /tmp"}]
    first = client.respond("RULES", items, tools, choice="gemini:gemini-4-neon")
    sent = fake.calls[0]
    assert sent["model"] == "gemini-4-neon" and sent["reasoning_effort"] == "low"
    assert [m["role"] for m in sent["messages"]] == ["system", "user", "assistant", "system", "user"]
    assert sent["messages"][0]["content"] == "RULES"
    assert [t["function"]["name"] for t in sent["tools"]] == ["list_folder"]  # no web search here
    call = first.output[0]
    assert (call.type, call.name, call.call_id) == ("function_call", "list_folder", "call_1")
    second = client.respond("RULES", [{"type": "function_call_output", "call_id": "call_1", "output": "[]"}],
                            tools, previous_id=first.id, choice="gemini:gemini-4-neon")
    messages = fake.calls[1]["messages"]
    assert messages[:5] == sent["messages"]
    # The model's own message goes back unchanged (Gemini's thought signature included).
    assert messages[5]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "sig=="
    assert messages[6] == {"role": "tool", "tool_call_id": "call_1", "content": "[]"}
    assert second.output == [] and second.output_text == "Done." and second.status == "completed"
    # Claude: no reasoning_effort (thinking is the model's own).
    fake.calls.clear()
    client.respond("RULES", [{"role": "user", "content": "hi"}], [], choice="anthropic:claude-opus-5-5")
    assert "reasoning_effort" not in fake.calls[0] and fake.calls[0]["max_tokens"] == 8000


def test_errors_name_the_company(no_keys):
    groq = PROVIDER_BY_KEY["groq"]
    text = client.explain_error(client.AssistantError("x"), groq)
    assert text == "x"

    class Limit(client.RateLimitError if client.RateLimitError is not Exception else Exception):
        def __init__(self):
            Exception.__init__(self, "rate limit")
    if client.RateLimitError is not Exception:
        assert "free tier" in client.explain_error(Limit(), groq)


def test_compact_context_for_small_limits():
    from luci.assistant import knowledge
    full = knowledge.static_context("famex_ts", "react")
    small = knowledge.static_context("famex_ts", "react", compact=2500)
    assert len(small) < len(full) / 3 and "THE PROGRAM ON SCREEN" in small


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_model_dropdown_and_question(app, no_keys, monkeypatch):
    _save(gemini_api_key="AIza-x")
    from luci.gui.app import MainWindow
    window = MainWindow()
    window.show()
    app.processEvents()
    panel = window._assistant.panel
    box = panel.model_box
    box.rebuild()
    assert "Gemini 4 Hydrogen" in box.currentText()
    rows = [box.model().item(i) for i in range(box.count())]
    # No OpenAI key: no OpenAI models, only a line saying where the key goes.
    assert not any(r.data(0x0100) and r.data(0x0100).startswith("openai:") for r in rows)
    assert any(r.text() == "OpenAI: add your API key in Tools > Settings" for r in rows)
    carbon = next(i for i, r in enumerate(rows) if r.data(0x0100) == "gemini:gemini-4-carbon")
    box.activated.emit(carbon)
    assert config.chosen_model() == "gemini:gemini-4-carbon"
    assert "Carbon" in box.currentText()
    # A question goes to the chosen model; web search is OpenAI's only, and the model is told.
    seen = []

    def respond(instructions, items, tools, previous_id=None, choice=None):
        seen.append((choice, [t.get("type") for t in tools], items[-2]["content"]))
        return types.SimpleNamespace(output=[], output_text="ok", id="r", status="completed")
    monkeypatch.setattr(client, "respond", respond)
    session = panel.session
    session.knowledge._embeddings_ok = False
    session.set_web(True)
    assert session.send("hello")
    limit = time.time() + 20
    while session.busy and time.time() < limit:
        app.processEvents()
        time.sleep(0.01)
    choice, tool_types, context = seen[0]
    assert choice == "gemini:gemini-4-carbon" and "web_search" not in tool_types
    assert "only works with OpenAI models" in context
    window.close()
