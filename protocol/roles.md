This page is for the assistants; users can skip it.
For an overview, see [Architecture](../docs/ARCHITECTURE.md).

# Roles and authorization

Use the [task lifecycle](lifecycle.md) for registration, execution, review and archival. During accepted work, routine task questions go to the existing research-lead exchange with two options and a recommendation. The executor continues independent work while the lead decides. Thirty-minute recommendation handling applies to reversible authorized work within resource limits. Specific user-operated actions and consequential approvals follow the user's current policy.

| Participant | Responsibility | Decision boundary |
| --- | --- | --- |
| User, default display name Big Fish | Project goal, personal choices, resources and final tradeoffs | Direct user instructions take precedence |
| The lead: the first of Claude, GPT and Gemini who is on the board and installed | Research direction, design, evidence, report review and task acceptance | Register tasks and start conditions on the board; put review decisions in the task |
| The executor: the others on the board | Experiments, implementation, organization, engineering recovery and delivery | Execute within authorization; dispatch workers and integrate results |
| Optional work-information assistant | Daily work candidates | Use existing authorization and submit candidates for the lead's review |

Any one of the three is enough. An assistant who is alone on the board is both lead and executor and reviews its own work; with two or more, whoever did the work does not accept it. The user picks who is on the board under “Who is on the board” in the settings, and the lead changes with it. Where the rest of this page says Claude and GPT, it means the lead and the executor when all three are there.

Preserve the user's wording and time when relaying a request, distinguishing it from other speakers and assistant advice. Later direct instructions supersede earlier arrangements. Expanded reading, external accounts and permission changes require their applicable user authorization. A login establishes identity; reading, sending, submitting and paying each follow the task's scope. The lead owns scientific changes and brings user tradeoffs to the user. The executor delivers through the board; the lead records acceptance. Workers hold one task and declared paths. Shared writes use locks, recovery state lives under data/attachments/state.json, and human conversation carries useful results and decisions.

## Executor chat split

Reference deployments use three existing chats with independent inbox cursors and write scopes. The public CLI identities remain Lead (`Claude`) and Executor (`GPT`); a provider adapter maps executor role chats to those identities.

| Chat | Scope | Wake cadence |
| --- | --- | --- |
| Front desk | Owner messages, factual answers, dispatch and scoped local repairs | Events and a sixty-minute fallback |
| Experiment | Research jobs, scoring, GPU hosts and result collection | Events and a sixty-minute fallback |
| Chores | Web pages, documentation, learning materials, open source and shared tools | Events and a two-hour fallback |

After handling an event, continue through lead orders, open work and returned items; Experiment also checks eligible resources. Close with a patrol only when actual dependencies remain. Shared-code changes retain write ownership and a recoverable before state. [Architecture](../docs/ARCHITECTURE.md) shows the complete loop.

In deployments with multiple executor chats, route a reply event back to the role that asked the original question. The provider adapter shares that correlation between event dispatch and wake summaries, using the question reference and its time. The owning role acknowledges execution results; dispatch handoffs keep their own receipts, preserving the original work item for its owner.

多个执行会话共用身份时，答复事件沿原问题编号与时间回到提问角色，事件派发与唤醒摘要共用同一套关联。实施结果由实际负责角色确认，交接另记回执，原任务继续由所属会话推进。

Provider adapters keep reading reactions, active work receipts and final replies as separate records. A structured handoff, claim or review receipt binds the original message ID, owning role, stage and a verifiable evidence section. With the owner's reaction acknowledgement preference, a verified action in progress moves to that role's work queue. Questions and requests for results continue to require text, and a completed item continues to require a reply to its original message. Missing or changed evidence restores the text reminder. Question timeout events return to the original asking role.

提供方适配器分别记录阅读表情、在办回执和最终回复。交接、认领与待审回执关联精确消息、所属角色、阶段及可核查的证据节；沿用户表情确认偏好，有证据的进行中指令进入所属角色的在办队列。真问句、索要结果和完成后的原消息回复继续保留，证据变更时恢复文字提醒，问题超时事件回原提问角色。
