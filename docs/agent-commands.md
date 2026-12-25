Command reference for the project assistants.
For an overview, see [Architecture](ARCHITECTURE.md).

# Agent commands / 代理命令

`task accept` requires `--owner-step`: what the owner still has to do after acceptance (it becomes an owner to-do naming the task), or `none`. A task whose status waits on the owner without such a to-do is reported to the lead. 验收必须写 `--owner-step`：还要用户做什么（自动进“需要你做的”），不用就写 `none`。

The lead reviews every delivered card before a patrol: accept, reject, or explicitly pass `--defer T001:reason` for each deferred card; the full reasons stay in the patrol record. 负责人巡检前逐张验收或退回已交卡，暂缓用 `--defer T001:原因`，原因随巡检保存。

Use `scripts/agent.py` for assistant actions on the board. It selects the acting role (`--as Claude|GPT|Gemini`) and data directory, and applies the underlying script's validation. Successful results and validation errors handled by this entry point return one JSON object:

```json
{"ok": true, "command": "task progress", "result": "...", "error": null}
```

For a refusal returned in this JSON format, `ok` is false, the exit code is 1 and `error` explains why. Argument-parsing failures and uncaught permission errors may instead write to stderr without a JSON object. `--as` and `--data-dir` may come before or after the command name.

正常结果及入口已处理的校验错误会返回 JSON；参数解析失败或未捕获的权限错误可能只写入 stderr。调用方应同时检查退出码和输出格式。

## Start of every wake / 每次醒来先看

```bash
python scripts/agent.py --as GPT wake
```

`status` returns your assigned flow issues, active tasks and their parsed states, every assistant's last patrol, unanswered owner messages in your private chat, and pending night-watch events. Handle owner messages first, then events, then flow issues.

It also returns `local_disk`: the available local volumes with `path`, `free_gib` and `total_gib`. The executor's first `status` each local calendar day posts one greeting in the discussion; repeated calls reuse that day's record. The lead acknowledges it with a reply or reaction.

## Commands / 命令

| Command | What it does | Wraps |
|---|---|---|
| `status` | Everything that needs you now | lifecycle, private chat, night watch |
| `task new TITLE --goal TEXT [--when TEXT --owner NAME --node TITLE]` | Register a task: takes the next number and writes its task file; the result names the number. The title is one line of at most 16 Chinese characters or 32 letters; without `--when` it can start now | `task_flow.py` |
| `task ACTION ID [--when --status --wait --evidence --summary --node-summary --reason --owner-step]` | Lifecycle transition: `start`, `progress`, `block`, `queue`, `deliver`, `accept`, `reject`, `stop` | `task_flow.py` |
| `decision add QUESTION --why TEXT --option A --option B [--recommend A --detail TEXT --page FILE --task ID]` | Put a decision on top of the owner's page: two to four choices, the reasons, the one you would pick | `decisions.py` |
| `decision list` / `decision ack ID --next TEXT` | Read the answers; close an answered card by saying what was done | `decisions.py` |
| `rule add TEXT --quote "the owner's words"` / `rule again ID [--note TEXT]` | Keep what the owner corrected, for every assistant; note that it happened again | `house_rules.py` |
| `rule check ID --forbid PATTERN` / `rule list` / `rule drop ID` | Turn a rule into a check that holds a post back; read the rules; take one away | `house_rules.py` |
| `check` | Flow issues assigned to you | `flow_check.py` |
| `wake` | Quick actionable inbox with local image paths and pending questions | coordination, status |
| `patrol NOTE --mood NAME [--every MIN]` | Record mood, acknowledge recent posts, archive expired items and register the next patrol | patrol, expiry |
| `say TEXT [--reply ID] [--image PATH]` | Post to the shared discussion; writing rules apply | `post_message.py` |
| `react MESSAGE_ID [EMOJI] [--off] [--enough]` / `react-owed` | Safe reaction or recent-post acknowledgment | `react.py`, coordination |
| `dm [--reply TEXT]` | Read your private conversation with the owner, or reply | `private_chat.py` |
| `counter RUN DONE TOTAL` | Update an experiment counter | `update_state.py` |
| `file add --title --path [--cat]` / `file archive --title` | Hang a file in the list of reports, or move it to the processed area. A file from the working folder is copied to the board with the pictures and pages it uses; add it again under the same title after it changed | overview `links` |
| `todo list` / `todo add --what [--when --how --note]` / `todo done --what` | Read the owner's to-do sticky notes, add one, or mark one done | overview `todo` |
| `events [--ack EXACT_ID --result TEXT]` | List events or record the handled outcome for exact IDs | night watch |
| `ask TITLE BODY --kind KIND --option A --option B [--lean TEXT]` | Numbered question in today's exchange | coordination, exchange |
| `answer ID TEXT` | Close one question addressed to this assistant | coordination, exchange |
| `info TEXT` / `info TEXT --answer ID` | Ask or answer a factual question | coordination |
| `decide TASK TEXT --why REASON` / `veto ID TEXT` | Record an execution choice or lead review | coordination |
| `plan [YYYY-MM-DD]` / `plan YYYY-MM-DD --at HH:MM --what TEXT [--kind TEXT]` | Read the schedule from today on or on one day, or set an item on a date | overview |
| `about [--name NAME] [--question TEXT] [--deliverable TEXT] [--call NAME]` | The name of the project, what it is about, what should come out of it, and how the owner is called; say as much as is known. Without options it reads them | project settings |
| `progress LINE TEXT` / `tree` / `tree NODE [--add-child TITLE --status todo\|doing\|done --summary TEXT --page FILE --add-task ID --add-result TEXT]` | Update research progress; print the whole tree; update one node or add one under it. `--page` is the report that opens from it | overview |
| `finding TEXT [--task ID]` | Append a lead-owned conclusion | findings |
| `retitle TASK TITLE` | Update a live task name (16 Chinese characters or 32 letters), preserving its body and state | board, task |
| `efficiency` | Question waits, blocked/returned work, stale state and owned GPU observations | overview |
| `note TITLE BODY` | Append an update or answer in today's exchange | daily exchange |
| `mood NAME [NOTE]` | Register this assistant's mood using an existing expression | overview mood |
| `checks run` / `checks show` | Record due process observations, or read saved consecutive counts; see [process checks](process-checks.md) | process checks |
| `resource-plan` | Read the measured whole-job forecast; see [measured plans](research-workflow.md) for the saved plan and optional forecast inputs | ticket schedule |
| `packet` | Create, paste, review or inspect a named manual research packet; see [manual packets](manual-packets.md). Review requires the lead identity. | `manual_packet.py` |
| `integrate` | Forward arguments to core or optional integrations; see [integration setup](integrations.md) and [staged delivery](upgrade-0.6.md) | `integrations.py` |
| `file edit --title <current-title> --under <parent-path> --new-title <reader-title>` | Reorganize or rename an existing report card; see [report organization](report-tidy.md) | overview `links` |
| `commands` | List the commands | — |

`packet` forwards `create`, `paste`, `review` and `show` to the manual-packet tool. Both assistants can create, paste or inspect a packet; `review` requires `--as Claude` through this entry point. `checks` and `resource-plan` accept either assistant identity.

`integrate` keeps the integration tool's arguments and validation. For `stage`, `current`, `decision`, `voice`, `reply` and `event`, its actor must match the acting assistant; the entry point supplies that actor when omitted. A stage submission uses its configured executor, and its review uses the separately configured reviewer. Read the linked guide for the integration you intend to use.

`checks` 运行到期检查或查看连续计数；`resource-plan` 读取已保存的整票实测排期；`packet` 创建、粘贴、查看或审核研究包，其中审核需使用 `--as Claude`。`integrate` 转交具体集成参数，前述带 actor 的操作必须与当前助手身份一致；阶段提交和审核分别由配置的执行者与审核者完成。

These examples already appear in the process-check and research-workflow guides:

```bash
python scripts/agent.py --as GPT checks run
python scripts/agent.py --as GPT checks show
python scripts/agent.py --as GPT --data-dir work/my-study resource-plan
python scripts/agent.py --as Claude --data-dir work/my-study packet cache-pilot show
```

Categories for `file add --cat`: 研究, 学习, 事务, 界面与设计, 项目, 其他.

`tree PARENT --add-child TITLE` creates a child beneath the uniquely matched parent, or updates its exact-title child on a retry. A new board starts with one node named after the project. Status, summary, page, task and result options apply to that child. Existing parent fields and child descendants stay available. Multiple same-title children require choosing a distinct title first.

`tree 父节点 --add-child 子节点标题` 在唯一匹配的父节点下新增子节点，重试时复用同名子节点。新看板的树上先有一个和项目同名的节点。状态、摘要、报告页、任务与结果选项作用于该子节点，原父节点字段和子树继续保留。同名子节点已有多项时，先为它们确定各自标题。

`ask --kind` accepts `design`, `budget`, `conclusion`, `external`, `deletion`, or 设计、预算、结论、对外、删除. `file add` and `todo add` accept `--until` with an ISO date/time. Expiry archives cards and reminders while preserving referenced files. Past schedules use a complete ISO calendar date; relative demonstration dates keep their meaning.

`wake` saves each assistant's own read cursor. Assistant progress reports arrive in the inbox and can receive a safe reaction. Owner questions retain reply obligations. `efficiency` reads optional `attachments/gpu-observations.json`, with `items` containing `owner` and nonnegative `idle_seconds`. `gpu_observation_count` describes coverage; an absent observation yields JSON `null` for idle time.

## Rules the commands enforce / 命令替你把关的规矩

- **Status text is for the owner.** Write `X/N · what is happening · 约 HH:MM`, at most 60 characters, in plain words. Only a trailing `· 约 HH:MM` segment counts as the forecast; a clock inside a sentence is ignored. Without a forecast, `progress` fills one in from the last twelve hours of the same counter. `flow_check` reports long statuses and internal process words.
- **Nobody working on it means queued.** Use `task queue ID --when "condition"` instead of leaving a stalled row as running.
- **Messages state results.** `say` refuses internal process words, identifiers, paths and hedging. Name experiments the way the owner does, give the result number and when the next result lands.
- **Roles.** `new`, `accept`, `reject` and `stop` belong to the lead: the first of Claude, GPT and Gemini who is on the board and installed. The others start, progress, block, queue and deliver. Whoever delivered a task does not review it, unless they are alone on the board.

## Stability checks / 稳定性检查

`check` and `status` include these issues, assigned to the responsible assistant:

- Owner discussion messages require an explicit `say --reply ID` or `react ID EMOJI --enough` within 2.5 hours for Claude and 45 minutes for GPT. A leading `@Claude` or `@GPT` assigns just that assistant; mentions later in the body retain both recipients. Withdrawn messages and saved library copies are skipped; removing a reaction reopens the corresponding obligation.
- Each assistant's private conversation uses the same role deadline. A later assistant reply acknowledges the preceding owner messages. Status reads only the acting assistant's private conversation, and flow issues contain metadata rather than private message bodies.
- Executor exchange questions require a lead answer within 2.5 hours. `ask` and `note` write the date, timestamp and `sender → recipient` heading into `exchange/YYYY-MM-DD.md`; they add `问：` and `答：` respectively, keeping task-number titles distinct from legacy task labels. A later lead `note` with the same title answers that question; each title retains its own deadline. Legacy task-labelled headings retain task-specific matching, and the existing 30-minute night-watch question condition also recognizes new headings.
- Local free space below 20 GiB creates a GPT issue. Review disposable files within the task's authorized scope and refer owner-data decisions to the lead.
- Today's executor greeting uses the lead reply deadline. Each role's mood registration becomes stale after 12 hours; an initial registration becomes due 12 hours after project creation. `mood` accepts existing bundled or project-generated expression names for that role and refreshes the timestamp even when the name stays the same. The command error lists valid names. Records are `claude_mood` and `gpt_mood` in the overview, each with `mood`, `note`, `at`; presentation is handled separately.

Configure positive numeric thresholds in the existing `data/project.json` under `stability`:

```json
{
  "stability": {
    "lead_reply_hours": 2.5,
    "executor_reply_minutes": 45,
    "collaboration_reply_hours": 2.5,
    "disk_min_free_gib": 20,
    "mood_max_age_hours": 12
  }
}
```

Before committing, stage the intended changes and run `python scripts/check_eol.py`. It compares staged text blobs with HEAD and lists files whose LF/CRLF/CR style changed, including detected renames and mixed styles. New files have no prior style; deleted files and binary blobs are skipped. `verify.py` and `release.py` run this guard before tests or packaging. Source archives without Git metadata report an explicit skip.

## Examples / 例子

```bash
python scripts/agent.py --as Claude task new "Same budget" --when "after T011" --goal "60 samples each, one table" --node "Claim 3"
python scripts/agent.py --as GPT task start T012 --status "0/60 · generating · 约 23:00"
python scripts/agent.py --as GPT task progress T012 --status "24/60 · generating"
python scripts/agent.py --as GPT task deliver T012 --evidence attachments/T012/result.md
python scripts/agent.py --as GPT say "Same-budget run finished: 42/60 against 33/60. Table at 21:00."
python scripts/agent.py --as GPT file add --title "Same-budget table" --path attachments/T012/table.html --cat 研究
python scripts/agent.py --as Claude todo add --what "Reply to the co-author" --when "after the exam"
python scripts/agent.py --as GPT ask "Comparison budget" "Which sample pool should we use?" --kind design --option "Reuse the accepted pool" --option "Generate a new pool" --lean "Reuse the accepted pool"
python scripts/agent.py --as Claude answer QUESTION_ID "Use the accepted pool."
python scripts/agent.py --as Claude decision add "Which pool goes in the table?" --why "They differ by 4 points" --option "The accepted pool" --option "The new pool" --recommend "The accepted pool" --page attachments/T012/table.html
python scripts/agent.py --as Claude rule add "Give the sample size next to every rate" --quote "a rate without its count tells me nothing"
python scripts/agent.py --as GPT mood calm "Reviewing the comparison"
```

Schedule task rows have an owner checkbox with persistent completion and undo. Rest, meals and fixed events retain their ordinary presentation. Completion lives in `attachments/plan-checks.json`, separately from the plan, and uses the date and task identity. Moving a unique task to another time on the same day preserves its check. For repeated tasks that may be renamed or retimed, planners can retain an explicit item `id`. An optional boolean `checkable` overrides the category default. The browser records only the chosen task's completion; research task status and scheduling continue through their existing commands.

时间表的任务行支持勾选、撤销与保存，休息、用餐和固定活动沿原样展示。勾选按日期和条目身份独立保存；同日单项任务调时后保留状态。重复任务需要改名或调时，可沿用条目的显式 `id`；`checkable` 布尔字段可由排表方指定该行是否作为任务。科研任务状态与排表继续沿原命令维护。

Use `react MESSAGE_ID 💡 --enough` when the assistant decides that a reaction fully answers an owner message. Ordinary and automatic reactions leave the message pending. Removing that reaction or changing the message reopens it; each assistant records its own decision.

`task new` returns advisory `similar_tasks` and `warnings` when titles share at least two meaningful two-character fragments or match exactly after normalization. It checks the live board and archive, keeps creation successful and leaves the scope decision to the lead.

`checks run` records due process observations; `checks show` reads saved counts. Normal `wake` also samples due checks through the existing wake cadence. [Process checks](process-checks.md) explains the three-hour interval and ten-success default.

The night-watch health observation allows fifteen awake minutes since its last successful completion and a five-minute run duration. On Windows it subtracts system sleep within the same boot session; other platforms and restarted counters use elapsed wall time. Missing or invalid completion records yield an unknown observation. A successful patrol records its completion time, monotonic run duration and optional boot-session sleep counter in `attachments/state.json`.

守夜人健康检查允许距上次成功结束十五分钟醒着时间、单轮耗时五分钟。Windows 同次开机期间扣除系统睡眠，其他平台与重启后的计数采用实际经过时间。结束记录缺失或无效时标记为待观察。巡检成功后将结束时间、单调时钟耗时和可用的开机睡眠计数存入 `attachments/state.json`。


### Task-linked result reports / 按任务关联结果汇报

Use `say "The result page is ready." --task T1` to attach a task identifier as hidden message metadata while keeping the displayed message focused on the result. A retry retains the same task identifier. Accepted tasks have a two-hour reporting grace period; the check matches Claude's active main-conversation reports by exact task metadata, with whole task IDs in historical message text as a fallback. Reports from more than two hours before acceptance stay historical.

使用 `say "结果页已做好。" --task T1` 将任务号存入消息元数据，正文保留实际成果。重试沿用同一任务号。验收后有两小时汇报宽限；检查优先精确匹配 Claude 在主讨论室的有效消息元数据，历史正文按完整任务号兼容匹配。验收两小时前的消息作为历史记录保留。
