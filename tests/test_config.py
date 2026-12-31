import os
import pathlib
import re

import pytest

from ahsr.config import ConfigError, Settings, load_dotenv


def test_dotenv_parsing_quotes_comments_and_no_override(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text(
        "# a comment\n"
        "AHSR_T_PLAIN=value   # inline comment\n"
        "AHSR_T_QUOTED=\"keeps # hash and trailing space \"\n"
        "export AHSR_T_EXPORT='single'\n"
        "AHSR_T_EMPTY=\n"
        "AHSR_T_EXISTING=from_file\n"
        "not a valid line\n")
    monkeypatch.setenv("AHSR_T_EXISTING", "from_env")
    for k in ("AHSR_T_PLAIN", "AHSR_T_QUOTED", "AHSR_T_EXPORT", "AHSR_T_EMPTY"):
        monkeypatch.delenv(k, raising=False)
    load_dotenv(f)
    assert os.environ["AHSR_T_PLAIN"] == "value"
    assert os.environ["AHSR_T_QUOTED"] == "keeps # hash and trailing space "
    assert os.environ["AHSR_T_EXPORT"] == "single" and os.environ["AHSR_T_EMPTY"] == ""
    assert os.environ["AHSR_T_EXISTING"] == "from_env"          # real environment always wins
    for k in ("AHSR_T_PLAIN", "AHSR_T_QUOTED", "AHSR_T_EXPORT", "AHSR_T_EMPTY"):
        os.environ.pop(k, None)


def test_blank_value_with_a_comment_stays_blank(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("AHSR_T_KEY=      # paste your key here\n")
    monkeypatch.delenv("AHSR_T_KEY", raising=False)
    load_dotenv(f)
    assert os.environ.pop("AHSR_T_KEY") == ""


def test_example_env_file_is_a_working_configuration(monkeypatch):
    root = pathlib.Path(__file__).resolve().parents[1]
    names = re.findall(r"^([A-Z_]+)=", (root / ".env.example").read_text(encoding="utf-8"), re.M)
    for n in names:
        monkeypatch.delenv(n, raising=False)
    load_dotenv(root / ".env.example")
    s = Settings()
    try:
        assert [s.api_key, s.groq_api_key, s.gemini_api_key, s.github_repo, s.code_root, s.router_model] == [""] * 6
        fresh = {n: os.environ.pop(n) for n in names}
        assert fresh["ENCODER_BACKEND"] == "hf"
        d = Settings()                                          # the file documents the real defaults
        for field in ("dense_model", "sparse_model", "groq_models", "gemini_models", "llm_providers", "llm_timeout_s",
                      "encode_batch_size", "max_upload_bytes", "app_name", "dense_query_prefix", "model_cache_dir"):
            assert getattr(s, field) == getattr(d, field), field
    finally:
        for n in names:
            os.environ.pop(n, None)


def test_invalid_numbers_name_the_variable(monkeypatch):
    monkeypatch.setenv("TOP_K", "lots")
    with pytest.raises(ConfigError, match="TOP_K"):
        Settings()
    monkeypatch.setenv("TOP_K", "0")
    with pytest.raises(ConfigError, match="between"):
        Settings()
    monkeypatch.setenv("TOP_K", "5")


def test_lists_and_bools(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example, https://b.example ,")
    monkeypatch.setenv("READ_ONLY", "yes")
    s = Settings()
    assert s.cors_origins == ["https://a.example", "https://b.example"] and s.read_only is True
    monkeypatch.setenv("READ_ONLY", "0")
