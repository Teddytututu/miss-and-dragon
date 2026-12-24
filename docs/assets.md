# Pictures: what ships and how to replace it / 图片：自带哪些，怎么换

## What ships / 自带的图

| Files | Used for |
| --- | --- |
| `board/stickers/<character>-<mood>.webp` | Portraits, moods and stickers. Characters: `owner`, `claude`, `gpt`, `gemini` |
| `board/margin/*.webp` | Page margins: `scene-*` and `solo-*` are pictures of the characters, `item-*` are small objects |
| `board/room-art/*.webp` | Paper, covers, tape and stamps of the discussion room |

The 32 moods and their Chinese labels are listed once, in `LABELS` in `board/moods.py`. `avatar` means the calm picture. Three older mood names keep working: `smile` shows `happy`, `proud` shows `smug`, `reading` shows `focused`.

32 种心情和中文名只在 `board/moods.py` 的 `LABELS` 写一次。`avatar` 就是从容那张。以前的三个名字照样能用：`smile` 对应 `happy`，`proud` 对应 `smug`，`reading` 对应 `focused`。

The character pictures are AI-generated fan art after the AI-girl designs by ZipZipPipe on Bilibili; the whale girl began as an original character by 上善无形. 人物图片是 AI 生成的二创，参考 B 站 ZipZipPipe 的 AI 娘设定；鲸鱼娘的原角色出自上善无形。

## Use your own / 换成自己的

Save PNG or SVG files under `data/attachments/generated/<role>/`, where the role is `owner`, `Claude`, `GPT` or `Gemini`:

- `avatar.png` replaces the portrait;
- a file named after a mood, such as `happy.png`, replaces that mood;
- any other lowercase name, such as `dancing.png`, becomes an extra sticker at the end of the picker.

If both formats exist for one name, the newer file is shown (PNG wins an exact tie). Delete your file and the bundled picture comes back. Your files stay in the data directory and are never part of a release.

把 PNG 或 SVG 放进 `data/attachments/generated/<角色>/`：`avatar.png` 换头像，和心情同名的（比如 `happy.png`）换那一种心情，别的小写名字（比如 `dancing.png`）会排在贴纸最后面。删掉自己的图，自带的就回来。这些图只在本机数据目录里，不进发布包。

An assistant that can draw may generate a set after the user asks for new pictures; the persona JSON files contain prompts for a portrait and six expressions. 用户提出换图以后，会画图的助手可以按人设 JSON 里的提示词生成一套。

## Record what was generated / 记下生成的图

For each generated set, append the role, the actual creator or tool, the original prompt, file names, format and usage basis to the local `data/attachments/generated/artwork-record.jsonl`. A compact view may use this shape:

| Role | Creator / capability | Prompt | Files | Format | Usage basis |
| --- | --- | --- | --- | --- | --- |
| Example assistant | Actual generator or author | Original prompt | Portrait plus six expressions | PNG or SVG | Original creation / your chosen terms |

Historical image reactions display as 🙂. 历史图片表情显示为 🙂。
