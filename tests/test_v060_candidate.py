"""Candidate boundaries apply to the bytes shipped to a fresh installation."""
from pathlib import Path
import runpy, unittest

from board import moods

ROOT = Path(__file__).resolve().parents[1]


class CandidateBoundary(unittest.TestCase):
    def test_source_archive_ships_the_same_moods_for_all_four_characters_and_nobody_else(self):
        names = runpy.run_path(str(ROOT / 'scripts/release.py'))['files']()
        shipped = {n.removeprefix('board/stickers/') for n in names if n.startswith('board/stickers/')}
        self.assertEqual(shipped, {f'{who}-{mood}.webp' for who in moods.ACTORS.values() for mood in moods.LABELS})


if __name__ == '__main__':
    unittest.main()
