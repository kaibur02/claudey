# Changing his home

How to renovate the room, expand the house or add an outdoor area. None of these changes touch his
identity, memories or artwork.

## Where things live

| What | File |
|---|---|
| Layout: areas, doorways, furniture, places he can go | `services/worldd/worldd/maps/home.json` |
| Walking, validation | `services/worldd/worldd/room.py` |
| How each piece of furniture looks | `PROPS` in `apps/viewer/src/scene/room.ts` |
| Optional furniture models | `assets/props/*.glb` |

The layout exists only in the map file. The daemon sends it to the viewer, so the two cannot disagree.

## The map file

Units are metres. `x` is right, `z` is toward the viewer, and `facing` 0 looks toward the viewer
(3.14159 looks at the back wall).

- `areas`: rectangles `[minX, minZ, maxX, maxZ]`. `inset` is the margin he keeps from the edges (his
  own radius if omitted). `ground` is `planks` or `grass`. `walls` is any of `back`, `left`, `right`.
- `portals`: doorways, `{"between": ["room", "garden"], "at": [x, z]}`. `at` sits on the shared edge.
  This is the only way he moves between areas.
- `props`: `kind`, `at`, and optionally `turn` (radians), `size`, `spot` (makes it clickable),
  `solid` (radius he walks around, not counting his own) and `solidAt` (if the solid part is off-centre).
- `stations`: places he goes. `stand` is where he stands, `offers` is any of `paint`, `write`,
  `code`, `rest`, `look`, `idle` (the first one is what he does when he wanders there). `potter` makes him
  visit on his own: `weight`, and the status text while `going` and `doing`.
- `hubs`: waypoints that help him walk around furniture.
- `spawn`: the station he starts at, and returns to if his spot disappears.

At least one station must offer each of `paint`, `write` and `rest`.

## Recipes

**Move furniture.** Change the prop's `at`, and the matching station's `stand` and `facing`.

**Add something to look at.** Add a prop, then a station with `"offers": ["look"]` and a `potter` entry.

**New kind of furniture.** Either add a builder to `PROPS` in `room.ts` (build it around its own
origin), or put `name.glb` in `assets/props/` and use `{"kind": "model", "file": "name.glb", "at": [...]}`.

**Make the room bigger.** Widen the area's `rect`. The camera frames all areas automatically.

**Add an outdoor area.**

1. Add `{"id": "garden", "label": "the garden", "rect": [4, -3, 9, 3], "ground": "grass"}` to `areas`.
2. Add a portal on the shared edge: `{"between": ["room", "garden"], "at": [4.0, 1.9]}`.
3. Add a hub on each side of the doorway, such as `[3.4, 1.7]` and `[4.6, 1.9]`.
4. Add props and stations out there.

`tests/test_world_maps.py` builds exactly this and walks to it, so it is a working starting point.

## Limits to plan for

These are not built, and a bigger world will want them:

- The camera fits every area into one view. A large house needs a camera that follows him or a
  room switcher (`Scene.tsx`, `frame`).
- There are no walls between areas to look at, only the back, left and right walls of each.
- New *activities* (gardening, cooking) need behaviour code in `world.py` and an animation clip. New
  *places* for existing activities need only the map.
- He uses the first station that offers `paint`, `write` or `rest`; a second easel is decoration until
  the choice logic in `world.py` learns to pick.

## Apply a change

```sh
uv run pytest tests/test_world_maps.py   # refuses unreachable stations, blocked stands, missing activities
ops/check.sh                             # everything
ops/install.sh                           # build and replace the installed release
```

Then reload the page. When the map changes, a saved world keeps him where he is if that spot still
exists; otherwise he returns to the spawn point. Projects in progress resume at the new station.
The installer rejects an invalid map before replacing the working release.

## Arrangements he proposes

`services/worldd/worldd/decor.py` is the safety boundary. A model returns a list of operations (`move`,
`remove`, `recolor`, `add`, `new_item`, `room`); each is applied to a copy of the current room and kept
only if every rule still holds: essentials present, everything inside the floor, solid things apart, tall
things away from the front, wall pieces on a wall, and every place he uses still reachable.

- An arrangement is a complete map document stored in the database. The shipped map is "Original room".
- Only `POST /v1/home/{id}/apply`, which needs the owner's sign-in, changes the room.
- If a stored arrangement stops working (after an update, say), he starts in the original and it is marked.
- To add a kind of furniture: add its builder to `PROPS` in `room.ts`, its size to `KINDS` in `decor.py`,
  and its main colour to `MAIN_COLOR`. Add it to `ADDABLE` if he may put in more of them.

Walking needs no hand-placed hubs for new layouts: points around each solid are generated.
