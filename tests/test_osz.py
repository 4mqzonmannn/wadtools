"""Giving an existing .osz mapset rate difficulties."""

import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core
from fixtures import OSU


def make_osz(folder, name='Artist - Song.osz', extra=None):
    """An .osz holding one difficulty, its audio and a background."""
    path = os.path.join(folder, name)
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('Artist - Song (mapper) [Normal].osu', OSU)
        z.writestr('song.mp3', b'not really audio')
        z.writestr('bg.jpg', b'not really a picture')
        for entry, data in (extra or {}).items():
            z.writestr(entry, data)
    return path


def names(path):
    with zipfile.ZipFile(path) as z:
        return sorted(z.namelist())


class TestOsz(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.addCleanup(self.tmp.cleanup)
        self.log = []
        #No ffmpeg in the tests: the audio is packed as it is, which is all that matters here.
        patch = mock.patch.object(core, 'FFMPEG', None)
        patch.start()
        self.addCleanup(patch.stop)

    def run_rates(self, osz, rates=(1.2,), **kw):
        return core.run([osz], core.Options(rates=list(rates), **kw), log=self.log.append)

    def test_an_osz_is_read(self):
        osz = make_osz(self.dir)
        made = self.run_rates(osz)
        self.assertEqual(len(made), 1)
        self.assertTrue(os.path.isfile(made[0]))

    def test_the_original_is_kept_and_the_rate_is_added(self):
        osz = make_osz(self.dir)
        entries = names(self.run_rates(osz)[0])
        self.assertIn('Artist - Song (mapper) [Normal].osu', entries)
        self.assertIn('Artist - Song (mapper) [Normal 1.2x].osu', entries)
        self.assertIn('song.mp3', entries)
        self.assertIn('bg.jpg', entries)

    def test_the_input_is_never_overwritten(self):
        osz = make_osz(self.dir)
        before = names(osz)
        size = os.path.getsize(osz)
        made = self.run_rates(osz)[0]
        self.assertNotEqual(os.path.abspath(made), os.path.abspath(osz))
        self.assertEqual(os.path.getsize(osz), size)
        self.assertEqual(names(osz), before)

    def test_running_twice_does_not_clobber_the_first_result(self):
        osz = make_osz(self.dir)
        first = self.run_rates(osz)[0]
        second = self.run_rates(osz)[0]
        self.assertNotEqual(first, second)
        self.assertTrue(os.path.isfile(first) and os.path.isfile(second))

    def test_the_rate_difficulty_is_rescaled_and_stamped(self):
        made = self.run_rates(make_osz(self.dir), rates=[2.0])[0]
        with zipfile.ZipFile(made) as z:
            text = z.read('Artist - Song (mapper) [Normal 2x].osu').decode('utf-8')
        self.assertIn(core.MARKER, text)
        self.assertIn('Version:Normal 2x', text)
        self.assertIn('64,192,600000,1', text)      # 1200000 at 2x

    def test_every_difficulty_is_rated(self):
        osz = make_osz(self.dir, extra={
            'Artist - Song (mapper) [Hard].osu': OSU.replace('Version:Normal', 'Version:Hard')})
        entries = names(self.run_rates(osz, rates=[1.1, 1.3])[0])
        for diff in ('Normal', 'Hard'):
            for rate in ('1.1', '1.3'):
                self.assertIn(f'Artist - Song (mapper) [{diff} {rate}x].osu', entries)

    def test_a_rate_difficulty_inside_is_not_rated_again(self):
        osz = make_osz(self.dir)
        first = self.run_rates(osz)[0]
        again = self.run_rates(first)[0]
        entries = names(again)
        self.assertIn('Artist - Song (mapper) [Normal 1.2x].osu', entries)
        self.assertFalse([e for e in entries if '1.2x 1.2x' in e])

    def test_no_scratch_folder_is_left_behind(self):
        osz = make_osz(self.dir)
        self.run_rates(osz)
        left = sorted(os.listdir(self.dir))
        self.assertEqual([f for f in left if not f.endswith('.osz')], [])

    def test_without_a_rate_nothing_is_made(self):
        self.assertEqual(self.run_rates(make_osz(self.dir), rates=[]), [])
        self.assertTrue(any('Pick at least one rate' in m for m in self.log))

    def test_a_broken_file_is_reported_not_fatal(self):
        bad = os.path.join(self.dir, 'broken.osz')
        with open(bad, 'wb') as fp:
            fp.write(b'this is not a zip')
        self.assertEqual(self.run_rates(bad), [])
        self.assertTrue(any('could not be opened' in m for m in self.log))

    def test_an_uppercase_extension_is_read(self):
        osz = make_osz(self.dir, name='Loud.OSZ')
        self.assertEqual(len(self.run_rates(osz)), 1)

    def test_output_folder_is_honoured(self):
        osz = make_osz(self.dir)
        out = os.path.join(self.dir, 'out')
        made = core.run([osz], core.Options(rates=[1.2]), outdir=out, log=self.log.append)
        self.assertEqual(os.path.dirname(made[0]), out)

    def test_loose_osz_next_to_other_inputs_still_converts(self):
        """An .osz and a Malody chart in one run both do their own job."""
        from fixtures import write_mc
        osz = make_osz(self.dir)
        mc = write_mc(self.dir, 'chart.mc')
        made = core.run([osz, mc], core.Options(rates=[1.2]), outdir=self.dir,
                        log=self.log.append)
        self.assertEqual(len(made), 2)


if __name__ == '__main__':
    unittest.main()
