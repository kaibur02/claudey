# How he decides what to do and say

## From your message to a painting

1. **Read once.** With a chat model on, it gets your recent messages and the list of commands, and answers
   with `{"reply": ..., "commands": [...]}`. Without one, word rules in `commands.py` produce the same commands.
2. **Check.** Anything unknown or malformed is rejected as a whole, and he answers with the local rules
   instead. A model can propose; only the daemon acts.
3. **Write it down.** `paint` and `write` go on his list (shown above the message box). Only then is the
   reply posted, so he cannot promise something that was not recorded.
4. **Do it.** A requested piece goes before his own ideas and wakes him from a nap. If he is in the middle
   of something, it is next. He walks to the station that offers the activity.
5. **Make it.** The "making things" provider gets your description. For a painting without one, or over its
   limits, he uses the closest built-in picture and says so.
6. **Hand it over.** He leaves you a message with the finished piece.

## The commands

| Command | Does | Arguments |
|---|---|---|
| `paint` | A picture | `brief`, `title`, `subject` (closest built-in picture) |
| `write` | A poem, story, ideas, haiku, letter, recipe or field notes | `brief`, `title`, `kind` |
| `build` | A game, tool, web page or 3D scene on his computer | `brief`, `title` |
| `renovate` | Draws up a new look for his room, for you to approve | `brief`, `title` |
| `go_to` | Walks somewhere | `station` (from the map) |
| `rest` | Naps | none |
| `cancel_requests` | Empties the waiting list | none |

**To add one:** add it to `COMMANDS` in `services/worldd/worldd/commands.py` (the model's instructions
are generated from that), handle it in `World._accept`, teach the word rules if it should work offline,
and add example messages to `tests/fixtures/messages.json`. When he misreads you, add your sentence to
that file first, then fix the rule or the command's description until it passes.

## His computer

Ask him to build something and he goes to the desk; your "making things" provider writes one web page,
which you open from his message or the Gallery.

- **Walled off.** It runs in a sandboxed frame: no cookies or storage, no access to the world around it, and
  nothing can be loaded or sent. Nothing he builds runs on the computer itself. three.js is supplied.
- **No fallback.** Without a ready helper he says so. Over the hourly allowance, it waits on his list.
- **Time.** A build may take up to 4 minutes, as far as the run-time allowance in Settings has room.
- **Limits for now.** Each request makes a new page (he cannot yet edit one), pages cannot save progress,
  and they are not tried out before you get them; a script error shows as a note at the bottom of the page.
- Pages he builds are only made when you ask.

A downloaded page keeps its content policy, but a browser cannot sandbox a local file as strictly as the
viewer does. It is code written by a model: treat it like any download.

## Changing his room

Ask for it ("put a cat bed by the window", "paint the walls sage green"). He plans it at his desk and the
**Home** tab shows the idea with a picture. Nothing changes until you press *Use this*. Every arrangement
is kept: switch back and forth, archive ones you want out of the way, or delete them. The original room is
always there.

He can move, add, remove and recolour things and invent small items from simple shapes. He cannot remove
what he needs, block his own way, add rooms, or run code. See [extending-the-world.md](extending-the-world.md).

## What he does on his own

With nothing on his list, every few minutes (*Pace* in Settings) `World.candidates` scores each painting
subject, kind of writing and a nap: personality sliders, what you have liked or disliked, how recently he
did it, tiredness and some chance. The highest wins. The Gallery shows why each piece was chosen.

## Where to tune him

| To change | Edit |
|---|---|
| Personality, mood, pace | Settings ([personality.md](personality.md)) |
| His voice with a chat model | `build_context` in `chat.py` |
| His voice without one | `dialogue.py` |
| What can be asked | `commands.py` |
| How choices are weighed | `World.candidates` |
| Built-in pictures and writing | `art.py`, `writing.py` |

These last ones are code: run `ops/check.sh`, then `ops/install.sh`.

## When outside services are used

- **Chat:** whenever you send a message.
- **Something you asked for:** whenever limits allow, even if you close the page.
- **His own projects:** only while someone is watching (a setting, on by default).
