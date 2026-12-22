"""Rate difficulties aimed at a BPM rather than a speed."""

import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core
from fixtures import write_mc, write_osu, sections_of, OSU


def red_lines(sections):
    return [l for l in sections['TimingPoints'] if l.strip() and l.split(',')[6] == '1']


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.addCleanup(self.tmp.cleanup)
        self.log = []
        patch = mock.patch.object(core, 'FFMPEG', None)
        patch.start()
        self.addCleanup(patch.stop)


class TestMainBpm(unittest.TestCase):
    def test_a_single_bpm_is_the_answer(self):
        self.assertEqual(core.main_bpm([(0, 150)], 60000), 150)

    def test_the_bpm_held_longest_wins_not_the_first(self):
        #10 s at 100, then 50 s at 200.
        self.assertEqual(core.main_bpm([(0, 100), (10000, 200)], 60000), 200)

    def test_time_after_the_last_note_does_not_count(self):
        #A long 300bpm outro past the last note must not outweigh the chart itself.
        self.assertEqual(core.main_bpm([(0, 180), (30000, 300)], 31000), 180)

    def test_a_tie_goes_to_the_first(self):
        self.assertEqual(core.main_bpm([(0, 120), (1000, 240)], 2000), 120)

    def test_the_same_bpm_in_pieces_adds_up(self):
        #150 for 2+2 s beats 200 for 3 s, even though 200 is the longest single stretch.
        reds = [(0, 150), (2000, 200), (5000, 150)]
        self.assertEqual(core.main_bpm(reds, 7000), 150)

    def test_nothing_to_measure(self):
        self.assertIsNone(core.main_bpm([]))
        self.assertEqual(core.main_bpm([(0, 175)]), 175)


class TestTargets(unittest.TestCase):
    def test_bpm_becomes_a_rate_over_the_charts_own_bpm(self):
        opts = core.Options(bpms=[150, 240])
        self.assertEqual(opts.targets(120),
                         [(1.0, '', None), (1.25, ' 150bpm', 150), (2.0, ' 240bpm', 240)])

    def test_the_bpm_the_chart_is_already_at_is_skipped(self):
        log = []
        found = core.Options(bpms=[120, 180]).targets(120, log.append, 'x.mc')
        self.assertEqual([s for _, s, _ in found], ['', ' 180bpm'])
        self.assertTrue(any('already 120bpm' in m for m in log))

    def test_a_rate_out_of_range_is_skipped(self):
        log = []
        found = core.Options(bpms=[900]).targets(100, log.append)
        self.assertEqual(found, [(1.0, '', None)])
        self.assertTrue(any('9x' in m for m in log))

    def test_rates_and_bpms_together(self):
        found = core.Options(rates=[1.1], bpms=[200]).targets(100)
        self.assertEqual([s for _, s, _ in found], ['', ' 1.1x', ' 200bpm'])

    def test_no_bpm_to_measure_keeps_the_rates(self):
        log = []
        found = core.Options(rates=[1.1], bpms=[200]).targets(None, log.append)
        self.assertEqual([s for _, s, _ in found], ['', ' 1.1x'])
        self.assertTrue(log)

    def test_wants_more(self):
        self.assertFalse(core.Options().wants_more())
        self.assertTrue(core.Options(rates=[1.2]).wants_more())
        self.assertTrue(core.Options(bpms=[200]).wants_more())


class TestMalody(Sandbox):
    def test_chart_reports_its_main_bpm(self):
        path = write_mc(self.dir, 'multi.mc',
                        time=[{'beat': [0, 0, 1], 'bpm': 100}, {'beat': [2, 0, 1], 'bpm': 200}],
                        note=[{'beat': [1, 0, 1], 'column': 0},
                              {'beat': [40, 0, 1], 'column': 1},
                              {'beat': [0, 0, 1], 'sound': 'song.mp3', 'offset': 0, 'type': 1}])
        self.assertEqual(core.Chart(path).bpm, 200)

    def test_converting_to_a_bpm(self):
        path = write_mc(self.dir, 'chart.mc')       #120bpm
        made = core.run([path], core.Options(bpms=[240], compress=False),
                        outdir=self.dir, log=self.log.append)
        fast = [p for p in made if p.endswith(' 240bpm.osu')]
        self.assertEqual(len(fast), 1, made)

        out = sections_of(fast[0])
        self.assertEqual(float(red_lines(out)[0].split(',')[1]), 250)     #60000 / 240
        self.assertIn('Version:Normal 240bpm', out['Metadata'])
        with open(fast[0], encoding='utf-8') as fp:
            head = fp.read(300)
        self.assertIn('rate=2x', head)
        self.assertIn('bpm=240', head)

    def test_packed_name_carries_the_bpm(self):
        path = write_mc(self.dir, 'chart.mc')
        made = core.run([path], core.Options(bpms=[150]), outdir=self.dir, log=self.log.append)
        with zipfile.ZipFile(made[0]) as z:
            self.assertIn('Artist - Song (mapper) [Normal 150bpm].osu', z.namelist())


class TestExisting(Sandbox):
    #The fixture's red line is 272.727 ms, i.e. 220bpm.
    def test_osu_bpm(self):
        self.assertAlmostEqual(core.osu_bpm(core.read_osu(write_osu(self.dir))), 220, places=6)

    def test_rating_an_existing_map_to_a_bpm(self):
        source = write_osu(self.dir)
        made = core.run_rates([source], core.Options(bpms=[176]), log=self.log.append)
        self.assertEqual(len(made), 1, self.log)
        self.assertTrue(made[0].endswith('[Normal 176bpm].osu'))

        out = sections_of(made[0])
        self.assertAlmostEqual(60000 / float(red_lines(out)[0].split(',')[1]), 176, places=3)
        hit = [l for l in out['HitObjects'] if l.strip()][0]
        self.assertEqual(hit.split(',')[2], str(int(1200000 / 0.8)))

    def test_each_difficulty_gets_its_own_rate(self):
        fast = write_osu(self.dir)
        slow = write_osu(self.dir, 'Artist - Song (mapper) [Slow].osu',
                         OSU.replace('272.72727272727275', '600')     #100bpm
                            .replace('Version:Normal', 'Version:Slow'))
        made = core.run_rates([fast, slow], core.Options(bpms=[200]), log=self.log.append)
        self.assertEqual(len(made), 2, self.log)
        for path in made:
            bpm = 60000 / float(red_lines(sections_of(path))[0].split(',')[1])
            self.assertAlmostEqual(bpm, 200, places=3, msg=path)

    def test_osz_to_a_bpm(self):
        osz = os.path.join(self.dir, 'Artist - Song.osz')
        with zipfile.ZipFile(osz, 'w') as z:
            z.writestr('Artist - Song (mapper) [Normal].osu', OSU)
            z.writestr('song.mp3', b'not really audio')
        made = core.run([osz], core.Options(bpms=[110]), log=self.log.append)
        with zipfile.ZipFile(made[0]) as z:
            self.assertIn('Artist - Song (mapper) [Normal 110bpm].osu', z.namelist())

    def test_cleanup_finds_bpm_difficulties_by_their_stamp(self):
        songs = os.path.join(self.dir, 'Songs')
        mapset = os.path.join(songs, '1 Artist - Song')
        os.makedirs(mapset)
        source = write_osu(mapset)
        core.run_rates([source], core.Options(bpms=[176]), log=self.log.append)
        found = core.find_generated(songs)
        self.assertEqual([g.version for g in found], ['Normal 176bpm'])
        self.assertTrue(found[0].marked)
        self.assertEqual(found[0].rate, 0.8)

    def test_a_mappers_own_bpm_named_difficulty_is_not_swept_up(self):
        songs = os.path.join(self.dir, 'Songs')
        mapset = os.path.join(songs, '1 Artist - Song')
        os.makedirs(mapset)
        write_osu(mapset, 'Artist - Song (mapper) [4K 180bpm].osu',
                  OSU.replace('Version:Normal', 'Version:4K 180bpm'))
        self.assertEqual(core.find_generated(songs), [])


if __name__ == '__main__':
    unittest.main()
