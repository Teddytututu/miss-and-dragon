# 问题、决定和成果放在一起

[English](ARCHITECTURE.md) · [项目介绍](../README.zh-CN.md)

在讨论室里说出想弄清什么、想要什么成果就行。Claude、GPT、Gemini 有哪几位在，就由哪几位来：排在最前面的一位带头，规划和审核，其余的动手，运行实验并交回文件。只有一位时，它两样都做。你决定方向、预算和各自使用的模型。下面的图画的是 Claude 和 GPT 搭档时的样子。

看板把对话、任务、研究发现和报告放在一起。每一步都有对应文件，下次打开会话时可以沿同一份项目记录继续。

## 说一句之后

你在讨论室里说一句，看板就在后台启动那位助手的命令行（`claude`、`codex` 或 `agy`），把话交过去，再把它的每一步读回来画在页面上。没点名的归带头的那位。

- 一位助手同一时间只做一件事，后来的话排在后面，接进同一段对话。
- 碰到要你点头的步骤，命令行停着等。你点“放行”或“不行”，它才往下走。
- 带头的把活转给别人，那边做完的结果先回到它手里：合格就验收，不合格退回去重做，最后由它给你一句结果。
- 它报错没答成，例如额度用完了，同一条消息换下一位接。
- 打开“我不在也接着干”以后，一段普通程序每十分钟看一次进度。有活跑完了、停住了，或者没人在做，就告诉带头的那位一声。这段程序不调用模型。

对话存在各家命令行自己的会话里，看板只记会话编号，重启以后能接着说。

## 谁做什么

![你定方向，Claude设计和验收，GPT实现，程序保存记录](architecture/01-overview.zh-CN.svg)

你作出关键选择，Claude 设计研究并验收交付，GPT 在约定范围内完成实现。本地程序保存记录、检查任务状态变化并观察进度。

## 对话放在哪里

![讨论室保留共同对话，两条私聊分别连接助手，交流板保存问答和决定](architecture/02-channels.zh-CN.svg)

共同的问题和结果放讨论室。你和两位助手各有独立私聊；交流板保留研究问答和实现选择，让这些决定能跨会话继续使用。

## 问题怎样变成结果

![问题变成具体任务，GPT交付成果，Claude审阅后收进结果树](architecture/03-question.zh-CN.svg)

你可以在讨论室提问，也可以直接在 Claude 或 GPT 的窗口里说。讨论室里点名后，调度器建议在 20 分钟内巡检。需要显卡的作业，GPT 交给可选的调度器排进空卡；守夜人按 10 分钟间隔检查并记录已完成的作业，配置好的宿主接入负责叫醒 GPT 交付。

Claude 把问题写成有交付物的任务，GPT 完成后交回文件。Claude 审阅结果：需要修改的退回 GPT，通过的研究发现收入结果树。

## 桌面会话由谁叫醒

讨论室自己会叫人，用不着这一节。想让 Codex 或 Claude 的桌面会话也定时来看看、接着做长活时，用的是下面这一套。

![程序观察进度，调度器给出巡检建议，会话宿主叫醒助手执行](architecture/04-cadence.zh-CN.svg)

守夜人是每 10 分钟看一次任务和显卡的后台小程序，有变化就写事件；它不调用模型。额度调度器计算助手何时回来，助手通过所在应用的调度工具落实。可选事件桥把变化送到对应会话。

## 谁来做决定

![你授权重要行动，Claude决定研究安排，GPT选择范围内的实现方法](architecture/05-authority.zh-CN.svg)

Claude 负责研究设计和验收。GPT 将常规问题交给 Claude，等待期间继续其他已授权工作。账号操作、花费和对外承诺按你当前的授权处理，各会话的模型及模型变更由你选择。

## 醒来后做什么

![助手读取事件和任务，继续当前能做的事，最后登记下次巡检](architecture/06-wake-loop.zh-CN.svg)

助手先读消息、事件和开着的任务，接着完成自己范围内能做的工作。采用多会话分工时，实验会话管作业，前台管消息，杂活管界面和文档。收尾巡检写完成了什么、下一件做什么、具体在等谁。

<details>
<summary>给开发者：看板背后的文件</summary>

| 部分 | 实现位置 |
| --- | --- |
| 讨论室后台：启动命令行、放行、叫停、换人接 | `board/live_agents.py`、`board/turn_queue.py`、`board/live_routes.py` |
| 谁在看板上、谁带头 | `board/roster.py` |
| 你不在时接着干 | `board/night_shift.py` |
| 纠正过的话、发言前的检查 | `board/house_rules.py`、`board/writing.py` |
| 手机入口 | `board/remote.py` |
| 从工作文件夹收进报告 | `board/intake.py` |
| 网页与文件保存 | `board/app.py`、`board/storage.py`、`board/project.py` |
| 任务及允许的状态变化 | `board/lifecycle.py`、`scripts/task_flow.py` |
| 问答和决定 | `board/exchange.py`、`board/agent_tools.py` |
| 讨论室与私聊 | `scripts/post_message.py`、`board/private_notes.py` |
| 进度事件与额度建议 | `scripts/night_watch.py`、`board/scheduler.py` |
| 模型应用的原生调度 | `board/provider_bridge.py` |

网页服务绑定本机回环地址，项目资料和部署凭据保存在本机运行目录。文件修改使用跨进程锁。GPU 调度和远程事件投递通过单独配置的适配器接入。

[助手命令](agent-commands.md) · [醒来约定](../protocol/heartbeat.zh-CN.md) · [GPU 调度](optional-gpu-dispatcher.zh-CN.md) · [事件桥](optional-event-bridge.md)

配套图解网页是 `docs/architecture/index.zh-CN.html`，通过本机静态服务打开；GitHub 将 HTML 显示为源码，上面的 SVG 图可直接在本文阅读。

</details>
