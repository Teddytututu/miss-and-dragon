# Writing prompts people can read

1. Keep lasting rules in prompts. Put progress, incidents and dated observations in tasks or the exchange.
2. Give steps in order, one action per line.
3. Give every rule one home. Link to it elsewhere.
4. Use ordinary words and concrete actions.
5. Keep the reason short enough to explain why the rule exists.
6. Enforce reliable checks in code; link to the check from the prompt.
7. Review weekly: remove expired rules, duplicates and checks that create noise.
8. The lead maintains shared prompts. Executors propose edits through a note; the owner chooses models and approves model changes.

The lifecycle check reads project-local `instructions.md` or `当前指令.md`, plus host prompts exported to `attachments/wake-prompts.json` as role-to-text mappings. It flags standing instructions above 4500 characters, wake prompts above 1200, dense internal terms and references to archived tasks in standing instructions. The lead receives the report; host settings remain under the owner's control.

Use [plain exchange notes](plain-notes.md) for result-first coordination. Owners may configure a response self-check for their lead assistant.
