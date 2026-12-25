# Miss & Dragon

一块看板，几位 AI，一起干活。像 GALGAME 一样推进你的研究！

[![MIT](docs/badges/license.svg)](LICENSE) ![Python 3.11+](docs/badges/python.svg)

<img src="docs/images/cast.zh-CN.svg" alt="登场人物：大肥鱼就是你，定方向、点头、拍板；大小姐 Claude 接活、派活、验收；龙娘 GPT 动手、搭建、交活；小猫 Gemini 查资料、挑毛病、接班" width="900">

[English](README.md) · [安装说明](docs/install-with-agent.zh-CN.md) · [在手机上用](docs/phone.zh-CN.md) · [设计理念](docs/DESIGN_PHILOSOPHY.zh-CN.md) · [架构说明](docs/ARCHITECTURE.zh-CN.md)

<!-- 介绍片的位置：发布以后把“视频地址”换成链接，再去掉这一行和下面那个箭头。
[![Miss & Dragon：一块看板，几位 AI，一起干活](docs/images/film.zh-CN.jpg)](视频地址)
-->

Claude 开一个窗口，GPT 开一个窗口，中间传话的，是你自己。Miss & Dragon 是跑在你自己电脑上的一块看板，把 Claude、GPT、Gemini 请到同一张桌子上：想做什么，在讨论室里说一句，他们分工、动手、互相验收，要紧的事停下来等你点头。三位里有任意一位就能用。

<img src="docs/images/screen-pink-top.zh-CN.png" alt="看板的样子：左边是要你定的事、在跑的活和新报告，右边是讨论室，龙娘停下来等你放行一处改动" width="900">

<sub>图里的“听懂猫叫”是虚构的样板项目。整页看：[粉色](docs/images/screen-pink.zh-CN.png) · [蓝色](docs/images/screen-blue.zh-CN.png)</sub>

## 装起来

把这两行发给 Codex、Claude Code 或者 Antigravity：

```text
帮我安装 Miss & Dragon，按这份说明做：
https://github.com/Teddytututu/miss-and-dragon/blob/main/docs/install-with-agent.zh-CN.md
```

装好以后它会告诉你网址，再问你想做什么、想得到什么、怎么称呼你。打开看板，在讨论室里说第一句话就行。

- **想先看看**，就发 `按上面那份说明，先给我开一块样板。` 样板里是一个虚构的项目，三位都在，只能看，不会动手，和正式的项目分开放。
- **要准备的**：Python 3.11 以上，还有至少一位助手的命令行，装好、登录过（见[几位助手](#几位助手)）。用的是你自己的订阅，看板不要 key。
- **系统**：Windows 11 上逐条试过。macOS 和 Linux 用同一套代码，还没有逐条试。

## 能做什么

<img src="docs/images/one-line.zh-CN.svg" alt="一句话之后：你说一句，大小姐接住，龙娘动手，换一位验收，不合格就退回去重做，结果挂上结果树，要你定的排在最上面" width="900">

**说一句，马上有人动手。** 在讨论室里说想做什么就行。点开头像，看了什么、改了哪里，一步一步都看得见。

**要紧的改动，先停下来问你。** 改文件、跑命令之前弹出一张卡，写着要改哪几行，点“放行”或“不行”。方向不对，随时叫停。问到什么程度，在“设置”里选。

**拿不准，就头脑风暴。** 点输入框下面的“头脑风暴”，说一句，几位各想各的，下一轮再互相挑错。

**派得出去，也收得回来。** 你只跟带头的那位说，活由她派下去。做完换一个人验收，不合格就退回去重做，中间不用你传话。

**要你定的事，排在最上面。** 一件事一张卡：来龙去脉、几个选项、推荐哪一个。点一下，活就接着往下走。

**结果都挂在一棵树上。** 哪条路走通了，哪条走不通，一眼就看明白。报告收成一本目录，点一下就开；上课、作业、开会，也排在同一份安排里。

**你不在，活也不停。** 在“设置”里打开“我不在也接着干”，一件做完，带头的那位自己接下一件；她的额度用完了，换另一位顶上。这个开关默认关着，要你放行的步骤会一直等你。

**纠正过的话，不白说。** 你纠正过的会记成规矩，几位以后都照着来。同一个错再犯，就写成检查，下次发言之前直接拦下来。

**人在外面也一样。** 手机上打开同一块看板，说句话，家里的电脑就接着干。入口默认关着，打开的办法在[手机说明](docs/phone.zh-CN.md)里。

<img src="docs/images/phone.zh-CN.png" alt="手机上的讨论室：你说了一句，大小姐接了，龙娘在等你放行" width="300">

**还是一本手账。** 粉色、蓝色、夜间三种样子，中文英文随时换。每个人有 32 种心情，也能当贴纸发。

## 几位助手

| | 装哪个 | 在终端里登录 |
| --- | --- | --- |
| 大小姐 Claude | [Claude Code](https://code.claude.com/docs/en/quickstart)（`claude`） | `claude auth login` |
| 龙娘 GPT | [Codex CLI](https://developers.openai.com/codex/cli)（`codex`） | `codex login` |
| 小猫 Gemini | [Antigravity CLI](https://antigravity.google/docs/getting-started?tab=cli)（`agy`） | `agy login` |

装了哪几位，看板上就有哪几位，没装的连头像和贴纸都不出现。以后多装一位，她自己会来；想请谁先歇着，在“设置”的“谁在这块看板上”里关掉。

带头的是表里排在最前面、也在看板上的那一位。只有一位时，她自己做、自己验收；头脑风暴里的互相挑错，还有换人验收，要有两位以上。

## 放心用

- 看板只开在这台电脑上（`127.0.0.1`），所有记录都是 `data/` 里的普通文件。
- 只有这台电脑能叫助手动手。手机入口默认关着，打开以后还有第二个开关，管手机上能不能叫动他们。
- 默认每一步改动都先问你。看板不会替你加跳过权限的参数。
- 助手在你指定的文件夹里干活，默认就是装看板的那个文件夹，在“设置”里能换。
- 你说的话，还有他们读到的文件，会发给对应的那一家，和你直接用他们的命令行时一样。

## 设计原则

你的时间最贵（完整版见[项目架构与设计理念](docs/DESIGN_PHILOSOPHY.zh-CN.md)），所以：

1. **看板给人看，后面坐着谁都行。** Claude、GPT、Gemini 有哪位用哪位。给机器用的编号（如 `T###`）不出现在页面上。
2. **要你做的事放最上面，细节点开再看。** 便利贴只写一句话，点“详情”才展开背景、原因、做法和参考。
3. **报告分草稿和已验收。** AI 写的先标草稿，验收过的才挂上结果树，每周和“主要项目”一起整理一遍。
4. **显卡不空着，但先过你的眼。** 排队的活快用完时，助手提前把下一批写好、试好；实验的设置由你看过，才放上去跑。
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

## 给开发者

讨论室直接启动 `claude`、`codex`、`agy` 三个命令行，把它们的每一步读回来画在页面上，要放行的停下来等。网页后端只用 Python 标准库，页面是原生 JavaScript。助手自己记任务、提问、交活，走的是 `python scripts/agent.py` 这一个入口，你不需要敲命令。

[架构说明](docs/ARCHITECTURE.zh-CN.md) · [完整命令](docs/agent-commands.md) · [角色约定](protocol/roles.md) · [给桌面会话排巡检](docs/agent-schedules.md) · [显卡调度器](docs/optional-gpu-dispatcher.zh-CN.md) · [可选集成](docs/integrations.zh-CN.md) · [更新记录](CHANGELOG.zh-CN.md)

```text
board/       网页应用、讨论室后台、手账界面和图片
scripts/     命令、安装、守夜人和打包工具
protocol/    角色、任务流转、决定和发言的约定
personas/    几位助手的角色卡
templates/   任务与报告模板
tests/       全部测试：python -B scripts/verify.py
docs/        说明、架构图和截图
data/        第一次启动时建的本机项目记录，不进仓库
```

还有一份不用任何模型的完整示例：一个虚构的研究问题，从提问、试跑、退回、改稿走到报告。装好看板以后运行（macOS 和 Linux 用 `.venv/bin/python`）：

```sh
.venv/Scripts/python scripts/demo_research.py --data-dir work/my-study
.venv/Scripts/python -m board start --data-dir work/my-study --port 18780
```

[示例逐步讲解](docs/research-workflow.zh-CN.md) · [手动资料包](docs/manual-packets.zh-CN.md) · [演示导览](docs/portfolio-demo.zh-CN.md) · 两篇代码案例：[共享阅读状态](docs/case-shared-reading.md)、[任务认领](docs/case-task-claims.md)

## 许可与致谢

代码和原创图形采用 [MIT](LICENSE)，随包图片见[图像说明](assets/README.zh-CN.md)。小赖字体采用 SIL Open Font License，字体旁边附有许可原文。讨论室的排队、收尾和重连参考了开源项目 [slopus/happy](https://github.com/slopus/happy)（MIT）。用到的其他材料都记在[第三方声明](docs/third-party-notices.md)里。

人物图片是 AI 生成的二创。大小姐、龙娘、大肥鱼的样子参考 B 站 ZipZipPipe 的 AI 娘设定；鲸鱼娘的原角色出自上善无形。
