# Miss & Dragon · Design Philosophy & Dashboard Architecture

> Living product specification capturing the purpose of every dashboard module and the separation between the human-facing board and the multi-agent backend. All upcoming UI refinements, periodic maintenance, and backend architecture upgrades should align with this document.

[简体中文](DESIGN_PHILOSOPHY.zh-CN.md) · [Technical Architecture](ARCHITECTURE.md)

---

## 1. Core Mission & Layered Architecture

1. **Auto Research & Multi-Agent Collaboration**: Drive continuous, automated research with multiple cooperating AI agents alongside a human researcher.
2. **Flexible Multi-Agent Identities**: Do not hard-code a single provider or rigid pair. Support extensible agent identities (such as **Claude**, **Gemini**, **GPT**, and future custom roles), each with its own avatar, mood expressions, margin stickers, posting identity, and role scope.
3. **Strict Two-Layer Separation**:
   - **Dashboard Layer (Human-Facing — current priority)**: A reporting and decision interface built exclusively for human reading and judgment. Every section must earn its place by answering *what it helps the human understand or decide*. Machine/agent tracking IDs (such as `T###`) belong in underlying ledgers and stay hidden from the visible UI.
   - **Collaboration Backend Layer (next phase)**: Multi-agent scheduling, automated inbox hooks for discussion-room / sticky-note replies, and cross-agent orchestration protocols evolve underneath as a separate layer.

---

## 2. Automated Compute Queue Replenishment (With Human Approval Gate)

For experimental research on shared GPUs or rented cloud compute (such as AutoDL), keeping a seamless queue is essential to avoid idle GPUs and wasted spend.

- **Low-runway alerts are a trigger, not the end goal.** Crossing below the configured queue runway threshold (default **24 hours**, measuring **approved pending compute hours only**, customizable in Settings to 48h, 72h, etc.) signals the agents rather than merely flashing a passive warning.
- **Automated derive → code → verify → stage loop:** When approved runway drops below the threshold (or the human logs a new idea), agents derive follow-up experiments, write the code, pass preflight checks, and stage candidate tickets.
- **Mandatory human approval gate:** Derivation, coding, verification, and staging are automated, **but experiment setups require explicit human approval** before compute release.
- **Input hygiene (prevent low-value filler):**
  - *Three-way ticket triage:* **Human-directed · ready to code** (highest priority, surface right after preflight), **Agent-derived · independent** (primary replenishment pool), and **Agent-derived · dependent on running jobs** (drafted and parked silently until prerequisites finish).
  - Read only projects tagged `"auto_gpu": true` and result-tree conclusions marked `approved`; cross-check `tree_archive` so rejected dead ends are never revived to pad runtime.
  - Require a passing minimal dry-run smoke test (dependencies, paths, output permissions, single-step memory check) before placing a candidate ticket on the board.
- **Throughput control & stop-loss:**
  - *Dual-counter trigger:* wake the replenishment agent only when **approved pending GPU hours < threshold** *and* **pending-review sticky notes < 4** (prevents both phantom-runway starvation and duplicate-note spam while the human is away).
  - *Parallel freedom vs. sequential depth cap:* human-directed tasks and orthogonal parallel sweeps remain uncapped; agent-extrapolated sequential exploration drafts are capped at **1 layer** ahead (`if-pass / if-fail`).
  - *Valid stop-loss exit:* when no high-information-gain experiment is ready, submitting an explicit "wait for in-flight result / leave GPU idle or shut down" note counts as a valid completion instead of fabricating tiny hyperparameter tweaks.
  - *100% human approval via grouped batch cards (no auto-run bypass):* every job still passes human eyes (preventing silent wrong-checkpoint or wrong-split mistakes even on seeds and standard evals). Bundle same-template multi-seed or multi-arm variants into **one multi-checkbox sticky note** sharing a single compact diff card (hypothesis, falsification criterion, key changes, GPU hours, smoke-test summary) for fast batch sign-off.

---

## 3. Module-by-Module Principles

### 1. Collapsible Settings Panel
- Optional compute views should never be forced on non-GPU researchers.
- Provide a standard collapsible settings panel persisted locally:
  - **Show active GPU cards**: toggle, **ON by default**.
  - **Show GPU / resource timeline**: toggle, **ON by default**.
  - **Auto-replenish runway threshold**: default **24 hours** (configurable presets plus custom value).
  - Theme (blue workbench / pink notebook) and night mode remain easily accessible alongside it.

### 2. Greeting Header & Active GPU Cards
- Hovering the top greeting card must preserve its paper background (never drop to transparent).
- Keep the active GPU view focused on what own-account jobs are actually running, utilization, and batch ETA; avoid redundant "updated at / occupied by other accounts" footer noise and eliminate misleading fallback labels when queue metadata is unambiguous.

### 3. Actionable Sticky Notes (`What needs you`)
- Keep sticky-note faces compact: concise title + brief one-line action.
- Add a collapsible **`Details`** button following the board's notebook pill button style. Expanding it gives full self-contained context—no round-trip agent chat required: **project**, **full description**, **why it matters**, **suggested approach**, and **decision options**.
- Tear/complete interaction uses optimistic immediate animation with a short undo toast rather than waiting for network round-trips.
- Omit the cluttered processed-archive fold below the sticky wall.
- **Backend hook roadmap**: Replies left on sticky notes / daily notes post into the discussion room and should be polled automatically by agent hooks during active work runs.

### 4. Schedule (`Your plan`)
- Show **Today** prominently, with **Tomorrow** and **Later** collapsed.
- Retain **Yesterday** automatically collapsed so information never disappears abruptly at midnight.

### 5. Main Projects (formerly `Research progress`)
- AI agents struggle to reliably infer the human's true top-level priorities from raw task logs, and detailed progress paragraphs quickly go stale.
- Rename the section to **Main Projects** and present a clean, human-owned list of active project titles.
- Annotate each project with an underlying boolean `"auto_gpu": true/false` (rendering a subtle `GPU` micro-tag when `true`) so automated compute agents only derive experiments under GPU-enabled research tracks and never touch personal or non-compute tracks.
- Refresh roughly **once a week** so a quick glance always reflects what matters right now.

### 6. Result Tree (`Results`)
- The result tree exists to clarify research lineage and surface **reusable, high-quality reports**—not live task progress.
- **Draft vs. Approved reports**: Unreviewed AI-generated reports default to **Draft**. Only reports explicitly reviewed and approved by the human (reusable snapshots that let you recall what you did and concluded at a glance) graduate to **Approved** via one-click owner approval (`POST /api/tree/approve`).
- Remove redundant inline search boxes (re-introduce a compact collapsible `🔍` trigger beside the filter pills only once `approved` nodes exceed **25**) and redundant date suffixes already covered by unread/read markers.
- Keep titles strictly about *what is studied*; keep details to concise evaluations/conclusions without mixing in live execution progress.
- Archive terminated collaborations and rejected experimental dead ends.
- **Weekly Dreaming consolidation**: Maintain both **Main Projects** and the **Result Tree** on a weekly review cycle (and on direct human request); in the backend phase, emit a scheduled weekly "board tidy suggestion" sticky note summarizing stale `draft` reports (`> 7 days`) and idle tasks (`> 14 days`) for one-click archiving into `tree_archive`.

### 7. GPU / Resource Timeline & Zero Machine IDs
- Only include compute-consuming experiments; non-GPU tasks stay off the resource timeline.
- Controlled by the Settings panel toggle (ON by default).
- Strip internal machine IDs (`T###`) from visible UI faces, titles, tooltips, and summaries; tuck discreet copy-reference (`⧉`) buttons into expanded detail panels (sticky notes, result-tree drawer) and timeline row hovers so the human can still copy an exact `[#ID | title]` token into discussion without cluttering the page.
- Display remaining queued runway hours and highlight when below the configured auto-replenish threshold (default 24h), linking straight to Settings to adjust the threshold.

### 8. Task List
- Use larger, easily scannable typography for both titles and right-hand status/timing metadata.
- Periodically prune rejected approaches, completed items, and overly granular experiment details so the active list stays focused and readable.
- Keep vertical scroll position stable when opening the task list and during periodic refreshes (avoid tall clipping height animations and unnecessary no-op rebuilds).

### 9. Reports & Files
- Organize files cleanly under collapsible topic/category cards without excessive visual clutter.
- Keep inner report rows (PDF / HTML / doc) clean with uniform thin borders—no redundant left accent stripes inside expanded groups.
- Use a harmonious golden-angle pastel HSL palette so groups are softly distinguishable while staying visually cohesive.

### 10. Icons & Multi-Agent Artwork
- Use crisp inline SVG icons for day/night toggles (sun & crescent moon) and the manual-packet / tree-hollow drawer (hand-drawn tree hollow rather than an unrelated star symbol).
- Maintain a unified pastel watercolor die-cut journal sticker aesthetic across participating agent characters, giving each agent matching expressions and margin stickers (private or third-party artwork remains governed by its own asset license and stays local when non-redistributable).

---

## 4. Lightweight Engineering Contracts & Next-Phase Backlog

- **Canonical field names:** Standardize new board fields (`approved`, `draft`, `auto_gpu`, and structured sticky-note keys `project`, `detail`, `why`, `how`, `decision`) and verify them in unit tests (`tests/test_v061_board_contracts.py`) rather than relying solely on long prose guidelines.
- **No tail `!important` flattening blocks:** Visual edits adjust existing tokens or source selectors directly; contract tests fail if bulk `!important` override blocks are appended to board CSS tails.
- **Shared-cluster idle anomaly hint (backend phase):** Keep "occupied by other accounts" footer copy hidden during normal load and queueing; surface a single amber anomaly line only when idle GPUs remain unused for `> 5 minutes` while approved pending tickets are waiting.
- **Unified storage lock & verified cache:** `board/storage.py` coordinates writes through one lock with deduplicated `.before.gz` history; `board/file_cache.py` serves bounded responses validated by file-descriptor signatures.
- **Deterministic human-cognition scheduler:** `board/cognitive_scheduler.py` tracks approved project anchors, compiles owner rejections into filter rules for `replenish_gate.py`, and batches unsynced reports into quiet 20-minute briefing windows without calling any LLM.
- **Interactive system topology (`/topology/`):** Read-only five-layer architecture graph with hover-preview, click-lock relational highlighting (`1-Hop` / `Full Chain`), clickable upstream/downstream chips, and live `/topology/api/live` disk counters.
