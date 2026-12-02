# 研究报告写法

[English](README.md)

写报告或改报告时，让助手读取 [SKILL.md](SKILL.md)，中文规则见[研究报告写法](references/writing.zh-CN.md)。可直接说：“按 skills/research-report-writing/SKILL.md 写这份报告。”两位助手均可通过直接读取使用。

## 可选安装

也可把整个文件夹复制到助手支持的技能目录：Claude Code 项目内使用 `.claude/skills/research-report-writing/`，Codex 项目内使用 `.agents/skills/research-report-writing/`。复制后重新加载技能，规则、引用资料与模板一起保留。

## 离线 HTML 工具

[templates/report_helpers.py](templates/report_helpers.py) 用 Python 标准库生成 SVG 图、内嵌 JPEG 与 MathML。在选定的临时输出目录运行，得到 `report.html`；以实际研究证据替换演示数据，并检查渲染页面。

技能规则、中文参考与工具均包含在本文件夹。项目代码与文档沿用源仓库 MIT，图片素材沿用其独立权利条款。
