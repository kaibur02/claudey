"""His temperament and mood (docs/personality.md)."""
import pytest
from conftest import patch, run
from worldd import chat, mood, providers
from worldd.contracts import Personality

STRONG = ("wildly", "overwhelmingly", "intense", "stomp", "gush")
EVERY = {"joy": 1, "sadness": 1, "anger": 1, "excitement": 1, "silliness": 1}


def person(**values) -> Personality:
    return Personality.model_validate(values)


def test_each_slider_stop_says_something_different():
    for trait in (*mood.TRAITS, "chattiness", "cheerfulness", "moodiness"):
        said = {mood.for_chat(person(**{trait: stop / 4}), 0, 0.7) for stop in range(5)}
        assert len(said) == 5, trait


def test_the_gentle_mode_is_never_extreme_whatever_is_stored():
    for value in (0, 1):
        sliders = {name: value for name in (*mood.TRAITS, "chattiness", "cheerfulness", "moodiness")}
        for lift, energy in ((-1, 0.1), (1, 1)):
            p = person(**sliders, intense=False, feelings=EVERY)
            words = mood.for_chat(p, lift, energy) + mood.for_making(p, lift, energy)
            assert not any(word in words.lower() for word in STRONG), words
            assert mood.face(p, lift, "content") not in ("sad", "angry")


def test_intense_feelings_are_strong_bounded_and_keep_him_doing_things():
    p = person(intense=True, feelings={"anger": 1, "sadness": 0.5})
    words = mood.for_chat(p, 0, 0.7)
    assert "completely, overwhelmingly angry and very sad" in words
    assert mood.LIMITS in words and "still include the command" in words
    assert mood.face(p, 0, "happy") == "angry"
    assert mood.face(p, 0, "sleepy") == "sleepy"
    assert mood.LIMITS in mood.for_making(p, 0, 0.7)


def test_ticked_with_nothing_raised_is_the_normal_mode():
    assert mood.for_chat(person(intense=True), 0, 0.7) == mood.for_chat(person(), 0, 0.7)


def test_events_lift_and_lower_him_then_fade():
    state = {}
    mood.nudge(state, 0, "praised")
    assert mood.offset(state, 0) == 0.5
    assert mood.offset(state, mood.HALF_LIFE_MS) == pytest.approx(0.25)
    mood.nudge(state, 0, "disliked")
    assert mood.offset(state, 0) == pytest.approx(0.1)
    steady, moody = person(moodiness=0), person(moodiness=1)
    assert mood.spirits(steady, -1) > mood.spirits(moody, -1)


def test_the_manner_reaches_the_chat_instructions():
    manner = mood.for_chat(person(intense=True, feelings={"silliness": 1}), 0, 0.2)
    instructions, _ = chat.build_context(name="Claudey", doing="napping", last_work=None, manner=manner,
                                         memories=["x" * 900] * 5, history=[{"role": "owner", "body": "hi"}])
    assert manner in instructions


def test_the_mood_is_sent_with_a_piece_of_writing():
    asked = providers.prompt_for({"context": {"tool": "notebook", "title": "T", "kind": "a poem", "mood": "very sad."}})
    assert asked.endswith("Your mood while making it: very sad.")


def test_intense_feelings_show_in_the_room_and_stop_when_unticked(world):
    patch(world, {"personality": {"intense": True, "feelings": {"anger": 1}}})
    seen = set()
    for _ in range(900):
        run(world, 1)
        seen.add(world.state["status"])
        assert world.pose()["expression"] in ("angry", "sleepy")
    antics = {text for text, _, _ in mood.FEELINGS["anger"]["habits"]}
    assert antics & seen
    patch(world, {"personality": {"intense": False}})
    world.state["creature"]["expression"] = "angry"  # as if unticked in the middle of an antic
    assert world.pose()["expression"] not in ("sad", "angry")
    assert world.settings.doc.personality.feelings.anger == 1  # kept for next time


def test_praise_lifts_his_mood(world):
    world.post_message("I love your painting, well done", [])
    run(world, 30)
    assert mood.offset(world.state, world.state["world_ms"]) > 0.3
