from agent import cli


def test_no_credentials_detected(monkeypatch, tmp_path):
    for v in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "  ")  # ცარიელი ველი .env-დან
    monkeypatch.setattr(cli.Path, "home", lambda: tmp_path)
    monkeypatch.delenv("APPDATA", raising=False)
    assert cli.has_credentials() is False


def test_key_detected(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert cli.has_credentials() is True


def test_main_prints_georgian_hint(monkeypatch, tmp_path, capsys):
    import asyncio
    import pytest
    monkeypatch.setattr(cli, "has_credentials", lambda: False)
    with pytest.raises(SystemExit):
        asyncio.run(cli.main())
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().out
