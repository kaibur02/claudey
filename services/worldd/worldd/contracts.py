"""Versioned wire contracts. This file is the source of truth: JSON Schema and TypeScript are generated from it."""
from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Unit = Annotated[float, Field(ge=0.0, le=1.0)]
Color = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]
Point = tuple[Unit, Unit]


# --- paint and notebook tool actions ------------------------------------------------------------

class Stroke(Strict):
    points: Annotated[list[Point], Field(min_length=1, max_length=200)]
    color: Color
    width: Annotated[float, Field(gt=0, le=0.2)] = 0.01
    opacity: Unit = 1.0


class Shape(Strict):
    kind: Literal["ellipse", "rect", "polygon"]
    points: Annotated[list[Point], Field(min_length=2, max_length=64)]
    color: Color
    opacity: Unit = 1.0


class NewCanvasArgs(Strict):
    title: Annotated[str, Field(min_length=1, max_length=80)]
    background: Color = "#FFF6EA"


class StrokesArgs(Strict):
    strokes: Annotated[list[Stroke], Field(min_length=1, max_length=64)]


class ShapesArgs(Strict):
    shapes: Annotated[list[Shape], Field(min_length=1, max_length=64)]


class LayerArgs(Strict):
    name: Annotated[str, Field(min_length=1, max_length=40)]


class UndoArgs(Strict):
    toRevision: Annotated[int, Field(ge=1)]


class NewNoteArgs(Strict):
    title: Annotated[str, Field(min_length=1, max_length=80)]
    visibility: Literal["private", "shared"] = "private"


class WriteArgs(Strict):
    text: Annotated[str, Field(min_length=1, max_length=4000)]
    mode: Literal["append", "replace"] = "append"


class NewAppArgs(Strict):
    title: Annotated[str, Field(min_length=1, max_length=80)]
    html: Annotated[str, Field(min_length=1, max_length=200_000)]


class Action(Strict):
    schemaVersion: Literal[1] = 1
    type: str
    actionId: Annotated[str, Field(min_length=1, max_length=120)]
    expectedRevision: Annotated[int, Field(ge=0)] = 0
    targetId: str | None = None
    args: dict[str, Any]


ACTION_ARGS: dict[str, type[BaseModel]] = {
    "paint.new_canvas": NewCanvasArgs,
    "paint.add_layer": LayerArgs,
    "paint.add_strokes": StrokesArgs,
    "paint.add_shapes": ShapesArgs,
    "paint.undo": UndoArgs,
    "notebook.new": NewNoteArgs,
    "notebook.write": WriteArgs,
    "notebook.undo": UndoArgs,
    "computer.new": NewAppArgs,
}


# --- settings -------------------------------------------------------------------------------

Role = Literal["planning", "dialogue", "reflection", "creative_design"]
ProfileName = Literal["Offline", "Eco", "Balanced", "Creative", "Sleep", "Custom"]


class Routes(Strict):
    planning: str = "local.rules"
    dialogue: str = "local.rules"
    reflection: str = "local.rules"
    creative_design: str = "local.rules"


class Limits(Strict):
    windowSec: Annotated[int, Field(ge=60, le=604800)] = 3600
    maxCloudAttempts: Annotated[int, Field(ge=0, le=1000)] = 0
    maxConcurrentCloud: Annotated[int, Field(ge=0, le=4)] = 0
    maxWorkerMsPerWindow: Annotated[int, Field(ge=0, le=86_400_000)] = 0
    attemptTimeoutMs: Annotated[int, Field(ge=1000, le=600_000)] = 90_000
    onlyWhileWatched: bool = True  # his own projects use outside services only while someone is watching
    maxChatCalls: Annotated[int, Field(ge=0, le=1000)] = 30  # per window, separate from creative jobs
    maxPaidMicrosPerDay: Annotated[int, Field(ge=0, le=100_000_000)] = 250_000  # millionths of a US dollar
    strict: bool = True


class Feelings(Strict):
    """Strong feelings, used only while `intense` is ticked (worldd/mood.py)."""
    joy: Unit = 0
    sadness: Unit = 0
    anger: Unit = 0
    excitement: Unit = 0
    silliness: Unit = 0


class Personality(Strict):
    curiosity: Unit = 0.7
    playfulness: Unit = 0.6
    calm: Unit = 0.5
    sociability: Unit = 0.6
    cheerfulness: Unit = 0.75
    cheekiness: Unit = 0.25
    chattiness: Unit = 0.5
    moodiness: Unit = 0.5
    intense: bool = False  # for fun: strong feelings, off unless ticked
    feelings: Feelings = Feelings()


class Activity(Strict):
    goalIntervalSec: Annotated[int, Field(ge=60, le=86400)] = 900  # the wait, or the shortest wait of a range
    goalIntervalMaxSec: Annotated[int, Field(ge=0, le=86400)] = 0  # longest wait of a range; 0 means a fixed wait
    workStepSec: Annotated[int, Field(ge=3, le=600)] = 14
    inventToys: bool = True  # now and then he thinks up a little game and builds it with the making-things helper

    @model_validator(mode="after")
    def _range_runs_upwards(self):
        if self.goalIntervalMaxSec and self.goalIntervalMaxSec < self.goalIntervalSec:
            raise ValueError("the longest wait must not be shorter than the shortest")
        return self


class Presence(Strict):
    greet: bool = True
    greetCooldownSec: Annotated[int, Field(ge=0, le=86400)] = 300


class Memory(Strict):
    retentionDays: Annotated[int, Field(ge=1, le=3650)] = 365
    reflectEveryProjects: Annotated[int, Field(ge=2, le=100)] = 5


class Display(Strict):
    quality: Literal["low", "medium", "high"] = "high"
    reducedMotion: Literal["system", "on", "off"] = "system"
    showDiary: bool = False
    sound: bool = True  # his chatter, footsteps, brush and keys
    volume: Annotated[int, Field(ge=0, le=100)] = 60
    music: bool = True  # background music in the house (docs/sound-and-music.md)
    musicVolume: Annotated[int, Field(ge=0, le=100)] = 30
    musicTrack: str = Field("", max_length=140)  # a track id; empty plays the first
    character: str = Field("claudey", pattern=r"^[a-z0-9_-]{1,40}$")


class Settings(Strict):
    schemaVersion: Literal[1] = 1
    profile: ProfileName = "Balanced"
    routes: Routes = Routes()
    limits: Limits = Limits()
    allowPaidFallback: bool = False
    personality: Personality = Personality()
    activity: Activity = Activity()
    presence: Presence = Presence()
    memory: Memory = Memory()
    display: Display = Display()


# --- API bodies -----------------------------------------------------------------------------

class ModeCommand(Strict):
    mode: Literal["pause", "resume", "reset_stop"]


class NewMessage(Strict):
    body: Annotated[str, Field(min_length=1, max_length=2000)]
    artifactIds: Annotated[list[str], Field(max_length=8)] = []


class SessionExchange(Strict):
    code: Annotated[str, Field(min_length=4, max_length=40)]


# --- server-to-client records ---------------------------------------------------------------

class CreaturePose(Strict):
    x: float
    z: float
    heading: float
    activity: Literal["idle", "walk", "sit", "work", "rest", "look"]
    gesture: Literal["wave", "cheer", "think"] | None
    expression: Literal["happy", "surprised", "excited", "thoughtful", "curious", "proud", "sleepy", "content", "wink", "sad", "angry"]
    station: str | None
    activeRoute: str | None


class Event(Strict):
    schemaVersion: Literal[1] = 1
    epoch: str
    seq: int
    tick: int
    type: str
    at: str
    data: dict[str, Any]


class Message(Strict):
    id: str
    role: Literal["owner", "creature"]
    body: str
    artifactIds: list[str]
    replyTo: str | None
    status: Literal["queued", "answered", "deferred", "delivered", "read"]
    at: str
    readAt: str | None


class Artifact(Strict):
    id: str
    projectId: str | None
    kind: Literal["drawing", "note", "app"]
    title: str
    filename: str
    visibility: Literal["private", "shared"]
    revision: int
    digest: str
    size: int
    provenance: str
    updatedAt: str


EXPORTED: list[type[BaseModel]] = [
    Action, NewCanvasArgs, LayerArgs, StrokesArgs, ShapesArgs, UndoArgs, NewNoteArgs, WriteArgs, NewAppArgs,
    Settings, ModeCommand, NewMessage, SessionExchange, CreaturePose, Event, Message, Artifact,
]
