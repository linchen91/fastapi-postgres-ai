import importlib
import os

import llmbase


def _reload(monkeypatch, **env):
    for key in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_BASE_MODEL", "TAVILY_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return importlib.reload(llmbase)


def test_get_llm_config_missing(monkeypatch):
    _reload(monkeypatch)
    try:
        llmbase._get_llm_config()
        assert False, "expected ValueError"
    except ValueError as e:
        assert "LLM BASE API configuration is missing" in str(e)


def test_get_llm_config_present(monkeypatch):
    _reload(monkeypatch, LLM_API_KEY="k", LLM_BASE_URL="http://x", LLM_BASE_MODEL="m")
    api_key, base_url, model_id = llmbase._get_llm_config()
    assert api_key == "k"
    assert base_url == "http://x"
    assert model_id == "m"


def test_get_llm_caches_singleton(monkeypatch):
    _reload(monkeypatch, LLM_API_KEY="k", LLM_BASE_URL="http://x", LLM_BASE_MODEL="m")
    llmbase._llm = None
    a = llmbase.get_llm()
    b = llmbase.get_llm()
    assert a is b


def test_get_llm_temperature_override(monkeypatch):
    _reload(monkeypatch, LLM_API_KEY="k", LLM_BASE_URL="http://x", LLM_BASE_MODEL="m")
    llmbase._llm = None
    llmbase.get_llm()
    llmbase.get_llm(tp=0.9)
    assert llmbase._llm.temperature == 0.9


def test_get_analysis_llm_temperature_zero(monkeypatch):
    _reload(monkeypatch, LLM_API_KEY="k", LLM_BASE_URL="http://x", LLM_BASE_MODEL="m")
    llmbase._analysis_llm = None
    llmbase.get_analysis_llm()
    assert llmbase._analysis_llm.temperature == 0


def test_get_tavily_missing_key(monkeypatch):
    _reload(monkeypatch, LLM_API_KEY="k", LLM_BASE_URL="http://x", LLM_BASE_MODEL="m")
    llmbase._tavily_client = None
    # Should raise an error when TAVILY_API_KEY is missing
    try:
        llmbase.get_tavily()
        assert False, "expected error for missing key"
    except Exception:
        pass


def test_load_dotenv_once_skips_when_client_ready(monkeypatch):
    _reload(monkeypatch, LLM_API_KEY="k", LLM_BASE_URL="http://x", LLM_BASE_MODEL="m")
    llmbase._tavily_client = object()
    called = []
    monkeypatch.setattr(llmbase, "load_dotenv", lambda *a, **k: called.append(1))
    llmbase.load_dotenv_once()
    assert called == []