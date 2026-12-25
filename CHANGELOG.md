# Changelog

## Unreleased

- An answer that an assistant gives before its last step reaches the room too. Only its last words did before, so a long answer could get lost behind “that is done as well”. Short lines about what comes next still stay out, and so do the progress notes of GPT and a draft that was written again.

## 0.7.0

Say one line in the room and somebody starts. Any one of the three assistants is enough.

**The room**

- The board starts the `claude`, `codex` and `agy` command lines itself, so nobody carries messages between two windows any more. Tap a face to see each step; steps that matter wait for your yes; stop at any time; after a restart the conversations go on where they were.
- Brainstorm: each of them answers alone, and in the next round they pick holes in each other’s answers.
- The lead passes work on, somebody else reviews it, work that is not good enough goes back, and you get the outcome in one line. When a quota runs out, the next assistant takes the same message.
- “Keep going while I am away” is off at first. Once on, the progress is looked at every ten minutes, and finished or stalled work is carried on.
- Private chats answer on the spot too.

**For everyone**

- Claude, GPT or Gemini: any one is enough. Pick who is on the board in Settings; the others put away their portraits and stickers.
- Settings also hold the folder they work in, how much they ask before acting, and phone access.
- Phone access is off at first and needs a password. Whether the phone may start an assistant is a second switch. See the [phone page](docs/phone.md).
- The install script never waits for a keyboard. The name of the project, its question and its result can be filled in or changed later, and opening the board again keeps its port.
- The install guide is new: one message does it, with no second window and no questions about subscriptions.

**The look**

- The notebook is redrawn: the room, the person cards, the sticker book and the drawings in the margin, with 32 moods for each of the four characters. They take over from the former portraits and 16 moods; the old mood names still work.
- The sample is now “Understanding meows”, a made-up project in English and Chinese. It is for looking only and starts nobody.
- The English page is complete.

**Faster**

- Page files stay in the browser under an address that carries their version, so a second visit fetches data only and an update needs no cache clearing.
- The handwriting font is cut into seven pieces by how common the characters are; a browser fetches a piece when it meets a character from it.
- Portraits and stickers that have not changed are no longer downloaded again.

**Commands for the assistants**

- New: `decision` (what is yours to decide), `rule` (a correction kept as a rule, and as a check when it comes back), `about` (what the project is after). `tree` without a name prints the whole tree, and `task new "Title"` numbers itself.
- A report can stay in the working folder: `file add`, `tree --page` and `decision add --page` copy it to the board together with its pictures.
- Keeping records with these commands no longer asks you each time. Changing files and running anything else still does.

**Also**

- Added deterministic human-cognition anchor tracking, rejection-rule feedback into `replenish_gate.py` and `collab_orchestrator.py`, and quiet 20-minute briefing slot packing (`board/cognitive_scheduler.py`).
- Added the read-only five-layer interactive system topology view (`/topology/`, `/topology/api/live`) with hover/click relational highlighting (`1-Hop` and `Full Chain`), clickable upstream/downstream chips, and a sidebar shortcut.
- Hardened single-lock deduplicated gzip storage (`board/storage.py`), descriptor-verified bounded caching (`board/file_cache.py`), persisted GPU runway threshold settings, and strict approved-only runway counting.
- Removed 73 redundant legacy files (unused sprite atlases, old screenshots, one-off diagram build fonts/scripts, personal-only lint plugins, and zero-reference fragment docs) to keep the repository lean.

Upgrading from 0.6: follow the three steps under [Upgrade](docs/install-with-agent.md#upgrade) in the install guide. Tasks, conversations, reports and plans carry on.

## 0.6.0

- Rebuilt the board around one shared storage lock, a task registry and versioned delivery stages; a stage only opens once its upstream stages are accepted.
- Manual question packets keep every answer version, attachment and review.
- Result-tree read state is stored on the server, keyed by stable node identity, so it survives title changes and stays read-only in snapshots.
- Queue submission is atomic and rejects a ticket whose id already exists in any queue folder.
- New optional integrations, all off by default: queue protocol, voice backend, host hooks, explicit file import, mail tone check, process control, accounts and guests, local service observer, daily budget, GPU observer and avatar choices. See docs/integrations.md.
- The report checker reads private names from project settings instead of shipping them; report categories use generic names.
- The three characters (owner, Claude, GPT) now ship as original PNG avatars and 16 mood pictures, ready after install; the simple SVGs stay as a fallback.
- Queue submission sends its program as one base64 line, so it works under tcsh as well as bash, and rejects a ticket whose command is identical to one already pending or running.
- Upgrade guide: docs/upgrade-0.6.md.

## 0.5.0 candidate

- Forecast whole measured jobs with dependencies; the board and CLI read one resource-plan file.
- Keep each manual answer and attachment version with its lead review and successor task.
- Preserve read states across report title changes and volatile metadata updates; board snapshots stay read-only across midnight.
- Run the complete paired-cache example locally with zero model calls.
- Package original SVG artwork and bilingual setup, workflow and upgrade guides.


## 0.4.3

- Add a full-screen cadence panel with 13 ordered activities, subscription-aware suggestions and persistent overrides; move project details into the panel and display names into the identity menu.
- Add deduplicated weekly report tidying and rule-review events, supporting file links below each finding, and English/Chinese tidying guides.
- Reject promise-only or courtesy-only assistant posts in English and Chinese, and remove two portraits from the mistakes diagram.

## 0.4.2

- Bring Big Fish, Miss and Dragon together in the cover, with matching chibi profile portraits.
- Add four notebook workflow diagrams and a Chinese version of the mistakes-to-programs diagram.
- Use high-resolution English and Chinese interface images with direct full-size links.
- Explain the six everyday benefits in both README languages.
- Open help in the selected interface language and shorten Windows temporary paths for nested installations.
- Align role schedules across guides and diagrams, and document the optional diagram-building tools and font licenses.

## 0.4.1

- Add English and Simplified Chinese interface selection, persistent browser preference and bilingual help.
- Preserve original project content and drafts while switching language.
- Use Miss & Dragon across themes and remove the sidebar synchronization timestamp.

## 0.4.0

- Numbered questions with five decision categories, peer answers, factual questions, execution decisions and lead vetoes.
- A quick wake inbox with absolute local image paths, exact event acknowledgments and recorded outcomes.
- Mood-required patrols and safe automatic reactions; assistant progress reports stay lightweight.
- Schedule, research progress, result-tree, finding and short task-title commands.
- Expiring cards and reminders, archived past dated schedules, and day-old research-state alerts.
- Efficiency summaries covering question waits, blocked tasks, returned work, stale state and observed GPU idle time owned by the acting assistant.
- Miss & Dragon notebook branding, bundled Xiaolai handwriting, dotted white paper, alternating notes, status dots and a full-screen reaction selector.
- Optional dispatcher, event bridge and shared-resource guard deployment guides.
- Atomic concurrent question answers and cross-midnight greeting reminders.

## 0.3.0

- Unified assistant command entry, private conversations, task lifecycle, quota observations and reviewed local source packaging.
