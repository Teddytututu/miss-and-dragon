# Questions, decisions and results stay together

[简体中文](ARCHITECTURE.zh-CN.md) · [Project overview](../README.md)

Say in the room what you want to find out and what should come out of it. Whichever of Claude, GPT and Gemini are there take it on: the first of them leads, plans and reviews, the others implement the agreed tasks, run experiments and return the files. One alone does both. You choose the direction, budget and models. The figures below show Claude and GPT working as a pair.

The board keeps the conversation beside the tasks, findings and reports. Each step has a file behind it, so the next chat can continue from the same project records.

## After you say one line

When you say something in the room, the board starts that assistant's command line (`claude`, `codex` or `agy`) in the background, hands the message over, and reads every step back onto the page. A line that names nobody goes to the lead.

- An assistant does one thing at a time. Whatever you say next waits its turn and joins the same conversation.
- At a step that needs your yes, the command line stops and waits until you press Allow or Refuse.
- When the lead passes work on, the result comes back to the lead first: accepted if it is good, sent back if it is not. Then the lead gives you the outcome in one line.
- If the lead fails to answer, for example because its quota is used up, the next assistant takes the same message.
- With “Keep going while I am away” on, an ordinary program looks at the progress every ten minutes. When something has finished, has stopped, or has nobody working on it, the lead is told. No model is called for this.

The conversations live in each command line's own sessions. The board keeps only the session ids, so a restart picks up where you left off.

## Who does what

![You choose direction, Claude plans and reviews, GPT implements, programs keep records](architecture/01-overview.svg)

You make the consequential choices. Claude designs the work and accepts the delivery. GPT handles implementation within the agreed scope. Small programs save records, check task transitions and observe progress.

## Where conversations go

![Shared discussion, separate private chats, exchange notes and decisions retain different conversations](architecture/02-channels.svg)

Use the discussion room for shared questions and results. Each assistant also has a separate private conversation with you. The exchange keeps research questions, answers and implementation choices together across chats.

## How a question becomes a result

![A question becomes a task, GPT delivers it and Claude reviews the result](architecture/03-question.svg)

You can ask in the discussion room or directly in the Claude or GPT chat window. A room mention prompts a recommendation to patrol within 20 minutes. GPU jobs go to the optional dispatcher. On its 10-minute schedule, the night watch records completed jobs; a configured host integration wakes GPT to deliver.

Claude turns the question into a task with a concrete delivery. GPT works through it and returns the result files. Claude reviews the delivery; requested changes return to GPT, while accepted findings go into the result tree.

## What wakes a desktop session

The room calls the assistants by itself and needs none of this. The set-up below is for a Codex or Claude desktop session that should also look in at set times and carry on longer work.

![Programs observe progress, the scheduler advises a wake, and the host chat performs the work](architecture/04-cadence.svg)

The night watch is a small background program that checks tasks and GPUs every 10 minutes and writes events when something changes; it does not call a model. The quota scheduler recommends when each assistant should return. An assistant applies that recommendation through the scheduling tools available in its chat host. Optional event bridges deliver changes to the appropriate chat.

## Who decides

![You authorize consequential actions, Claude decides research questions, GPT chooses implementation details](architecture/05-authority.svg)

Claude handles research design and review. GPT sends routine questions to Claude and continues other authorized work while waiting. Your current authorization policy governs account actions, spending and external commitments. You choose each chat's model and approve model changes.

## What happens on a wake

![An assistant reads events and tasks, continues available work, then records its next patrol](architecture/06-wake-loop.svg)

The assistant reads messages, events and open tasks, then completes the work available within its role. Experiment chats handle jobs, front desk chats handle messages, and chores chats handle interface and documents when that split is configured. A final patrol records the outcome, next task and concrete dependency.

<details>
<summary>For developers: the files behind the board</summary>

| Part | Implementation |
| --- | --- |
| The engine behind the room: starting the command lines, asking, stopping, handing over | `board/live_agents.py`, `board/turn_queue.py`, `board/live_routes.py` |
| Who is on the board and who leads | `board/roster.py` |
| Keeping going while you are away | `board/night_shift.py` |
| Corrections kept as rules, checks before posting | `board/house_rules.py`, `board/writing.py` |
| Phone access | `board/remote.py` |
| Taking in reports from the working folder | `board/intake.py` |
| Project board and file storage | `board/app.py`, `board/storage.py`, `board/project.py` |
| Tasks and allowed state changes | `board/lifecycle.py`, `scripts/task_flow.py` |
| Questions, answers and decisions | `board/exchange.py`, `board/agent_tools.py` |
| Discussion and private conversations | `scripts/post_message.py`, `board/private_notes.py` |
| Progress events and quota advice | `scripts/night_watch.py`, `board/scheduler.py` |
| Provider-native controls | `board/provider_bridge.py` |

The web service binds to loopback. Local project records and deployment credentials stay in the installation's runtime directory. File updates use process-safe locks. GPU dispatch and remote event delivery use separately configured adapters.

[Agent commands](agent-commands.md) · [Wake contract](../protocol/heartbeat.md) · [GPU dispatcher](optional-gpu-dispatcher.md) · [Event bridge](optional-event-bridge.md)

The HTML diagram companion is `docs/architecture/index.html`; open it through a local static server. GitHub displays HTML as source. The SVG figures above render directly in this page.

</details>
