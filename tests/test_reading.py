"""How BillClerk picks a model to read a bill: a busy model is skipped at once, a slow one gets a
backup running alongside, and a bad key stops everything. Uses a fake Gemini, so it's offline."""
import time
from types import SimpleNamespace

import pytest

from app import read_invoice
from app.read_invoice import DateReading, _ask, model_order

ANSWER = DateReading(date_as_written="01/11/26", year_is_clear=True)


@pytest.fixture
def gemini(monkeypatch):
    """Tell each fake model how to behave: 'ok', 'busy', 'busy once', 'slow', 'gone' or 'bad key'."""
    behaviour, asked = {}, []

    def generate_content(model, contents, config):
        asked.append(model)
        how = behaviour.get(model, "ok")
        if how == "busy once":       # a per-minute limit: Google says when to come back
            behaviour[model] = "ok"
            raise RuntimeError("429 RESOURCE_EXHAUSTED. You exceeded your current quota. Please retry in 0.3s.")
        if how == "busy":
            raise RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand.")
        if how == "gone":
            raise RuntimeError("404 NOT_FOUND. This model is no longer available.")
        if how == "bad key":
            raise RuntimeError("400 INVALID_ARGUMENT. API key not valid. API_KEY_INVALID")
        if how == "slow":
            time.sleep(3)
        return SimpleNamespace(parsed=ANSWER)

    class Client:
        def __init__(self, **kwargs):
            self.models = SimpleNamespace(generate_content=generate_content)

    from google import genai
    monkeypatch.setattr(genai, "Client", Client)
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("GEMINI_MODELS", "first,second,third")
    monkeypatch.setattr(read_invoice, "BACKUP_AFTER_S", 0.3)
    monkeypatch.setattr(read_invoice, "_resting", {})
    return SimpleNamespace(behaviour=behaviour, asked=asked)


def ask():
    t0 = time.monotonic()
    answer, model = _ask(["read the date"], DateReading, progress=lambda m: None)
    return answer, model, time.monotonic() - t0


def test_a_busy_model_is_skipped_at_once_and_rested(gemini):
    gemini.behaviour["first"] = "busy"
    answer, model, took = ask()
    assert (answer, model) == (ANSWER.model_dump(), "second")
    assert took < 0.5                                    # no waiting and retrying the busy one
    assert model_order() == ["second", "third", "first"]  # the next bill starts with a model that's free
    gemini.asked.clear()
    assert ask()[1] == "second" and gemini.asked == ["second"]


def test_a_slow_model_gets_a_backup_and_the_first_answer_wins(gemini):
    gemini.behaviour["first"] = "slow"
    answer, model, took = ask()
    assert model == "second"
    assert took < 1.5                                    # didn't sit out the slow one's 3 s


def test_a_retired_model_is_never_asked_again(gemini):
    gemini.behaviour["first"] = "gone"
    assert ask()[1] == "second"
    assert "first" not in model_order()


def test_a_bad_key_stops_at_once(gemini):
    gemini.behaviour["first"] = "bad key"
    with pytest.raises(RuntimeError, match="API key not valid"):
        ask()
    assert gemini.asked == ["first"]                     # no point asking the others with the same key


def test_a_model_over_its_minute_limit_is_asked_again_when_google_says(gemini):
    # T07 in the December 2026 run: the fast models were briefly over their limits and the bill
    # fell through to a slow model (51 s). Now the fast one is asked again once its pause is over.
    gemini.behaviour.update(first="busy once", second="slow", third="slow")
    answer, model, took = ask()
    assert model == "first"
    assert took < 1.5


def test_when_every_model_stays_busy_it_keeps_trying_then_gives_up(gemini, monkeypatch):
    monkeypatch.setattr(read_invoice, "BUSY_PAUSE_S", 0.2)
    monkeypatch.setattr(read_invoice, "GIVE_UP_AFTER_S", 1.0)
    gemini.behaviour.update(first="busy", second="busy", third="busy")
    t0 = time.monotonic()
    with pytest.raises(RuntimeError, match="no model could read"):
        _ask(["read the date"], DateReading, progress=lambda m: None)
    assert time.monotonic() - t0 < 1.5                   # then the bill is held for a person, not left hanging
    assert len(gemini.asked) > 3                         # each model was asked again after its pause
