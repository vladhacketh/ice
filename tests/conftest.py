"""Keep pytest runs from sharing the live bot log or posting webhooks."""

import pytest


def pytest_collection_modifyitems(config, items):
    """test_bot.py shares one log and runs from main(). Collect that suite once."""
    kept = [item for item in items if item.path.name != "test_bot.py"]
    items[:] = kept


@pytest.fixture(autouse=True)
def _isolate_bot_log(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_LOG", str(tmp_path / "bot-log.json"))
    monkeypatch.delenv("BOT_ENABLED", raising=False)
    monkeypatch.delenv("ESPN_RELAY_URL", raising=False)
    monkeypatch.delenv("POLYMARKET_RELAY_URL", raising=False)
    monkeypatch.delenv("POLYMARKET_RELAY_TOKEN", raising=False)
    try:
        import bot.shadow as shadow
        previous = shadow.quote
    except Exception:
        shadow = None
        previous = None
    yield
    if shadow is not None:
        shadow.quote = previous


@pytest.fixture
def monkey_urlopen(monkeypatch):
    calls = []

    def capture(request, timeout):
        calls.append((request, timeout))
        raise AssertionError("posted without a secret")

    import webhook

    monkeypatch.setattr(webhook, "urlopen", capture)
    return calls
