# Miss & Dragon

像 GALGAME 一样推进你的研究！

[![MIT](docs/badges/license.svg)](LICENSE) ![Python 3.11+](docs/badges/python.svg)

<img src="docs/images/cast.zh-CN.svg" alt="登场人物：发起人大肥鱼（方向、预算、最终拍板）、主线大小姐（设计、决定、验收）、执行龙娘（执行、搭建、汇报）" width="760">

[English](README.md) · [设计理念](docs/DESIGN_PHILOSOPHY.zh-CN.md) · [架构说明](docs/ARCHITECTURE.zh-CN.md)

## 本地完整示例

看清下一步由谁做、资源何时空出、哪版回答被采用。先跑一份完整虚构研究，沿提问、试跑、退回、改稿、部分采用走到报告和后续任务。

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python scripts/demo_research.py --data-dir work/my-study
.venv/Scripts/python -m board start --data-dir work/my-study --port 18780
```

打开 `http://127.0.0.1:18780`。macOS 和 Linux 使用 `.venv/bin/python`。示例全程本地文件，模型调用为零，后台任务注册为零。

[演示导览与安全重置](docs/portfolio-demo.zh-CN.md) · [逐步操作](docs/research-workflow.zh-CN.md) · [多版本手动研究包](docs/manual-packets.zh-CN.md) · [从 0.4.3 升级](docs/upgrade-0.5.zh-CN.md)

安装依赖后运行 `.venv/Scripts/python scripts/portfolio_demo.py`，即可创建或继续使用带标记的合成演示。导览还包含两篇代码级案例：[共享阅读状态](docs/case-shared-reading.md)和[任务认领](docs/case-task-claims.md)。

## 安装

你需要：Codex 和 Claude 各开一个会话，都要能读写本机文件、能跑终端。Windows 上最省心，Mac 和 Linux 也能跑；电脑上要有 Python 3.11 以上，没有的话 Codex 会帮你装；不需要显卡，跑实验时才用得上。

**1. 发给 Codex（龙娘）：**

```text
帮我安装 Miss & Dragon，按这份说明做：
https://github.com/Teddytututu/miss-and-dragon/blob/main/docs/install-with-agent.zh-CN.md
```

**2. 回答它的几个问题：**

- 你想研究什么，想得到什么成果；
- 希望怎么称呼你（默认“大肥鱼”）；
- GPT 和 Claude 各有几个订阅、什么档位（比如 ChatGPT Plus / Pro，Claude Pro / Max）。巡检多勤快按这个定。

**3. 装好后它会告诉你项目文件夹和本机网址。把下面这句发给 Claude（大小姐），换上那个文件夹：**

```text
加入我的 Miss & Dragon 项目，项目文件夹是：<Codex 告诉你的文件夹>
按这份说明的第 3 节做：
https://github.com/Teddytututu/miss-and-dragon/blob/main/docs/install-with-agent.zh-CN.md
```

Claude 加进来以后，两边就开始对话了。

想先看看再装？发给 Codex：`按上面那份文件，先给我开一个演示项目。` 演示项目和正式项目的数据分开放。

## 界面

一个虚构学生的研究日常：要做的事、今天的安排、研究问题和结果树，右边是大小姐和龙娘在讨论室里的对话。粉色手账和蓝色工作台两套主题用同一份数据。

<img src="https://raw.githubusercontent.com/Teddytututu/miss-and-dragon/main/docs/images/screen-pink-top.zh-CN.png" alt="粉色手账主题：需要你做的便利贴、今天的安排和左侧导航" width="900">

完整页面：[粉色手账](https://raw.githubusercontent.com/Teddytututu/miss-and-dragon/main/docs/images/screen-pink.zh-CN.png) · [蓝色工作台](https://raw.githubusercontent.com/Teddytututu/miss-and-dragon/main/docs/images/screen-blue.zh-CN.png)

## 为什么选 Miss & Dragon

- **人在环中，任务持续推进。** 你把握方向和关键选择，AI 接着做已经约定好的工作，把真正需要你决定的事情集中带回来。
- **一块任务板，多条线一起推进。** 给各个 AI 分清工作，用清楚的进度、结果和下一步，同时跟上几个项目。
- **工作、学习和个人事务，一个入口。** 消息、安排、学习资料和项目文件放在同一张桌面，分类清楚，归档也方便找。
- **程序整理下一步所需的上下文。** 相关消息、任务和文件由程序打包，供 AI 集中读取。
- **像玩 GALGAME 一样推进学习和工作。** 和角色对话、做出选择，看学习目标、完成的任务和新结果推动故事向前。
- **让 Claude 和 GPT 各展所长。** Claude 负责思考、规划和判断，GPT 承担代码、后端和具体执行，以更经济的方式把日常工作做完。
- **把纠正留给后续工作。** 你纠正过的说法、定下的偏好、踩过的坑会记进角色卡和规则文件，Claude 和 GPT 恢复项目上下文时读取这些记录。

## 怎样协作

<a href="docs/images/how-it-works.zh-CN.svg"><img src="docs/images/how-it-works.zh-CN.svg" alt="大肥鱼、大小姐、龙娘共用文件记录；普通程序看着记录并叫醒龙娘" width="900"></a>

你（大肥鱼）定方向，大小姐设计和验收，龙娘做约定好的事。她们之间说的每句话都落在普通文件里，几个不用模型的小程序看着这些文件：把变化变成事件、叫醒对的会话、发现规矩被破坏就报出来。[架构说明](docs/ARCHITECTURE.zh-CN.md)里有六张细图：通道、一个问题的一生、每日节奏、决定权和醒来循环。

<a href="docs/images/wake-loop.zh-CN.svg"><img src="docs/images/wake-loop.zh-CN.svg" alt="一轮醒来：事件、空卡、大小姐的指令、开着的任务，只剩等待才休息" width="900"></a>

## 设计原则

你的时间最贵（完整版见[项目架构与设计理念](docs/DESIGN_PHILOSOPHY.zh-CN.md)），所以：

1. **看板层面向人，后端灵活支持多智能体。** 支持灵活接入 Claude、Gemini、GPT 等多种智能体身份；面向机器定位的内部编号（如 `T###`）一律不出现在可见界面上。
2. **要你做的事放最上面，细节按需折叠展开。** 便利贴表面精简，点「详情」直接看所属项目、背景、原因、做法与决策参考，无需来回问答。
3. **报告严格区分草稿与已验收。** AI 自动生成的未审报告默认标为草稿，经人验收确认的可复用报告才正式挂入结果树，并与「主要项目」一起每周定期整合（Dreaming 式维护）。
4. **自动化补票闭环 + 人工过目闸门。** 可自定义的排票余量阈值（默认 24 小时）是触发智能体自动推导、编程、验证并补齐待审票的信号——正常情况下排票保持充裕，但所有实验设置必须经人亲自过目批准后才放行上卡。
5. **反复出现的错，用程序解决。**

## 踩过的坑

**GPT 一天问几十个问题？**
最多的一天问了 47 次，大半是小事。现在她的问题先交给大小姐，大部分当场拍板，只有真要你定的才轮到你。

**租的卡没用满？**
有次租了 24 小时，真正在算的只有 53%。现在先把活备好、试跑通了再开租。

**卡空着，AI 却睡了？**
以前龙娘处理完一件事就睡。现在醒来先把所有活过一遍，真没事了才睡。

**后台停了一晚上没人知道？**
一条记录格式写错，守夜人读到就卡住，停了 9.5 小时。现在记录写入入口会先校验要求的格式，再保存。

<img src="docs/images/mistake-to-program.zh-CN.svg" alt="六类运行问题对应六条程序规则" width="900">

<details><summary>给开发者：命令与目录</summary>

两个 AI 通过 `python scripts/agent.py` 读消息、流转任务、提问和记巡检，你不需要敲命令。较小的流程功能见[日常流程说明](docs/workflow-notes.zh-CN.md)。 [完整命令](docs/agent-commands.md) · [角色约定](protocol/roles.md) · [醒来流程](protocol/heartbeat.zh-CN.md) · [可选 GPU 调度器](docs/optional-gpu-dispatcher.md)

```text
board/       网页应用、持久化状态和手账界面
scripts/     命令、安装、巡检和打包工具
protocol/    角色、生命周期、决定和醒来约定
personas/    大小姐与龙娘的角色卡
templates/   任务与报告模板
docs/        架构图、截图和部署说明
assets/      图像元数据与第三方说明
data/        首次启动创建的本地项目记录
```

</details>

## 许可与致谢

代码、原创 SVG 与随包原创角色 PNG 图像均采用 [MIT](LICENSE)（详见[图像说明](assets/README.md)）。小赖字体采用 SIL Open Font License，字体随附许可原文。[第三方声明](docs/third-party-notices.md)记录随附材料。

人物图片是 AI 生成的二创。大小姐、龙娘、大肥鱼的样子参考 B 站 ZipZipPipe 的 AI 娘设定；鲸鱼娘的原角色出自上善无形。
