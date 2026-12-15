"""配置加载测试。"""
from __future__ import annotations

import os
import sys
import types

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


def test_detect_ffmpeg_location_prefers_explicit_file(monkeypatch, tmp_path):
    executable = tmp_path / "ffmpeg.exe"
    executable.write_bytes(b"")
    monkeypatch.setenv("FFMPEG_LOCATION", str(executable))

    assert config._detect_ffmpeg_location() == str(executable)


def test_detect_ffmpeg_location_resolves_directory(monkeypatch, tmp_path):
    executable = tmp_path / "ffmpeg.exe"
    executable.write_bytes(b"")
    monkeypatch.setenv("FFMPEG_LOCATION", str(tmp_path))

    assert config._detect_ffmpeg_location() == str(executable)


def test_detect_ffmpeg_location_falls_back_to_bundled(monkeypatch, tmp_path):
    bundled = tmp_path / "ffmpeg-win64-v7.0.2.exe"
    bundled.write_bytes(b"")
    fake_module = types.SimpleNamespace(get_ffmpeg_exe=lambda: str(bundled))
    monkeypatch.delenv("FFMPEG_LOCATION", raising=False)
    monkeypatch.setattr(config.shutil, "which", lambda name: None)
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", fake_module)

    assert config._detect_ffmpeg_location() == str(bundled)
