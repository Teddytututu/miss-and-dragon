# Third-party notices

The source archive includes no vendored dependency code.

## Xiaolai font

The bundled Xiaolai Chinese handwriting subset, cut into seven pieces (`board/xiaolai-*.woff2`), is distributed under SIL Open Font License 1.1. Copyright and the full license are in [Xiaolai-OFL.txt](../board/Xiaolai-OFL.txt). The font stays under its own license.

## Pillow

Pillow is installed from its upstream package and uses the HPND license. Its license text is provided by its distribution.

## slopus/happy

Several modules were written in Python after studying [slopus/happy](https://github.com/slopus/happy), a client for Claude Code and Codex:

| File | What follows happy |
| --- | --- |
| `board/turn_queue.py` | Batching messages by mode, the ordered outgoing queue and the single exit that settles a turn (`MessageQueue2`, `OutgoingMessageQueue`) |
| `board/live_agents.py` | One queue per assistant, picking a conversation up again, and closing a session cleanly |
| `board/engine_runtime.py`, `board/session_registry.py`, `board/wake_store.py`, `scripts/native_agent_mux.py` | Handing a session between a person's window and the background, and holding a turn while a permission request waits |

It is available under this license:

```text
MIT License

Copyright (c) 2026 Happy Coder Contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Character designs

The character pictures are AI-generated fan art. The looks of Miss, Dragon and Big Fish follow the AI-girl designs by ZipZipPipe on Bilibili; the whale girl began as an original character by 上善无形.
