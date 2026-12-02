"""配置加载测试。"""
from __future__ import annotations

import os

from app import config


def test_load_dotenv_reads_values(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text(
        "# comment\n"
        "OPENAI_API_KEY=sk-test-123\n"
        'AI_MODEL="gpt-4o"\n'
        "AI_BASE_URL='https://example.com/v1'\n"
        "export FOO=bar\n"
        "EMPTY=\n",
        encoding="utf-8",
    )
    keys = ("OPENAI_API_KEY", "AI_MODEL", "AI_BASE_URL", "FOO", "EMPTY")
    for key in keys:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)

    config._load_dotenv()

    assert os.environ["OPENAI_API_KEY"] == "sk-test-123"
    assert os.environ["AI_MODEL"] == "gpt-4o"
    assert os.environ["AI_BASE_URL"] == "https://example.com/v1"
    assert os.environ["FOO"] == "bar"
    assert os.environ["EMPTY"] == ""


def test_load_dotenv_keeps_existing_env(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("OPENAI_API_KEY=from-file\n", encoding="utf-8")
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "from-process")

    config._load_dotenv()

    assert os.environ["OPENAI_API_KEY"] == "from-process"


def test_load_dotenv_without_file(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.delenv("DOTENV_MISSING_KEY", raising=False)

    config._load_dotenv()

    assert "DOTENV_MISSING_KEY" not in os.environ
