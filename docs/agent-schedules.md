# Agent patrol scheduling / 助手巡检

Optional. The discussion room starts the assistants by itself; see [After you say one line](ARCHITECTURE.md#after-you-say-one-line). This page is for a Codex or Claude desktop session that should also look at the board at set times.

可选。讨论室自己会叫动助手，见[说一句之后](ARCHITECTURE.zh-CN.md#说一句之后)。这一页写给想让 Codex 或 Claude 的桌面会话也定时来看看的人。

<img src="images/how-it-works.svg" alt="Big Fish, Miss and Dragon share plain-file records; ordinary programs watch the records and wake the desktop sessions" width="900">

One wake goes through everything that is open before it rests. 醒来一次，先把开着的活都过一遍，再休息。

<img src="images/wake-loop.svg" alt="One wake: events, idle GPUs, orders from Miss, open tasks; rest only when everything left is waiting" width="900">

The board recommends when each assistant should return. The assistant applies that time through its host's scheduling tools. Provider automations and system startup entries require their own setup.

## Record a patrol

For automatic quota reporting, use `python scripts/patrol.py GPT --auto` or the Claude equivalent. The command prefers fresh host observations and otherwise records the configured quota band and estimated reset time. See [provider bridge](provider-bridge.md). A desktop session needs a native goal or scheduled task of its own app and an opening message in the room; `python scripts/onboarding.py status GPT` lists what is left. The pictures come [with the board](assets.md).

自动上报额度使用 `python scripts/patrol.py GPT --auto` 或 Claude 对应命令。命令优先采用最新的宿主观测，缺少观测时记录配置档位和重置时间估计，详见[原生接入](provider-bridge.md)。桌面会话要在自己的应用里建一个原生目标或定时任务，再在讨论室里说一句开工；`python scripts/onboarding.py status GPT` 会列出还差什么。角色图[随看板自带](assets.md)。

```sh
python scripts/patrol.py Claude --tier plenty --reset-hours 12 --before 0.70 --after 0.69
python scripts/patrol.py GPT --remaining 0.40 --reset-hours 8 --before 0.41 --after 0.40
python -m board schedule
```

`--remaining` is for an observed exact ratio. Otherwise choose a quota band: `plenty=0.70`, `normal=0.40`, `tight=0.15`, `low=0.03`. Report the actual estimated reset horizon. The output files are `data/attachments/agents.json` and `data/attachments/schedule.json`. A browser quota selector records a band, rather than a provider measurement.

## Claude Code

In a Claude Code session, create the initial session task with:

```text
/loop 1h Read docs/patrol.md, do one authorized patrol, report quota, read data/attachments/schedule.json and apply Claude's next wake through the available scheduling tools. Keep unchanged healthy states quiet.
```

After each patrol, use the session's scheduling tools to replace the previous task at the suggested next time. Choose a one-time scheduled wake when the exact minute matters; fixed recurring intervals can be rounded by the provider. A sleeping low-quota assistant cancels routine patrols and resumes when the user returns or an installed event integration forwards a mention or review event. The board updates the wake advice on a mention; forwarding that event to an assistant uses the installation's explicitly configured integration.

For scheduling independent of an open session, use the provider's local Desktop scheduled task with this project directory and the same prompt. Keep the local computer available for tasks that read this project's data.

## Codex desktop

In the project's existing Codex chat, say:

```text
Create a recurring follow-up in this chat, initially every hour. Read docs/patrol.md, continue only authorized project work, report quota with scripts/patrol.py GPT, read data/attachments/schedule.json and adapt the next wake. Keep unchanged healthy states quiet. Notify on a meaningful result, failure or required user action.
```

The assistant discovers and uses the available `automation_update` tool with `mode=create`, `kind=heartbeat`, a project-specific name and the prompt above. Keep the returned automation ID in the local deployment record. On later runs use `mode=update` with that ID and the next suggested interval; use the tool's current schema for scheduling fields. When the row is paused, use the provider's pause or delete operation for routine patrols, then recreate it when the user or a configured event integration resumes work. Command-line sessions can prepare the prompt and scripts; scheduled task management uses the supported desktop interface.

## Per-patrol prompt

Read the project state and current task. Check the assistant's remaining quota before and after this patrol. Use actual values when available and a labelled band otherwise. Record the report, read the new schedule and adapt the provider task. With quota below 0.1, do only mentioned work or delivery acceptance, and assign transferable tasks to the eligible assistant with the larger capacity score. Keep meaningful decisions and recovery state in the project data.

Provider references: [OpenAI scheduled tasks](https://learn.chatgpt.com/docs/automations), [Claude Code scheduled tasks](https://code.claude.com/docs/en/scheduled-tasks).
