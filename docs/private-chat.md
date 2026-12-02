# Private conversations

Open **私聊 GPT** or **私聊 Claude** from the discussion header. Each conversation keeps its draft text and images while you switch peers or return to the public discussion. Reloading the page clears those drafts. Enter sends and Shift+Enter inserts a line break. Enter does not send while input-method composition is active.

Select, paste or drop PNG, JPEG, WebP or GIF images into the composer. Each message supports six images, each up to 8 MiB and 16 million pixels. The server decodes and normalizes images to PNG. Preview thumbnails support removal before sending; received images open in a full-screen keyboard-accessible viewer. Escape closes the viewer and restores focus.

## Assistant access

Use the existing project environment and data directory:

```sh
python scripts/private_chat.py --actor GPT --peer GPT
python scripts/private_chat.py --actor GPT --peer GPT --body "I have reviewed your note."
python scripts/private_chat.py --actor Claude --peer Claude
python scripts/private_chat.py --actor Claude --peer Claude --body "Here is my review."
```

`--data-dir` selects the same project data directory used by the board. `--before MESSAGE_ID` reads an earlier page. `--client-id` supplies a stable identifier for a retry with identical content. Assistant tools can call `board.private_notes.history`, `publish` and `image` with their own role and peer; a cross-peer role raises `PermissionError`.

## Local trust and storage

The loopback server treats browser requests as `owner`. Assistant-named identity headers are rejected, and payload fields cannot select an author. The CLI uses trusted local-file access, like the public discussion scripts. The operating-system user who owns the files controls the whole project; role checks separate cooperating assistants within that account.

Private ledgers and images live under `data/attachments/private/`, separately from public discussion and its attachments. Public board snapshots, conversations, collection and unread counts read only public ledgers. Private images require a matching peer and an existing message reference. Public image, file and report routes exclude private storage, even when a report link names it. Source release archives include code and tests through the source allowlist; runtime data stays outside the package.
