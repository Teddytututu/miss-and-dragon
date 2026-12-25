# Let an AI install Miss & Dragon

[简体中文](install-with-agent.zh-CN.md) · [README](../README.md)

This page is for the AI that does the installing. Codex, Claude Code and Antigravity all work, as long as it can read and write local files and use a terminal. The user has sent you the two lines from the README. Follow the four steps below and hand over a working board.

## 0. Before you start

- Install into a new folder. Leave the user's existing projects and files alone.
- Use what the user already said about what they want to do, what should come out of it and what they want to be called. Do not stop and wait for the rest, and do not make it up: install first, ask for everything that is missing in your last message, and fill it in when they answer (see step 3). Until then the project is called “New project” and the user Big Fish.
- If they only want a look, do steps 1 and 2 and go to [Look at the sample first](#look-at-the-sample-first).
- Leave the safety settings at their defaults: only this computer can open the board, phone access is off, every step that matters is asked about, and “Keep going while I am away” is off. The user turns these on, not you. Never add a flag that skips permissions to any assistant.
- The night watch, startup at login, Bilibili emotes and the voice reader are optional and stay uninstalled.
- There is no second window to go to. Once the board runs, the room calls the assistants itself.

## 1. Check the computer

| Needed | How to check | If it is missing |
| --- | --- | --- |
| Python 3.11 or newer | `python --version`; on Windows maybe `py -3 --version` | Use a package manager you are allowed to use, or ask the user to install it from [python.org](https://www.python.org/downloads/) |
| Git | `git --version` | Same; a source ZIP works as well |
| The command line of at least one assistant | See below | Install any one of them |

| Assistant | Command | The user signs in with | How to install |
| --- | --- | --- | --- |
| Miss, Claude | `claude` | `claude auth login` | [Claude Code](https://code.claude.com/docs/en/quickstart) |
| Dragon, GPT | `codex` | `codex login` | [Codex CLI](https://developers.openai.com/codex/cli) |
| The kitten, Gemini | `agy` | `agy login` | [Antigravity CLI](https://antigravity.google/docs/getting-started?tab=cli) |

One is enough. The board shows only those who are installed, and somebody installed later appears by themselves within a minute. A desktop app does not count: it has to be a command that works in a terminal.

This step only looks whether the command is there. The script in step 3 checks who is signed in. Do not check it yourself: from inside an assistant's sandbox the answer is often a false “not signed in”. Each company's tool keeps its own login; the board never reads it.

## 2. Download the board

```sh
git clone --depth 1 https://github.com/Teddytututu/miss-and-dragon.git miss-and-dragon
cd miss-and-dragon
```

`--depth 1` takes only the newest version, about 20 MB. The whole history is 90 MB and the board does not need it. Upgrading works the same.

If the download breaks off, run it again. If it keeps breaking, or there is no Git, download the [ZIP](https://github.com/Teddytututu/miss-and-dragon/archive/refs/heads/main.zip), extract it into a new folder and use that folder as the project root.

If the folder already has a `data/project.json`, the board was installed before: go to [Open it again](#open-it-again).

## 3. Connect the assistants

Put what the user said in place of the example, and leave out whatever they did not say. If they said nothing yet, it is `python scripts/bootstrap.py --language en`.

```sh
python scripts/bootstrap.py "Do cats know their names" --question "Do our cats react to their own names?" --deliverable "One table and a page of conclusions" --user-name "Big Fish" --language en
```

- It creates `.venv` in this folder, installs the one dependency (Pillow), sets up an empty project and starts `http://127.0.0.1:8780` in the background. If the port is taken, add `--port 8781`; it is kept for the next time. Leave out `--language en` for a Chinese board. The script asks no questions on the way.
- When the user answers later, run the same command again with the answers. It fills them in while the board stays open, and the page follows by itself.
- **Run it outside your sandbox.** A board started from inside an assistant's sandbox has no network and cannot reach anybody, so the script stops there and says so. In Codex, request escalated permissions for the same command and let the user approve it.
- At the end it prints the address and a line `Assistants: …` with everyone it found and who leads. For anyone not signed in there is one more line, `Not signed in: …`: ask the user to run that command in a terminal and finish the sign-in themselves. The board can stay open. If it says `No assistant yet`, go back to step 1 and install one. There is no need to run it again.

## 4. Open the board

1. Open `http://127.0.0.1:8780/?lang=en` in the user's browser.
2. Check that `workspace_id` in `/api/project` matches `data/project.json`, and that `listener` in `/api/me` is `127.0.0.1`.
3. Tell the user three things, and ask for whatever is still missing: what they want to do, what should come out of it, what to call them. They can also say it in the room.
   - the address, and who is on the board now;
   - how to begin: say what you want in the room, and someone starts right away. Steps that matter wait for a yes, and Stop works at any time. There is a “User guide” under “Reports & files”;
   - what the settings change: who is on the board, which folder they work in, how much they ask, and whether they keep going while the user is away. For a phone, follow the [phone guide](phone.md).

If the user's code or material is in another folder, mention “Where they work” in the settings.

## Look at the sample first

The sample is a made-up project with all three characters and a full board. It is for looking: nobody acts in it. It is kept apart from a real project.

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m board start --demo --language en --data-dir work/demo-data --port 8781
```

Use `.venv/bin/python` on macOS and Linux. In PowerShell, put `&` before a quoted path. The command stays in the foreground, and the address is `http://127.0.0.1:8781`.

## Open it again

After a restart of the computer, run this in the board's folder:

```sh
python scripts/bootstrap.py
```

The address stays the same as last time. If this board is already running, it is reused. If the port belongs to another project, choose one with `--port`. To stop the board, read the process number in `data/service.json`, make sure that its command line is the board in this folder, and stop that process. `data/server.log` has the startup output.

## Upgrade

1. Copy the whole `data/` folder to a safe place first.
2. If `git status --short` is empty, run `git fetch origin` and `git merge --ff-only origin/main`. Put local changes on a branch of their own before merging. With a ZIP, extract the new version into a new folder and copy `data/` into it.
3. Stop the old board and run `python scripts/bootstrap.py` once more.

The [changelog](../CHANGELOG.md) lists what changed.

## Optional parts

Install these when the user asks.

- **Night watch**: looks at the task and progress files every ten minutes, without a model. `python scripts/bootstrap.py --install-night-watch`; see [night watch](night-watch.md).
- **Startup at login** (Windows): `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-startup.ps1 -Install`; add `-Watchdog` to bring the board back when it goes down.
- **Bilibili emotes**: the user downloads the pictures on their own computer; see [local emotes](local-emotes.md).
- **A desktop session that looks in**: to let a Codex or Claude desktop session check the board at set times, see “Desktop session” in [AGENTS.md](../AGENTS.md).
- **The local time for Claude**: merge `hooks.UserPromptSubmit` from `templates/claude-settings.example.json` into the project's `.claude/settings.json`. Preview it with `python scripts/prompt_time.py --language en`.
