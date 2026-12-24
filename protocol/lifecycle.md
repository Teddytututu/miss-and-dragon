# Task lifecycle and visible patrols

[简体中文](lifecycle.zh-CN.md)

The lead is the first of Claude, GPT and Gemini who is on the board and installed; the others are executors, and an assistant who is alone is both. Persona styling preserves these responsibilities. Task status changes go through `scripts/task_flow.py`. Daily recurring captions are the sole manual exception.

```
new (lead) → queued → running ⇄ blocked → delivered → accepted (lead, archived)
                         ↑                 ↘ rejected (lead) ↗
                any active state → stopped (lead, archived)
```

| Action | Role | Required fields | Result |
| --- | --- | --- | --- |
| new | Lead | title, when, goal; optional owner, node | Take the next number, write the task file and register the start condition |
| start | Executor | status starting X/N | Start from queued, blocked or rejected; node becomes doing |
| progress | Executor | status starting X/N | Update running task; 0 ≤ X ≤ N, N > 0 |
| block | Either | wait: waiting for WHO to DO WHAT | Record dependency and continue independent work |
| deliver | Executor | evidence | An existing file; one from the working folder is copied to the board. A running, blocked or rejected task becomes review-ready |
| reject | Lead | reason | Return delivered task with concrete acceptance criteria |
| accept | Lead | summary; optional node-summary | Archive delivered task and refresh result tree |
| stop | Lead | reason; optional node-summary | Archive active task and refresh result tree |

The lead can perform execution transitions too. Lead-only actions reject everybody else. Scripts run in a trusted local workspace: `--by` records the acting role and checks workflow authority; the operating system supplies account authentication and file access.

## Commands and task specification

`new` without a number takes the next free one and writes the task file from `--goal`, which says what to do and what counts as done; the result names the number. For larger work, reserve a number with `scripts/task_number.py`, write `data/tasks/T001-example.md` yourself with goal, rationale, start condition, applicable result-tree node, required work, acceptance criteria and constraints, and register it by that number. `--data-dir` defaults to `data/`; evidence is relative to that directory or to the working folder. A node title must uniquely identify an existing node.

```sh
python scripts/task_flow.py new --by Claude --title "Compare methods" --when "Inputs ready" --goal "All six cases compared, a number for each" --node "Comparison"
python scripts/task_flow.py start T001 --by GPT --status "0/6 · 约 18:00"
python scripts/task_flow.py progress T001 --by GPT --status "3/6 · 约 18:00"
python scripts/task_flow.py block T001 --by GPT --wait "waiting for researcher to review inputs"
python scripts/task_flow.py deliver T001 --by GPT --evidence attachments/T001/evidence.md
python scripts/task_flow.py accept T001 --by Claude --summary "Six cases reviewed" --node-summary "Comparison ready"
python scripts/flow_check.py --owner GPT --json
python scripts/patrol_log.py GPT "Reviewed events and updated comparison" --every 30
```

Transitions append `attachments/task-flow.jsonl` and the task history. Changed board rows retain the four existing fields and add an ISO update time. Shared storage retains original bytes. Accept/stop move rows into `tasks/archive.md` and remove active task/run projections. A node becomes done when all attached tasks are archived. The lead records scientific conclusions in `findings.md` within two days of closure and attaches result cards to the node's `results`.

Tasks declaring `Execution spec: experiment-design/E001-example.md` (or `执行规格：实验设计/E001-example.md`) require `attachments/T001/experiment-record.md` before delivery. Replace `T001` with the task ID; the record must contain all nine numbered level-two headings, `## 1. ` through `## 9. `.

## Deadlines

| Condition | Owner | Action |
| --- | --- | --- |
| Delivered for over 2 hours | Lead | Accept or reject |
| Blocked for over 2 hours | Lead | Decide or request a specific user action |
| Running update older than 3 hours | Executor | Update progress or record dependency |
| Rejected for over 2 hours | Executor | Revise and redeliver |
| Empty execution queue | Lead | Queue resource work and work using no compute slot |
| Board/result tree mismatch | Lead | Reconcile task state and node conclusion |

A blocked condition may include `until MM-DD`; a valid future date defers its deadline. `flow_check.py` reads the board, archive, tree, findings and patrols, returning stable issue codes with owner, task and action.

## Every wake

GPT handles `attachments/night-watch/events.json`, runs its flow check, starts eligible work within resource limits and records its patrol. Claude checks its own flow issues, exchange, user discussion and resource observations, then reviews, decides and queues work. Both record actual work through `patrol_log.py ROLE NOTE --every MINUTES`.

The top of “正在做” shows both roles' last patrol, next patrol, note and issue count. A patrol becomes overdue fifteen minutes after its next time. Actual wake scheduling belongs to the existing provider session.

## Decisions while work continues

During an accepted task, route routine decisions to the lead through the exchange, with two options and a recommendation. Continue independent authorized work. After thirty minutes, apply a recorded recommendation to reversible work within existing authorization and resource limits. Login, license consent, credentials, payment, external sending/publication, original-data deletion and personal choices follow the user's applicable approval policy. Put specific user-operated actions in the discussion.

Use a dated heading with an explicit offset and task ID; lead replies use the same task ID:

```md
### 2030-01-01T10:00:00+00:00 · GPT → Claude · T001
Please decide: A or B. Recommend A because it reuses the inputs.

### 2030-01-01T10:10:00+00:00 · Claude → GPT · T001
Use A.
```

Daily files live in `data/exchange/YYYY-MM-DD.md`; `exchange.md` remains supported. The watcher observes and queues events. The assistant evaluates authorization and performs actions.

The lead can request the mechanical all-archived tree repair with `python scripts/flow_check.py --fix-tree --by Claude`.

## Progress forecasts / 进度预计

Start with `X/N · 约 HH:MM` or `X/N · 估不了：specific reason`. Forecasts use this computer's own clock; `约 明天 HH:MM` and `约 MM-DD HH:MM` express later dates. Progress without an explicit “约” uses this counter's recorded speed over the last twelve hours. A counter reset starts a new phase. Speed-based forecasts replace an estimation-exception prefix while keeping the explanation.

Flow checks report `eta_missing`, `eta_overdue` after thirty minutes, `counter_complete`, and `eta_invalid` for malformed dates. Completing a phase calls for delivery or a new phase counter. The compact UI allows sixteen Unicode code points and prefers an explicit status clock over a placeholder timing condition. Authenticated roles, evidence paths, archives, worker identities and review transitions retain the lifecycle rules above.
