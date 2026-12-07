"""From the owner's words to him actually doing it."""
import json
from pathlib import Path

import pytest

from conftest import patch, run, run_until
from mocks import ENABLE, adapters
from test_chat import answer, replies, talking
from worldd import commands

MESSAGES = json.loads((Path(__file__).parent / "fixtures" / "messages.json").read_text())


@pytest.mark.parametrize("case", MESSAGES, ids=lambda c: c["says"][:40])
def test_word_rules_read_real_messages(case):
    calls = commands.read_locally(case["says"])
    assert [c.name for c in calls] == case["does"]
    if "subject" in case:
        assert calls[0].args.subject == case["subject"]
    if "mentions" in case:
        assert case["mentions"] in calls[0].args.brief.lower()


def test_plain_words_are_a_reply_with_nothing_to_do():
    assert commands.read_answer("I'm so glad you had fun!") == ("I'm so glad you had fun!", [])


@pytest.mark.parametrize("answer_text", [
    "",
    '{"reply": "half an ans',
    '{"reply": "ok", "commands": [{"name": "delete_everything"}]}',
    '{"reply": "ok", "commands": [{"name": "paint", "args": {}}]}',
    '{"commands": []}',
])
def test_a_model_cannot_do_anything_outside_the_list(answer_text):
    with pytest.raises(ValueError):
        commands.read_answer(answer_text)


def test_extra_fields_are_dropped_and_null_means_none():
    _, calls = commands.read_answer('{"reply": "ok", "commands": [{"name": "paint", "args": {"brief": "x", "path": "/etc"}}]}')
    assert calls[0].args.brief == "x" and not hasattr(calls[0].args, "path")
    assert commands.read_answer('{"reply": "ok", "commands": null}') == ("ok", [])
    # the shape gpt-6-luna actually produced
    _, calls = commands.read_answer('{"reply": "ok", "commands": [{"paint": {"brief": "a sunset", "subject": "sea"}}]}')
    assert calls[0].name == "paint" and calls[0].args.subject == "sea"


def test_titles_leave_out_the_politeness():
    assert commands.read_locally("paint me the sea please")[0].args.title == "Sea"


def test_only_the_request_travels_not_the_rest_of_the_message():
    call = commands.read_locally("My boss was awful today. Can you paint me a sunset? I feel tired.")[0]
    assert call.args.brief == "Can you paint me a sunset?"


def test_a_request_is_kept_even_if_the_model_forgets_the_command(make_world):
    launched = []
    world = talking(make_world, launched)
    world.post_message("I want to see a sunset", [])
    run(world, 3)
    answer(launched[0], "I'll paint you one!")
    run(world, 2)
    assert world.open_requests() and replies(world) == ["I'll paint you one!"]


SUNSET = {"name": "paint", "args": {"brief": "a sunset, peach sky and a purple ribbon", "title": "Peach Sunset"}}


def painting(world):
    project = world.project()
    return project and project["title"] == "Peach Sunset"


def test_a_request_goes_straight_to_the_easel_and_comes_back_to_you(make_world):
    launched = []
    world = talking(make_world, launched)
    run(world, 2)
    world.state["creature"].update(activity="rest")  # asking wakes him
    world.state["until"] = world.state["world_ms"] + 600_000
    world.post_message("I want to see a sunset", [])
    run(world, 3)
    answer(launched[0], "Ooh, a peach sunset!", [SUNSET])
    run(world, 2)
    assert replies(world) == ["Ooh, a peach sunset!"] and painting(world)
    assert world.state["creature"]["station"] == "easel"
    assert world.open_requests() == [{"id": world.open_requests()[0]["id"], "tool": "paint",
                                      "label": "Peach Sunset", "status": "started"}]
    run_until(world, lambda: not world.open_requests(), limit=900)
    note = world.messages()["messages"][-1]
    assert "Peach Sunset" in note["body"] and "you asked for" in note["body"] and note["artifactIds"]
    assert "simple brushes" in note["body"]  # nobody was there to paint it better


def test_the_painter_gets_your_words_even_after_you_leave(make_world):
    launched = []
    world = make_world(adapters=adapters(launched))
    patch(world, {**ENABLE, "limits": {**ENABLE["limits"], "onlyWhileWatched": True}})
    world.post_message("Can you paint me a sunset please", [])
    run_until(world, lambda: launched, limit=120)
    assert "sunset" in launched[0].request["context"]["request"]
    sent = world.store.one("SELECT detail FROM audit WHERE kind='job.context'")
    assert "owner_request" in json.loads(sent["detail"])["categories"]


def test_his_own_ideas_stay_local_while_nobody_is_watching(make_world):
    launched = []
    world = make_world(adapters=adapters(launched))
    patch(world, {**ENABLE, "limits": {**ENABLE["limits"], "onlyWhileWatched": True}})
    run(world, 1800, 2)
    assert not launched


def test_nothing_is_promised_that_was_not_written_down(make_world):
    launched = []
    world = talking(make_world, launched)
    world.post_message("go to the roof", [])
    run(world, 3)
    answer(launched[0], "On my way to the roof!", [{"name": "go_to", "args": {"station": "roof"}}])
    run(world, 2)
    assert replies(world) == ["I can't do that one: there is no such place in my room."]
    assert not world.open_requests()


def test_asking_again_does_not_double_up_and_can_be_cancelled(make_world):
    world = make_world()
    patch(world, {"activity": {"goalIntervalSec": 3600}})
    run_until(world, lambda: world.state["projectId"], limit=4000)  # busy with something of his own
    for text in ("I want to see a sunset", "Wake up claudey it's time to paint"):
        world.post_message(text, [])
        run(world, 4)
    assert len(replies(world)) == 2
    waiting = world.open_requests()
    assert len(waiting) == 1 and "sunset" in waiting[0]["label"].lower()
    world.post_message("never mind", [])
    run(world, 6)
    assert "crossed it off" in replies(world)[-1]
    assert not world.open_requests()


def test_a_chosen_provider_with_zero_limits_says_so(make_world):
    world = make_world(adapters=adapters([]))
    patch(world, {"routes": {"creative_design": "mock.task"}})
    assert world.broker.creative_state() == {"route": "mock.task", "blocked": "limits_zero"}
    patch(world, ENABLE)
    assert world.broker.creative_state()["blocked"] is None


def test_a_piece_a_helper_finished_is_credited_to_the_helper(make_world):
    launched = []
    world = make_world(adapters=adapters(launched))
    patch(world, ENABLE)
    world.post_message("paint me the sea please", [])
    run_until(world, lambda: launched, limit=200)
    launched[0].succeed()
    run_until(world, lambda: not world.open_requests(), limit=200)
    assert world.artifacts()[0]["provenance"] == "mock.task"
