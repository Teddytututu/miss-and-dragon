# Task-linked owner notes

If a task needs an owner action before it can continue, record it with `python scripts/agent.py --as GPT todo add --what "Choose a review slot" --task T001`. The lead receives a reminder to review the note when the task starts, finishes or is archived. Confirm that the owner has completed the action before marking the note done. Unlinked notes and accepted-task owner steps keep their existing behavior.
