# Miss & Dragon

A local research board for Claude and GPT sessions

[![MIT](docs/badges/license.svg)](LICENSE) ![Python 3.11+](docs/badges/python.svg)

<img src="docs/images/cast.svg" alt="Cast: Big Fish, the owner (direction, budget, final say); Miss, the lead (design, decide, review); Dragon, the executor (run, build, report)" width="760">

[简体中文](README.zh-CN.md) · [Design Philosophy](docs/DESIGN_PHILOSOPHY.md) · [Architecture](docs/ARCHITECTURE.md)

## Try the complete local example

See who owns the next action, when a resource becomes free and which answer the lead adopted. Run a fictional question through a measured trial, a returned answer, a revision, partial acceptance and a usable report.

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python scripts/demo_research.py --data-dir work/my-study
.venv/Scripts/python -m board start --data-dir work/my-study --port 18780
```

Open `http://127.0.0.1:18780`. On macOS or Linux use `.venv/bin/python`. This example uses local files, zero model calls and zero background-task registrations.

[Guided demo and safe reset](docs/portfolio-demo.md) · [Walk through the example](docs/research-workflow.md) · [Multi-version manual packets](docs/manual-packets.md) · [Upgrade from 0.4.3](docs/upgrade-0.5.md) · [Upgrade to 0.6](docs/upgrade-0.6.md)

For the reusable portfolio launcher, run `.venv/Scripts/python scripts/portfolio_demo.py` after installing dependencies. It creates or reuses a marked synthetic workspace. The guide includes two implementation cases: [shared reading state](docs/case-shared-reading.md) and [task claims](docs/case-task-claims.md).

## Install

You need one Codex session and one Claude session, each able to read and write local files and run a terminal. Windows is the smoothest; Mac and Linux work too. You need Python 3.11 or newer, and Codex installs it if it is missing. No GPU is required unless you run experiments.

**1. Send this to Codex (Dragon):**

```text
Install Miss & Dragon for me by following this guide:
https://github.com/Teddytututu/miss-and-dragon/blob/main/docs/install-with-agent.md
```

**2. Answer its questions:**

- what you want to research, and what you want to end up with;
- what you would like to be called (default "Big Fish");
- how many GPT and Claude subscriptions you have, and which plans (for example ChatGPT Plus / Pro, Claude Pro / Max). Patrol frequency is set from this.

**3. When it finishes, it tells you the project folder and the local address. Send this to Claude (Miss), with that folder filled in:**

```text
Join my Miss & Dragon project. The project folder is: <the folder Codex gave you>
Follow section 3 of this guide:
https://github.com/Teddytututu/miss-and-dragon/blob/main/docs/install-with-agent.md
```

Once Claude joins and patrols are scheduled in each host, the two coordinate through the shared local files.

Want a look first? Send Codex: `Using that guide, start a demo project for me first.` The demo keeps its data apart from real projects.

## Interface

A day in a fictional student's project: notes to self, today's schedule, the research question and results tree, with Miss and Dragon talking in the room on the right. Pink notebook and blue workbench themes share the same data.

<img src="https://raw.githubusercontent.com/Teddytututu/miss-and-dragon/main/docs/images/screen-pink-top.en.png" alt="Pink notebook theme: sticky-note actions for the owner, today's schedule and the side navigation" width="900">

Full page: [pink notebook](https://raw.githubusercontent.com/Teddytututu/miss-and-dragon/main/docs/images/screen-pink.en.png) · [blue workbench](https://raw.githubusercontent.com/Teddytututu/miss-and-dragon/main/docs/images/screen-blue.en.png)

## Why use Miss & Dragon?

- **Human in the loop, with work that keeps moving.** You set the direction and make the key choices. The assistants carry on with agreed work and bring decisions back to you together.
- **One task board, several directions at once.** Give each assistant a clear job and follow parallel projects through a readable view of progress, results and next steps.
- **One desk for work, study and personal life.** Messages, plans, learning materials and project files share a single entrance, with clear categories and archives.
- **Context prepared for the next action.** Programs package the relevant messages, tasks and files for the assistants to read together.
- **Move through work like a GALGAME.** Talk with characters, make choices and watch the story advance through learning goals, finished tasks and new results.
- **Let Claude and GPT play to their strengths.** Claude handles thinking, planning and judgment; GPT takes on coding, backend work and execution, keeping day-to-day work cost-effective.
- **Corrections recorded for later work.** Your corrections, preferences and past mistakes go into role cards and rule files that Claude and GPT read when recovering project context.

## How it works

<a href="docs/images/how-it-works.svg"><img src="docs/images/how-it-works.svg" alt="Big Fish, Miss and Dragon share plain-file records; plain programs watch the records and write events and wake advice for the host sessions" width="900"></a>

You (Big Fish) set the direction; Miss designs and accepts; Dragon carries out the agreed work. Everything they say to each other lands in plain files, and small programs watch those files, record events and wake advice, and flag broken rules. Claude and Codex hosts (or an explicitly configured event bridge) perform scheduled wakes and model turns; the board provides local coordination. The [architecture guide](docs/ARCHITECTURE.md) has six detailed diagrams: channels, a question's life, daily cadence, authority and the wake loop.

<a href="docs/images/wake-loop.svg"><img src="docs/images/wake-loop.svg" alt="One wake: events, idle GPUs, orders from Miss, open tasks; sleep only when everything left is waiting" width="900"></a>

## Design principles

Your time is the scarcest thing here (see the full [Design Philosophy & Dashboard Architecture](docs/DESIGN_PHILOSOPHY.md)), so:

1. **Human-facing board, extensible multi-agent backend.** Flexibly pair multiple agent identities (such as Claude, Gemini, and GPT) underneath; keep internal machine IDs (`T###`) out of the visible UI.
2. **What needs you sits at the top; details expand on demand.** Compact sticky notes with collapsible `Details` panels give full project context, rationale, steps, and options without extra chat turns.
3. **Reports separate Draft from Approved.** Unreviewed AI output stays tagged `Draft`; only human-approved reusable reports graduate to the canonical Result Tree, maintained on a weekly consolidation cycle alongside `Main Projects`.
4. **Automated compute queue replenishment with a human approval gate.** The configurable runway threshold (default 24h) is a trigger for agents to derive missing experiments from active directions, write and verify code, and stage deep candidate queues—while every experiment's setup still requires explicit human approval before running.
5. **Recurring mistakes are fixed with programs.**

## Pitfalls we hit

**GPT asks you dozens of questions a day?**
The worst day had 47, mostly small stuff. Now her questions go to Miss first, who settles most of them on the spot; only the ones that truly need you reach you.

**Rented GPUs, half unused?**
One 24-hour rental spent only 53% of the time computing. Now the work is prepared and test-run before the rental starts.

**Cards idle, AI asleep?**
Dragon used to handle one thing and go back to sleep. Now every wake goes through all open work, and it sleeps only when nothing is left.

**The backend stopped overnight and nobody noticed?**
One badly formatted record made the night watch stall for 9.5 hours. Now the record-writing entry validates the required format before saving.

<img src="docs/images/mistake-to-program.svg" alt="Repeated mistakes become executable safeguards" width="900">

<details><summary>For developers: commands and layout</summary>

The two agents read messages, move tasks, ask questions and log patrols through `python scripts/agent.py`; you never need to type a command. Smaller workflow behaviours are listed in [workflow notes](docs/workflow-notes.md). [Full command syntax](docs/agent-commands.md) · [Role contract](protocol/roles.md) · [Wake contract](protocol/heartbeat.md) · [Optional GPU dispatcher](docs/optional-gpu-dispatcher.md)

```text
board/       Web app, persisted state and notebook interface
scripts/     Command tools, setup, patrol and release helpers
protocol/    Roles, lifecycle, decisions and wake contracts
personas/    Role cards for Miss and Dragon
templates/   Task and report starting points
docs/        Architecture, screenshots and deployment guides
assets/      Artwork metadata and third-party notices
data/        Local project records created at first run
```

</details>

## License and acknowledgements

Code, original SVGs, and bundled original character PNG artwork use [MIT](LICENSE) (see [artwork notes](assets/README.md)). Xiaolai uses the SIL Open Font License; its notice is bundled with the font. [Third-party notices](docs/third-party-notices.md) records the bundled materials.

The character pictures are AI-generated fan art. The looks of Miss, Dragon and Big Fish follow the AI-girl designs by ZipZipPipe on Bilibili; the whale girl began as an original character by 上善无形.
