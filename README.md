<div align="center">

# Claudey

### A tiny robot who lives in your browser. He paints, builds and redecorates.

[![Watch the 80-second tour](docs/media/poster.jpg)](docs/media/claudey.mp4)

**[▶ Watch the 80-second tour](docs/media/claudey.mp4)** · [What he can do](#what-he-can-do) · [How it works](#how-it-works) · [Run it](#run-it)

Lives on your own computer · Works offline · Uses your AI accounts only when you say so

![License: MIT](https://img.shields.io/badge/license-MIT-green)
![Local first](https://img.shields.io/badge/local-first-2ea44f)
![AI: your choice, off by default](https://img.shields.io/badge/AI-your%20choice%2C%20off%20by%20default-8957e5)

</div>

---

Claudey has a little room, an easel, a desk computer and a cushion. Left alone he potters about, paints,
writes and naps, and he keeps going while the browser is closed. Visit and he waves. Ask him for
something and he walks over and makes it.

## What he can do

<table>
<tr>
<td width="50%" valign="top">

### Chat, with a happy little chatter
His replies appear letter by letter with synthesized babble in his own voice.

![Saying hello](docs/media/hello.gif)

</td>
<td width="50%" valign="top">

### Paint what you ask for
“A sunset over the sea with a little sailboat.” He understands, walks to the easel and paints it.

![Painting on request](docs/media/paint.gif)

</td>
</tr>
<tr>
<td width="50%" valign="top">

### Build on his own computer
Games, tools and 3D scenes, as small web pages that run walled off from everything else.

![A 3D office, built on request](docs/media/build.gif)

</td>
<td width="50%" valign="top">

### Redecorate, with your permission
He proposes a new look with a preview. You approve it, and can switch back at any time.

![Renovating his room](docs/media/room.gif)

</td>
</tr>
</table>

**Also:** hold the mic and talk (speech becomes text on your own PC) · visit from your phone over your
private Tailscale network · a gallery of everything he has made · memories you can read, correct or
forget · pause and emergency stop.

## Two looks, one pet

![Switching looks](docs/media/looks.gif)

**Classic** is the pinwheel creature he started as. **Wick** is a lantern moth designed with Codex
(GPT-6.2-Astra). Switch with one tap; his name, memories and artwork stay.

![Wick's animations](docs/media/wick-poses.png)
![Wick's expressions](docs/media/wick-faces.png)

### The lamps show who is thinking
Coral for Claude, mint for OpenAI, periwinkle for Gemini (studio renders).

![The three lamps](docs/media/wick-lamps.png)

## Every room is kept

![The Home tab](docs/media/home.jpg)

<div align="center"><img src="docs/media/phone.png" width="260" alt="Claudey in a phone-sized browser"></div>

## How it works

A background service owns the world: where he is, what he remembers, what is on his list and what any AI
is allowed to do. The browser only draws it and sends your clicks and words.

```mermaid
flowchart LR
  you([You]) <--> viewer[Viewer<br/>React + Three.js]
  viewer <-->|HTTP + WebSocket<br/>this computer or your tailnet| daemon[World service<br/>Python, SQLite]
  daemon --> rules[Local rules<br/>always available]
  daemon -. when you connect one .-> chat[Chat<br/>ChatGPT plan or Claude Haiku API]
  daemon -. when limits allow .-> make[Making things<br/>Gemini, Claude Code or Codex]
  daemon --> voice[Voxtype<br/>speech to text, local]
```

### From a sentence to a finished thing

```mermaid
sequenceDiagram
  participant You
  participant World as World service
  participant Chat as Chat model
  participant Maker as Making-things model
  You->>World: "paint me a sunset"
  World->>Chat: message + the list of commands
  Chat-->>World: reply + {"paint": …}
  World->>World: check the command, write it on his list
  World-->>You: "Ooh, I'll paint that!"
  World->>World: walk to the easel
  World->>Maker: the description only
  Maker-->>World: shapes and strokes
  World->>World: validate, then paint them
  World-->>You: "Here's your painting"
```

### Models propose. The world decides.

```mermaid
flowchart TB
  idea[A model's answer] --> gate{Is it one of the<br/>allowed commands or<br/>operations, in bounds?}
  gate -- no --> drop[Left out, and he says so]
  gate -- yes --> kind{What kind?}
  kind -- painting / writing --> tools[Typed drawing and notebook tools]
  kind -- web page --> box[Sandboxed frame<br/>no network, no cookies, no storage]
  kind -- room change --> rules[Safety rules:<br/>nothing blocks him, essentials stay] --> ok{You approve?}
  ok -- yes --> home[His room changes<br/>and the old one is kept]
```

## Your accounts, your choice

Claudey ships with **no AI turned on**. On local rules alone he walks, paints, writes, naps and chats in a simple
way. Everything smarter is something *you* connect, with *your own* accounts, and each route can be switched off
again at any time. The demo world above used the author's choices (ChatGPT for chat, Gemini for making things);
yours can be completely different.

| What | Your options | Default |
|---|---|---|
| **Chat** (what he says) | Claude Haiku with your own Anthropic API key, or your ChatGPT plan | off: local rules |
| **Making things** (paintings, pages, room plans) | your Claude Code, Codex or Antigravity (Gemini) sign-in | off: local rules |
| **Limits** | replies per window, attempts, run time, and a daily spending ceiling for paid API use | strict |
| **Voice** | hold the mic and talk; speech becomes text on your PC with a local Whisper model via Voxtype | off until `claudey voice setup` |
| **Personality and look** | sliders for mood and temperament; two looks, Classic and Wick | yours to tune |

Connect with `claudey providers connect …` or `claudey providers test …`, choose in Settings, and disconnect with
`claudey providers disconnect …`. Every provider sees only what is listed in [providers](docs/providers.md).

## Privacy and limits

- Nothing is sent anywhere until you connect a provider. Each is off by default.
- Chat sends recent messages and a little context. Making things sends the description of the piece, and
  for room changes the room's layout. Details in [providers](docs/providers.md).
- Hourly limits cap AI use, and paid API use has its own switch and a daily ceiling.
- Your voice never leaves the computer.
- His web pages and room plans are written by AI: pages may have bugs, and designs are simple and stylised.

## Run it

Linux with `uv`, `npm` and Python 3.14 (developed on Omarchy).

    git clone https://github.com/kaibur02/claudey && cd claudey
    ops/install.sh
    systemctl --user start claudey && claudey open

Then connect what you like: `claudey providers`, `claudey voice setup`, `ops/remote.sh on`.

| Guide | |
|---|---|
| [Running and developing](docs/running.md) | commands, backups, phone access, voice |
| [Personality and mood](docs/personality.md) | the sliders, intense feelings, changing the words |
| [Sound and music](docs/sound-and-music.md) | the sound menu, adding your own tracks |
| [What you can ask](docs/commands.md) | how he decides, and where to tune him |
| [AI providers](docs/providers.md) | connecting accounts, what is sent |
| [His home](docs/extending-the-world.md) · [His looks](docs/character-pipeline.md) | changing the room and the character |
| [What has been verified](docs/acceptance.md) · [Credits](docs/licenses.md) | |
| [The original specification](docs/specification.md) | product direction, stories and contracts |

## Why it matters

Most AI companions live on someone else's server, reset when you close the tab, and need a subscription of their
own. Claudey is the opposite: a small, persistent creature that lives on your computer, keeps his memories in a
file you own, carries on while you are away, and only borrows a model when you allow it. He is a gentle way to
make AI feel like a hobby rather than a service: something to visit, play with and shape, not something that
watches you.

## Why open source

A pet that remembers things about you should keep those memories where you can read, correct or delete them, and
the code that decides what is sent to an AI company should be readable too. Open source makes both checkable. It
also makes Claudey a playground: change his room, his character model, his personality sliders or the commands he
understands, and share what you build.

## What's next

- **A full 24-hour endurance run**, to rule out slow growth over a day or more (the last soak test ran 6 hours).
- **Testing with real phones and microphones**, beyond the phone-sized browser and recorded audio used so far.
- **Owner-placed décor**, so you can furnish his room yourself rather than only approving his proposals.
- **A choice of speech model**, including multilingual Whisper models, instead of the fixed English one.

Claudey is actively maintained and regularly updated. Issues and ideas are welcome.

## License

[MIT](LICENSE). Claudey's model, expressions and room art are original work generated by scripts in this
repository; third-party packages keep their own licences ([credits](docs/licenses.md)).

---

<sub>The animations and the app footage in the video are real recordings of a demo world, with replies from
ChatGPT and creations from Gemini; waiting time is sped up where marked. The character portraits, pose,
expression and lamp sheets are renders of the model. The phone image is the app in a phone-sized browser.
The music is original and synthesized. Claude, ChatGPT and Gemini are their owners' trademarks; this
personal project is not affiliated with or endorsed by them.</sub>
