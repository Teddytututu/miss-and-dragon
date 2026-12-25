# 交给 AI 安装 Miss & Dragon

[English](install-with-agent.md) · [README](../README.zh-CN.md)

这一页写给动手安装的 AI。Codex、Claude Code、Antigravity 都行，要能读写本机文件、能用终端。用户把 README 里那两行发过来以后，照下面四步做完，把能用的看板交到用户手上。

## 0. 先说好的几条

- 装进一个新的文件夹，用户已有的项目和文件不动。
- 用户说过想做什么、想得到什么、希望怎么称呼，就直接用。没说的不要停下来等，也不要替他编：先装好，最后那条消息里一次问清，答了再补（见第 3 步）。在那之前，项目叫“新研究项目”，用户叫“大肥鱼”。
- 用户只想先看看，做完第 1、2 步就跳到[先看样板](#先看样板)。
- 安全设置保持默认：只有这台电脑能打开看板，手机入口关着，助手每个要紧的步骤先问，“我不在也接着干”关着。这些开关由用户自己打开，不要代劳，也不要给任何助手加跳过权限的参数。
- 守夜人、开机自启、B 站表情、朗读都是可选的，默认不装。
- 不需要再去别的窗口通知另一位助手。装好以后，讨论室会自己叫到它们。

## 1. 检查环境

| 要有 | 怎么查 | 没有时 |
| --- | --- | --- |
| Python 3.11 以上 | `python --version`，Windows 上也可能是 `py -3 --version` | 用已经授权的包管理器装，或者请用户从 [python.org](https://www.python.org/downloads/) 装 |
| Git | `git --version` | 同上；也可以下载源代码 ZIP |
| 至少一位助手的命令行 | 见下表 | 装任意一个 |

| 助手 | 命令 | 用户自己登录 | 安装说明 |
| --- | --- | --- | --- |
| 大小姐 Claude | `claude` | `claude auth login` | [Claude Code](https://code.claude.com/docs/en/quickstart) |
| 龙娘 GPT | `codex` | `codex login` | [Codex CLI](https://developers.openai.com/codex/cli) |
| 小猫 Gemini | `agy` | `agy login` | [Antigravity CLI](https://antigravity.google/docs/getting-started?tab=cli) |

有一位就能用，看板上只出现装好的那几位；以后多装一位，一分钟内它会自己出现。桌面 App 不算，要的是终端里敲得出来的那个命令。

这一步只看命令在不在。登录了没有，第 3 步的脚本会替你查：在助手的沙盒里查常常误报“没登录”，不要自己去查。登录信息由各家自己保管，看板不读。

## 2. 下载看板

```sh
git clone --depth 1 https://github.com/Teddytututu/miss-and-dragon.git miss-and-dragon
cd miss-and-dragon
```

`--depth 1` 只拿最新一版，约 20 MB；整份历史有 90 MB，装看板用不上。以后照样能升级。

下到一半断了就再运行一次。总是断，或者没有 Git，就下载 [ZIP](https://github.com/Teddytututu/miss-and-dragon/archive/refs/heads/main.zip)，解压到新文件夹，把那个文件夹当作项目根目录。

这个文件夹里已经有 `data/project.json` 时，说明装过了，跳到[再次打开](#再次打开)。

## 3. 接上助手

把例子换成用户说过的话。没说的参数整个不写，什么都没说就是 `python scripts/bootstrap.py`。

```sh
python scripts/bootstrap.py "猫认不认得名字" --question "家里的猫听不听得懂自己的名字" --deliverable "一张表和一页结论" --user-name "大肥鱼"
```

- 它在这个文件夹里建 `.venv`、装依赖（只有 Pillow）、建一个空的项目，再在后台启动 `http://127.0.0.1:8780`。端口被占时加 `--port 8781`，以后再打开会沿用。英文界面加 `--language en`。中途不会问任何问题。
- 用户后来才答的，把同一条命令带上答案再跑一次就补进去了，看板不用关，页面自己会更新。
- **要在沙盒外面运行。** 从助手的沙盒里开出来的看板连不上网，叫不动任何人，所以脚本遇到沙盒会停下来说明。在 Codex 里申请提升权限再运行一次同样的命令，由用户点头。
- 最后会打印网址，还有一行 `Assistants: …`，写着找到了哪几位、谁带头。有谁没登录，下面会多一行 `Not signed in: …`，请用户在终端里运行那条命令，自己完成登录，看板不用重开。写着 `No assistant yet` 时，回到第 1 步装一位，不用重跑。

## 4. 打开看板

1. 在用户的浏览器里打开 `http://127.0.0.1:8780/?lang=zh-CN`。
2. 核对 `/api/project` 的 `workspace_id` 和 `data/project.json` 里的一样，`/api/me` 的 `listener` 是 `127.0.0.1`。
3. 告诉用户三件事，再问一句还缺的：想做什么、想要什么成果、怎么称呼。也可以让用户直接在讨论室里说。
   - 网址，以及看板上现在有谁；
   - 怎么开始：在讨论室里说一句想做什么，马上有人接。要紧的步骤会停下来等放行，也能随时叫停。“报告与文件”里有一张“使用说明”；
   - “设置”里能改的：谁在看板上、在哪个文件夹干活、动手之前问到什么程度、不在的时候要不要接着干。想在手机上用，照[手机说明](phone.zh-CN.md)做。

用户已有的代码或资料在别的文件夹时，提醒一句：在“设置”的“在哪个文件夹干活”里换过去。

## 先看样板

样板是一个虚构的项目，三位都在，内容齐全，只看不动手。它和正式项目分开放。

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m board start --demo --data-dir work/demo-data --port 8781
```

macOS 和 Linux 用 `.venv/bin/python`；PowerShell 里带引号的路径前面加 `&`。英文样板加 `--language en`。命令在前台一直开着，网址是 `http://127.0.0.1:8781`。

## 再次打开

电脑重启以后，在看板文件夹里运行：

```sh
python scripts/bootstrap.py
```

网址还是上次那个。已经开着的同一块看板会直接接上，端口给了别的项目时用 `--port` 换一个。需要停掉时，看 `data/service.json` 里的进程号，确认命令行是这个文件夹的看板再停。启动日志在 `data/server.log`。

## 升级

1. 先把 `data/` 整个拷一份放到别处。
2. `git status --short` 是空的，就运行 `git fetch origin` 和 `git merge --ff-only origin/main`；有本机改动时，先放进自己的分支再合并。用 ZIP 的话，把新版解压到新文件夹，再把 `data/` 拷进去。
3. 停掉旧的看板，再运行一次 `python scripts/bootstrap.py`。

各版本变了什么，见[更新记录](../CHANGELOG.zh-CN.md)。

## 可选的部分

用户问起时再装。

- **守夜人**：每十分钟检查一次任务和进度文件，不用模型。`python scripts/bootstrap.py --install-night-watch`，说明见[守夜人](night-watch.md)。
- **开机自启**（Windows）：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install-startup.ps1 -Install`，加 `-Watchdog` 会在看板挂掉时拉起来。
- **B 站表情**：图片由用户在自己电脑上下载，见[本机取用说明](local-emotes.md)。
- **桌面会话也来巡看**：想让 Codex 或 Claude 的桌面会话定时看一眼看板，见 [AGENTS.md](../AGENTS.md) 的“桌面会话”一节。
- **给 Claude 报本机时间**：把 `templates/claude-settings.example.json` 里的 `hooks.UserPromptSubmit` 合并到项目的 `.claude/settings.json`，先用 `python scripts/prompt_time.py --language zh-CN` 看一眼输出。
