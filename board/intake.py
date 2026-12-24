"""Take in files the assistants made in the folder they work in.

The board opens files from its own data folder only. A report or a proof that lies in the working folder is copied
there together with the pages, pictures and styles it uses, in the same arrangement, so its links keep working. Taking
in the same file again brings the copy up to date. Nothing is taken from anywhere else on the computer.
"""
from pathlib import Path
import re
import shutil
import uuid

from . import reader_assets, storage

KEPT = 'attachments/files'
LIMIT = 300                                 # Megabytes for one report with everything it uses.
AS_THEY_ARE = re.compile(r'https?://|/help$', re.I)


def workspace(root):
    """The folder the assistants work in: the one the owner chose, else the installed project."""
    chosen = storage.read(Path(root) / 'project.json', {}).get('workspace')
    return Path(chosen) if isinstance(chosen, str) and Path(chosen).is_dir() else Path(__file__).resolve().parents[1]


def copy(source, target):
    """The copy appears under its name once it is complete, with the date of the original."""
    now, kept = source.stat(), target.stat() if target.is_file() else None
    if kept and (kept.st_size, kept.st_mtime_ns) == (now.st_size, now.st_mtime_ns):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(uuid.uuid4().hex + '.tmp')
    try:
        shutil.copy2(source, part)
        storage.replace_with_retry(part, target)
    finally:
        part.unlink(missing_ok=True)


def bring(root, said):
    """The path under which the board keeps this file. Web addresses stay as they are."""
    root, home, said = Path(root).resolve(), workspace(root).resolve(), str(said or '').strip()
    if AS_THEY_ARE.match(said):
        return said
    for place in [Path(said)] if Path(said).is_absolute() else [root / said, home / said]:
        file = place.resolve()
        if said and file.is_file() and file.is_relative_to(root):
            return file.relative_to(root).as_posix()
        if said and file.is_file() and file.is_relative_to(home):
            used = reader_assets.closure(file, eligible=lambda p: Path(p).resolve().is_relative_to(home))
            if sum(p.stat().st_size for p in used) > LIMIT * 2**20:
                raise ValueError(f'{said} and the files it uses are larger than {LIMIT} MB together; give a smaller page')
            for each in used:
                copy(each, root / KEPT / each.relative_to(home))
            return KEPT + '/' + file.relative_to(home).as_posix()
    raise ValueError(f'No such file: {said or "(empty)"}. Give one file from the working folder ({home}) or from the board’s own folder')
