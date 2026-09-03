"""Finding and removing the rate difficulties this program left in the Songs folder.

These tests delete files, so every one of them works inside a throwaway Songs folder.
"""

import os
import sys
import shutil
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core
from fixtures import write_osu, OSU


class Songs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.songs = os.path.join(self.tmp.name, 'Songs')
        self.folder = os.path.join(self.songs, '123 Artist - Song')
        os.makedirs(self.folder)

        self.audio = os.path.join(self.folder, 'song.mp3')
        with open(self.audio, 'wb') as fp:
            fp.write(b'\0' * 4096)

        self.source = write_osu(self.folder)
        # A second original sharing the same audio, to prove it is never taken away.
        shutil.copy(self.source, os.path.join(self.folder,
                                              'Artist - Song (mapper) [Hard].osu'))

        job = core.Job(core.Options(rates=[1.1, 1.2], tomp3=False))
        self.rated = [core.rate_osu(self.source, r, job) for r in (1.1, 1.2)]
        # ffmpeg may be missing on the machine running the tests, so stand in for the
        # audio it would have produced.
        for rate in ('1.1', '1.2'):
            with open(os.path.join(self.folder, f'song {rate}x.mp3'), 'wb') as fp:
                fp.write(b'\0' * 2048)
        for path, rate in zip(self.rated, ('1.1', '1.2')):
            with open(path, encoding='utf-8') as fp:
                text = fp.read()
            text = text.replace('AudioFilename: song.mp3', f'AudioFilename: song {rate}x.mp3')
            with open(path, 'w', encoding='utf-8') as fp:
                fp.write(text)

    def names(self):
        return sorted(os.listdir(self.folder))


class TestFinding(Songs):
    def test_only_the_generated_difficulties_are_listed(self):
        found = core.find_generated(self.songs)
        self.assertEqual([os.path.basename(g.path) for g in found],
                         ['Artist - Song (mapper) [Normal 1.1x].osu',
                          'Artist - Song (mapper) [Normal 1.2x].osu'])

    def test_the_rate_is_read_back(self):
        found = core.find_generated(self.songs)
        self.assertEqual([g.rate for g in found], [1.1, 1.2])

    def test_stamped_files_are_known_to_be_ours(self):
        self.assertTrue(all(g.marked for g in core.find_generated(self.songs)))

    def test_an_unstamped_rate_name_is_found_but_flagged(self):
        """Difficulties made before the stamp existed, or by another tool."""
        legacy = write_osu(self.folder, 'Artist - Song (mapper) [Normal 1.5x].osu',
                           OSU.replace('Version:Normal', 'Version:Normal 1.5x'))
        found = {os.path.basename(g.path): g for g in core.find_generated(self.songs)}
        self.assertIn(os.path.basename(legacy), found)
        self.assertFalse(found[os.path.basename(legacy)].marked)

    def test_an_empty_folder_is_fine(self):
        empty = os.path.join(self.tmp.name, 'Empty')
        os.makedirs(empty)
        self.assertEqual(core.find_generated(empty), [])

    def test_a_missing_folder_is_reported_not_raised(self):
        said = []
        self.assertEqual(core.find_generated(os.path.join(self.tmp.name, 'nope'),
                                             log=said.append), [])
        self.assertTrue(said)


class TestAudioWaste(Songs):
    def test_shared_original_audio_is_never_waste(self):
        waste = core.audio_waste(core.find_generated(self.songs))
        self.assertNotIn(self.audio, waste)

    def test_a_rates_own_audio_is_waste(self):
        waste = {os.path.basename(p) for p in core.audio_waste(core.find_generated(self.songs))}
        self.assertEqual(waste, {'song 1.1x.mp3', 'song 1.2x.mp3'})

    def test_audio_still_used_by_a_survivor_is_kept(self):
        found = core.find_generated(self.songs)
        one = [g for g in found if g.rate == 1.1]
        waste = {os.path.basename(p) for p in core.audio_waste(one)}
        self.assertEqual(waste, {'song 1.1x.mp3'})


class TestDeleting(Songs):
    def test_deleting_one_leaves_the_other_playable(self):
        found = core.find_generated(self.songs)
        core.delete_generated([g for g in found if g.rate == 1.1], log=lambda m: None)
        left = self.names()
        self.assertNotIn('Artist - Song (mapper) [Normal 1.1x].osu', left)
        self.assertNotIn('song 1.1x.mp3', left)
        self.assertIn('Artist - Song (mapper) [Normal 1.2x].osu', left)
        self.assertIn('song 1.2x.mp3', left)

    def test_originals_are_never_touched(self):
        core.delete_generated(core.find_generated(self.songs), log=lambda m: None)
        self.assertEqual(self.names(), ['Artist - Song (mapper) [Hard].osu',
                                        'Artist - Song (mapper) [Normal].osu',
                                        'song.mp3'])

    def test_audio_can_be_kept(self):
        core.delete_generated(core.find_generated(self.songs),
                              log=lambda m: None, audio=False)
        left = self.names()
        self.assertIn('song 1.1x.mp3', left)
        self.assertIn('song 1.2x.mp3', left)

    def test_it_reports_what_it_freed(self):
        found = core.find_generated(self.songs)
        gone, freed = core.delete_generated(found, log=lambda m: None)
        self.assertEqual(gone, 2)
        self.assertGreater(freed, 4096)

    def test_deleting_nothing_is_harmless(self):
        before = self.names()
        core.delete_generated([], log=lambda m: None)
        self.assertEqual(self.names(), before)


class TestHuman(unittest.TestCase):
    def test_units(self):
        self.assertEqual(core.human(0), '0 B')
        self.assertEqual(core.human(999), '999 B')
        self.assertEqual(core.human(1536), '1.5 KB')
        self.assertEqual(core.human(5 * 1024 * 1024), '5.0 MB')
        self.assertEqual(core.human(3 * 1024 ** 3), '3.0 GB')


if __name__ == '__main__':
    unittest.main()
