# Miss & Dragon

One board. A few AIs. Real work.

[![MIT](docs/badges/license.svg)](LICENSE) ![Python 3.11+](docs/badges/python.svg)

<img src="docs/images/cast.svg" alt="The cast: Big Fish is you, who sets the direction, says yes or no and has the last word; Miss (Claude) plans, hands out and reviews; Dragon (GPT) runs, builds and delivers; Kitten (Gemini) looks things up, spots holes and steps in" width="900">

[简体中文](README.zh-CN.md) · [Install guide](docs/install-with-agent.md) · [On your phone](docs/phone.md) · [Design philosophy](docs/DESIGN_PHILOSOPHY.md) · [Architecture](docs/ARCHITECTURE.md)

<!-- Room for the film: once it is out, put its address in place of VIDEO_ADDRESS, then delete this line and the arrow below.
[![Miss & Dragon: one board, a few AIs, real work](docs/images/film.en.jpg)](VIDEO_ADDRESS)
-->

You keep Claude in one window and GPT in another, and the one carrying messages between them is you. Miss & Dragon is a board on your own computer that seats Claude, GPT and Gemini at the same table. Say what you want in the room; they split the work, do it, check each other, and stop to ask you when it matters. Any one of the three is enough.

<img src="docs/images/screen-pink-top.en.png" alt="The board: a decision for you, running work and new reports on the left; on the right the room, where Dragon waits for a yes before changing a file" width="900">

<sub>“Understanding meows” is a made-up sample project. Full pages: [pink](docs/images/screen-pink.en.png) · [blue](docs/images/screen-blue.en.png)</sub>

## Install

Send these two lines to Codex, Claude Code or Antigravity:

```text
Install Miss & Dragon for me by following this guide:
https://github.com/Teddytututu/miss-and-dragon/blob/main/docs/install-with-agent.md
```

When it is done, it gives you a local address and asks what you want to do, what you want to end up with and what to call you. Open the board and say your first line in the room.

- **Want a look first?** Send `Using that guide, open a sample board for me first.` The sample is a made-up project with all three on it. It is for looking only, starts nobody, and stays apart from real projects.
- **What you need:** Python 3.11 or newer, and the command line of at least one assistant, installed and signed in (see [The assistants](#the-assistants)). It uses your own subscriptions; the board never asks for a key.
- **Systems:** tried item by item on Windows 11. macOS and Linux run the same code but have not been tried item by item.

## What it does

<img src="docs/images/one-line.svg" alt="What one line sets off: you say a line, Miss takes it, Dragon starts, somebody else checks, work that is not good enough goes back once more, the result goes on the tree, and what is yours to decide waits at the top" width="900">

**Say one line and somebody starts.** Tell the room what you want. Tap a face to see each step: what was read, what was changed.

**Anything that matters stops and asks.** Before a file is changed or a command runs, a card shows exactly what would change. Press Allow or Refuse, or stop the whole thing at any time. How often they ask is up to you, in Settings.

**Not sure? Brainstorm.** Press Brainstorm under the box and say one line. Each of them answers alone, and in the next round they pick holes in each other’s answers.

**Work goes out and comes back checked.** You only talk to the lead, who hands the work out. Somebody else reviews it, and work that is not good enough goes back to be redone. You carry no messages.

**What is yours to decide sits at the top.** One card per question, with the background, the choices and the one they would pick. Tap once and the work goes on.

**Results hang on one tree.** See at a glance which way worked and which did not. Reports live in one index, a tap away; classes, homework and meetings share one schedule.

**Work goes on while you are away.** Turn on “Keep going while I am away” in Settings: when one task is done the lead picks up the next, and when the lead runs out of quota another one steps in. It is off at first, and steps that need your yes keep waiting for you.

**You correct them once.** A correction becomes a rule that everyone follows from then on. If the same mistake comes back, it becomes a check that holds the message before it is posted.

**Out of the house, same board.** Open it on your phone, say a line, and the computer at home gets on with it. Phone access is off at first; the [phone page](docs/phone.md) shows how to open it.

<img src="docs/images/phone.en.png" alt="The room on a phone: you said a line, Miss took it, and Dragon is waiting for a yes" width="300">

**And it is a notebook.** Pink, blue or night, in English or Chinese. Everyone has 32 moods, which double as stickers.

## The assistants

| | Install | Sign in, in a terminal |
| --- | --- | --- |
| Miss, Claude | [Claude Code](https://code.claude.com/docs/en/quickstart) (`claude`) | `claude auth login` |
| Dragon, GPT | [Codex CLI](https://developers.openai.com/codex/cli) (`codex`) | `codex login` |
| Kitten, Gemini | [Antigravity CLI](https://antigravity.google/docs/getting-started?tab=cli) (`agy`) | `agy login` |

Whoever is installed is on the board. The others do not show up at all, not even their portraits or stickers. Add one later and it joins by itself; to give one a rest, switch it off under “Who is on this board” in Settings.

The lead is the first one in this table who is on the board. With one assistant, it does the work and checks it itself. Picking holes in each other’s ideas, and review by somebody else, take two or more.

## Safe by default

- The board opens on this computer only (`127.0.0.1`), and every record is a plain file under `data/`.
- Only this computer can put the assistants to work. Phone access is off at first, and a second switch decides whether the phone may start them.
- By default every change asks you first. The board never adds a flag that skips permissions.
- They work in the folder you name. At first that is the folder the board is installed in; change it in Settings.
- What you say, and the files they read, go to that assistant’s provider, just as when you use its command line yourself.

## Design principles

Your time is the scarcest thing here (the full version is in [Design philosophy](docs/DESIGN_PHILOSOPHY.md)), so:

1. **The board is for people; anyone can sit behind it.** Claude, GPT, Gemini: use the ones you have. Numbers meant for machines (such as `T###`) stay off the page.
2. **What needs you is at the top; details open on request.** A sticky note says one thing. “Details” opens the background, the reasons, the steps and the references.
3. **Reports are drafts until accepted.** What an AI wrote starts as a draft. Only accepted reports go on the results tree, and the tree is tidied weekly together with the main projects.
4. **GPUs stay busy, after you have looked.** When the queue runs low, the next batch is written and tried in advance; you look over the settings before it runs.
5. **Mistakes that keep coming back are fixed with programs.**

## Pitfalls we hit

**GPT asks you dozens of questions a day?**
The worst day had 47, mostly small stuff. Now her questions go to Miss first, who settles most of them on the spot; only the ones that truly need you reach you.

**Rented GPUs, half unused?**
One 24-hour rental spent only 53% of the time computing. Now the work is prepared and test-run before the rental starts.

**Cards idle, AI asleep?**
Dragon used to handle one thing and go back to sleep. Now every wake goes through all open work, and it sleeps only when nothing is left.

**The backend stopped overnight and nobody noticed?**
One badly formatted record made the night watch stall for 9.5 hours. Now the record-writing entry validates the required format before saving.

<img src="docs/images/mistake-to-program.svg" alt="Six recurring problems, each turned into a rule a program enforces" width="900">

## For developers

The room starts the `claude`, `codex` and `agy` command lines, reads every step back onto the page, and holds a step that needs a yes. The server uses the Python standard library, and the page is plain JavaScript. The assistants file tasks, ask questions and hand work in through one entry, `python scripts/agent.py`; you never need to type a command.

[Architecture](docs/ARCHITECTURE.md) · [All commands](docs/agent-commands.md) · [Roles](protocol/roles.md) · [Schedules for desktop sessions](docs/agent-schedules.md) · [GPU dispatcher](docs/optional-gpu-dispatcher.md) · [Optional integrations](docs/integrations.md) · [Changes](CHANGELOG.md)

```text
board/       web app, the engine behind the room, the notebook page and its pictures
scripts/     commands, setup, night watch and release tools
protocol/    agreements on roles, task steps, decisions and messages
personas/    a card for each assistant
templates/   starting points for tasks and reports
tests/       every test: python -B scripts/verify.py
docs/        guides, diagrams and screenshots
data/        the records of your project, made at the first start and never published
```

There is also a complete example that uses no model at all: one made-up research question, from asking to a trial run, a rejected answer, a revision and a report. With the board installed (`.venv/bin/python` on macOS and Linux):

```sh
.venv/Scripts/python scripts/demo_research.py --data-dir work/my-study
.venv/Scripts/python -m board start --data-dir work/my-study --port 18780
```

[Walk through the example](docs/research-workflow.md) · [Manual packets](docs/manual-packets.md) · [Guided demo](docs/portfolio-demo.md) · two case studies in code: [shared reading state](docs/case-shared-reading.md) and [task claims](docs/case-task-claims.md)

## License and thanks

The code and the original drawings are under [MIT](LICENSE); the pictures are described in the [artwork notes](assets/README.md). The Xiaolai font is under the SIL Open Font License, and its notice sits next to the font. The room’s queue, its clean shutdown and its way of picking conversations up again follow the open-source project [slopus/happy](https://github.com/slopus/happy) (MIT). Everything else is listed in the [third-party notices](docs/third-party-notices.md).

The character pictures are AI-generated fan art. The looks of Miss, Dragon and Big Fish follow the AI-girl designs by ZipZipPipe on Bilibili; the whale girl began as an original character by 上善无形.
