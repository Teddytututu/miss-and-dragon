# Research report writing

[Simplified Chinese](README.zh-CN.md)

Read [SKILL.md](SKILL.md), or the [Chinese guidance](references/writing.zh-CN.md), when drafting or revising a research report. Tell the assistant: “Read skills/research-report-writing/SKILL.md and use it for this report.” Direct reading works with either assistant.

## Optional installation

Copy this whole folder into a skill directory supported by your assistant: `.claude/skills/research-report-writing/` for project-local Claude Code use, or `.agents/skills/research-report-writing/` for project-local Codex use. Reload the assistant's skills after copying. Keep the folder's references and templates together.

## Offline HTML helper

[templates/report_helpers.py](templates/report_helpers.py) provides SVG charts, JPEG embedding and MathML using the Python standard library. Run it from a chosen temporary output directory to create `report.html`; replace the illustrative data with your evidence and inspect the rendered page.

The skill's instructions, Chinese reference and helper are self-contained in this folder. Project code and documentation follow the source repository's MIT license; image rights follow the image assets' own terms.
