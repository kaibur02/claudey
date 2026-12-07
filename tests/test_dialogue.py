import random

import pytest

from worldd import dialogue

CTX = {"name": "Claudey", "energy": 0.8, "doing": "painting", "last_work": "Quiet Hills",
       "last_keys": {"tool:paint": 1, "subject:meadow": 1}}


def ask(text):
    return dialogue.reply(random.Random(1), text, CTX)


def test_praise_and_a_request_in_one_message_are_both_heard():
    text, intent, deltas, _ = ask("I love your swirls! Could you paint me the sea?")
    assert intent == "wish" and "sea" in text and text.startswith("Thank you")
    assert deltas["subject:swirl"] == pytest.approx(0.35) and deltas["subject:sea"] == pytest.approx(0.6)


def test_unnamed_praise_refers_to_the_latest_work():
    _, intent, deltas, _ = ask("that's beautiful")
    assert intent == "praise" and deltas == {"tool:paint": 0.35, "subject:meadow": 0.35}


def test_dislike_lowers_taste_and_is_not_read_as_praise():
    _, intent, deltas, _ = ask("I don't like the rain ones")
    assert intent == "dislike" and deltas["subject:rain"] < 0


@pytest.mark.parametrize("message,expected", [("hello!", "greeting"), ("what are you doing?", "status"),
                                              ("how are you", "mood"), ("who are you?", "name"),
                                              ("quantum chromodynamics", "unknown")])
def test_simple_intents(message, expected):
    assert ask(message)[1] == expected
