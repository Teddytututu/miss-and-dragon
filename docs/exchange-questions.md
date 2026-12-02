# Questions and execution choices

Use agent.py ask when the lead needs to decide, and agent.py note to report implementation work. The question heading creates a tracked request. Writing “please confirm” in an ordinary note does not create one.

Numbered answers close the question with the same identifier. The caption may change while the identifier stays fixed. Existing questions without identifiers continue to close by matching their original title.

After applying an authorized reversible choice, record it with agent.py decide and include the exact question identifier in the body or reason. A GPT decision made after the question stops repeated execution reminders; the question stays open for Claude's review. A Claude veto restores the execution reminder. Explicit external, deletion and conclusion questions stay with the lead for approval.
