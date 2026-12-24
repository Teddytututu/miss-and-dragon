"""The characters' stickers: one picture per mood, the same thirty-two for everybody at the table.

A sticker is a portrait in the room, a mood on the person card and something to
send in a message. Pictures an owner generated for a character replace the
bundled one of the same name; other names are added at the end.
"""
from pathlib import Path
import re

from . import storage

ART = Path(__file__).resolve().parent / 'stickers'
ACTORS = {'owner': 'owner', 'Claude': 'claude', 'GPT': 'gpt', 'Gemini': 'gemini'}
LABELS = dict(
    calm='从容', happy='开心', wave='打招呼', thinking='思考', focused='认真', confused='疑惑', surprised='惊讶', shy='害羞',
    smug='得意', pout='生气', teary='委屈', sleepy='困了',
    wink='眨眼', love='爱心眼', laugh='笑出眼泪', angry='发火', speechless='无语', panic='慌张', thumbsup='点赞', cheer='加油',
    heart='比心', please='拜托', sorry='道歉', celebrate='撒花', snack='吃蛋糕', tea='喝茶', peek='探头', goodnight='晚安',
    standing='站着', sitting='坐着', christmas='圣诞', winter='冬天')
OLDER = dict(smile='happy', proud='smug', reading='focused')      # Names used before version 0.7.
NAME = re.compile(r'[a-z][a-z0-9-]{0,40}')


def custom(root, actor):
    """Pictures the owner generated for this character, by mood."""
    folder = storage.relative_file(root, 'attachments/generated/' + actor)
    found = {}
    for path in sorted(folder.glob('*')) if folder.is_dir() else ():
        if path.suffix in {'.png', '.svg'} and path.stem != 'avatar' and NAME.fullmatch(path.stem):
            if not path.is_symlink() and path.is_file() and path.stat().st_size:
                found[path.stem] = path
    return found


def bundled(actor, name):
    """The picture that ships for this mood, or None. 'avatar' is the calm one."""
    name = OLDER.get(name, 'calm' if name == 'avatar' else name)
    path = ART / f'{ACTORS[actor]}-{name}.webp'
    return path if name in LABELS and path.is_file() else None


def names(root, actor):
    if actor not in ACTORS:
        raise ValueError('Choose Claude, GPT, Gemini or the owner')
    own = custom(root, actor)
    return [*LABELS, *OLDER, *(name for name in own if name not in LABELS and name not in OLDER)]


def items(root):
    rows = []
    for actor, role in ACTORS.items():
        own = custom(root, actor)
        for name in [*LABELS, *(n for n in own if n not in LABELS and n not in OLDER)]:
            rows.append(dict(key=f'expr:{role}-{name}', role=role, name=name, label=LABELS.get(name, name),
                             aliases=[old for old, new in OLDER.items() if new == name],
                             url=f'/generated/{actor}/{name}' if name in own else f'/sticker/{role}-{name}.webp'))
    return rows


def sticker(root, ident):
    """What the page shows for a sticker message, by its short name such as claude-happy."""
    row = next((r for r in items(root) if r['key'] == f'expr:{ident}'), None)
    return row and dict(id=ident, label=row['label'], url=row['url'])


def in_words(root, post):
    """The message as an assistant reads it: a sticker is told by its label."""
    seen = sticker(root, post['sticker']) if post.get('sticker') else None
    return f"（贴纸：{seen['label']}）" if seen else str(post.get('body') or '').strip()


def snapshot(root):
    """Everything the page needs: the pictures, who they belong to and today's moods."""
    overview = storage.read(Path(root) / 'overview.json', {})
    moods = {}
    for actor, role in ACTORS.items():
        record = overview.get(actor.lower() + '_mood')
        moods[role] = dict(mood=record['mood']) if isinstance(record, dict) and isinstance(record.get('mood'), str) else {}
    return dict(items=items(root), actors=ACTORS, moods=moods)


def choose(root, payload):
    """The owner picks a mood on the page; assistants use the agent command."""
    from . import stability
    key = payload.get('mood') if isinstance(payload, dict) and set(payload) == {'mood'} else None
    row = next((r for r in items(root) if r['key'] == key and r['role'] == ACTORS['owner']), None)
    if row is None:
        raise ValueError('Choose one of your own stickers')
    return stability.set_mood(root, 'owner', row['name'])
