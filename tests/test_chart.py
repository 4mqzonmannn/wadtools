"""Reading Malody charts.

Every case here is something that once produced a crash or a silently wrong file.
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core
from fixtures import write_mc, sections_of


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.addCleanup(self.tmp.cleanup)

    def convert(self, path, rate=1.0, **opts):
        """Convert one chart and hand back the .osu it wrote, as sections."""
        job = core.Job(core.Options(rates=[rate], **opts))
        chart = core.Chart(path)
        target = os.path.join(self.dir, f'out {rate}.osu')
        chart.write(target, rate, 'song.mp3', opts.get('tags', ''))
        return chart, sections_of(target), target


class TestBeatFormat(Sandbox):
    def test_zero_denominator_does_not_crash(self):
        """Malody writes the denominator as 0 whenever the numerator is 0."""
        path = write_mc(self.dir, 'zero.mc', note=[
            {'beat': [4, 0, 0], 'column': 0},
            {'beat': [8, 0, 0], 'column': 1},
            {'beat': [0, 0, 1], 'sound': 'song.mp3', 'offset': 0, 'type': 1},
        ])
        chart = core.Chart(path)
        self.assertEqual(len(chart.objects), 2)
        # 120 BPM: beat 4 lands at 2000ms, beat 8 at 4000ms.
        self.assertAlmostEqual(chart.objects[0][1], 2000, places=3)
        self.assertAlmostEqual(chart.objects[1][1], 4000, places=3)

    def test_fraction_beats(self):
        path = write_mc(self.dir, 'frac.mc', note=[
            {'beat': [1, 1, 2], 'column': 0},          # beat 1.5 -> 750ms
            {'beat': [0, 0, 1], 'sound': 'song.mp3', 'offset': 0, 'type': 1},
        ])
        chart = core.Chart(path)
        self.assertAlmostEqual(chart.objects[0][1], 750, places=3)


class TestScrollVelocity(Sandbox):
    def test_scale_key_is_read(self):
        """Current Malody calls it "scale"; only reading "scroll" raised KeyError."""
        path = write_mc(self.dir, 'sv.mc', effect=[
            {'beat': [0, 0, 0], 'scale': 1.5},
            {'beat': [1, 0, 0], 'scale': 0.5},
        ])
        chart = core.Chart(path)
        green = [p for p in chart.points if p[1] == 1]
        self.assertEqual([p[2] for p in green], [1.5, 0.5])

    def test_scroll_key_still_works(self):
        path = write_mc(self.dir, 'old.mc', effect=[
            {'beat': [0, 0, 0], 'scroll': 2.0},
            {'beat': [4, 0, 0], 'scroll': 1.0},
        ])
        chart = core.Chart(path)
        green = [p for p in chart.points if p[1] == 1]
        self.assertEqual([p[2] for p in green], [2.0, 1.0])

    def green_times(self, chart):
        return [round(p[0], 4) for p in chart.points if p[1] == 1]

    def test_effect_uses_a_bar_beat_48th_grid(self):
        """The carry runs [0,3,47] -> [1,0,0], so it is bar / beat / 48th, not a fraction.

        The giveaway is that a fraction reading runs backwards here: 1/12 comes out
        larger than 1/24 even though the second point is later in the song."""
        path = write_mc(self.dir, 'grid.mc', effect=[
            {'beat': [0, 0, 0], 'scale': 1.0},     # bar 0 beat 0        -> beat 0
            {'beat': [0, 1, 12], 'scale': 1.1},    # bar 0 beat 1 +12/48 -> beat 1.25
            {'beat': [0, 1, 24], 'scale': 1.2},    # bar 0 beat 1 +24/48 -> beat 1.5
            {'beat': [1, 0, 0], 'scale': 1.3},     # the carry into bar 1 -> beat 4
        ])
        chart = core.Chart(path)                   # 120 BPM, so a beat is 500ms
        self.assertEqual(self.green_times(chart), [0.0, 625.0, 750.0, 2000.0])

    def test_a_fraction_effect_is_still_read_as_a_fraction(self):
        """Older charts really do use [beat, numerator, denominator] here."""
        path = write_mc(self.dir, 'oldgrid.mc', effect=[
            {'beat': [0, 0, 1], 'scale': 1.0},     # beat 0
            {'beat': [4, 1, 2], 'scale': 1.1},     # beat 4.5
            {'beat': [8, 0, 1], 'scale': 1.2},     # beat 8
        ])
        chart = core.Chart(path)
        self.assertEqual(self.green_times(chart), [0.0, 2250.0, 4000.0])

    def test_sv_is_clamped_to_what_mania_honours(self):
        path = write_mc(self.dir, 'clamp.mc', effect=[
            {'beat': [0, 0, 0], 'scale': 50.0},
            {'beat': [1, 0, 0], 'scale': 0.0001},
            {'beat': [2, 0, 0], 'scale': -2.0},
        ])
        chart = core.Chart(path)
        values = [p[2] for p in chart.points if p[1] == 1]
        self.assertEqual(values, [10, 0.01, 2.0])

    def test_repeated_sv_values_are_collapsed(self):
        path = write_mc(self.dir, 'dupe.mc',
                        effect=[{'beat': [0, b, 0], 'scale': 1.2} for b in range(4)])
        chart = core.Chart(path)
        self.assertEqual(len([p for p in chart.points if p[1] == 1]), 1)


class TestTiming(Sandbox):
    def test_multiple_bpm_sections(self):
        path = write_mc(self.dir, 'bpm.mc',
                        time=[{'beat': [0, 0, 1], 'bpm': 120},
                              {'beat': [4, 0, 1], 'bpm': 240}],
                        note=[{'beat': [4, 0, 1], 'column': 0},
                              {'beat': [8, 0, 1], 'column': 1},
                              {'beat': [0, 0, 1], 'sound': 'song.mp3', 'offset': 0, 'type': 1}])
        chart = core.Chart(path)
        # 4 beats at 120 = 2000ms, then 4 beats at 240 = another 1000ms.
        self.assertAlmostEqual(chart.objects[0][1], 2000, places=3)
        self.assertAlmostEqual(chart.objects[1][1], 3000, places=3)

    def test_notes_are_not_dropped_in_a_later_bpm_section(self):
        """The old build tested notes against a time computed from the wrong section."""
        path = write_mc(self.dir, 'keep.mc',
                        time=[{'beat': [0, 0, 1], 'bpm': 300},
                              {'beat': [2, 0, 1], 'bpm': 60}],
                        note=[{'beat': [b, 0, 1], 'column': b % 4} for b in range(1, 12)]
                             + [{'beat': [0, 0, 1], 'sound': 'song.mp3', 'offset': 0, 'type': 1}])
        chart = core.Chart(path)
        self.assertEqual(len(chart.objects), 11)
        self.assertEqual(chart.early, 0)

    def test_audio_offset_shifts_everything(self):
        path = write_mc(self.dir, 'offset.mc', note=[
            {'beat': [4, 0, 1], 'column': 0},
            {'beat': [0, 0, 1], 'sound': 'song.mp3', 'offset': 500, 'type': 1},
        ])
        chart = core.Chart(path)
        self.assertAlmostEqual(chart.objects[0][1], 2000 - 500, places=3)

    def test_notes_before_the_audio_are_reported(self):
        path = write_mc(self.dir, 'early.mc', note=[
            {'beat': [0, 0, 1], 'column': 0},
            {'beat': [4, 0, 1], 'column': 1},
            {'beat': [0, 0, 1], 'sound': 'song.mp3', 'offset': 500, 'type': 1},
        ])
        chart = core.Chart(path)
        self.assertEqual(chart.early, 1)
        self.assertEqual(len(chart.objects), 1)


class TestRejects(Sandbox):
    def test_non_key_mode(self):
        path = write_mc(self.dir, 'taiko.mc', meta={'mode': 4})
        with self.assertRaises(core.Skipped):
            core.Chart(path)

    def test_missing_key_count(self):
        path = write_mc(self.dir, 'nokeys.mc', meta={'mode_ext': {}})
        with self.assertRaises(core.Skipped):
            core.Chart(path)

    def test_non_positive_bpm(self):
        path = write_mc(self.dir, 'zerobpm.mc', time=[{'beat': [0, 0, 1], 'bpm': 0}])
        with self.assertRaises(core.Skipped):
            core.Chart(path)


class TestOutput(Sandbox):
    def test_hit_objects_and_holds(self):
        path = write_mc(self.dir, 'plain.mc')
        _, out, _ = self.convert(path)
        objects = [l for l in out['HitObjects'] if l.strip()]
        self.assertEqual(len(objects), 4)
        holds = [l for l in objects if int(l.split(',')[3]) & 128]
        self.assertEqual(len(holds), 1)
        # The hold runs beat 4 -> 6, which at 120 BPM is 2000ms -> 3000ms.
        self.assertEqual(holds[0].split(',')[2], '2000')
        self.assertEqual(holds[0].split(',')[5].split(':')[0], '3000')

    def test_columns_are_spread_over_the_playfield(self):
        path = write_mc(self.dir, 'cols.mc')
        _, out, _ = self.convert(path)
        xs = [int(l.split(',')[0]) for l in out['HitObjects'] if l.strip()]
        self.assertEqual(sorted(xs), [64, 192, 320, 448])

    def test_timing_points_are_in_order(self):
        path = write_mc(self.dir, 'order.mc',
                        time=[{'beat': [0, 0, 1], 'bpm': 120},
                              {'beat': [8, 0, 1], 'bpm': 180}],
                        effect=[{'beat': [1, 0, 0], 'scale': 1.5},
                                {'beat': [3, 0, 0], 'scale': 0.7}])
        _, out, _ = self.convert(path)
        times = [float(l.split(',')[0]) for l in out['TimingPoints'] if l.strip()]
        self.assertEqual(times, sorted(times))

    def test_metadata(self):
        path = write_mc(self.dir, 'meta.mc')
        _, out, _ = self.convert(path, tags='some tags')
        fields = dict(l.split(':', 1) for l in out['Metadata'] if ':' in l)
        self.assertEqual(fields['Title'], 'Song')
        self.assertEqual(fields['TitleUnicode'], '曲')
        self.assertEqual(fields['ArtistUnicode'], 'アーティスト')
        self.assertEqual(fields['Tags'], 'some tags')
        self.assertEqual(fields['Source'], '')

    def test_mania_mode_and_key_count(self):
        path = write_mc(self.dir, 'k7.mc', meta={'mode_ext': {'column': 7}})
        _, out, _ = self.convert(path)
        self.assertIn('Mode: 3', out['General'])
        self.assertIn('CircleSize:7', out['Difficulty'])


class TestRateScaling(Sandbox):
    def test_times_and_bpm_scale(self):
        path = write_mc(self.dir, 'rate.mc')
        _, base, _ = self.convert(path, 1.0)
        _, fast, _ = self.convert(path, 1.25)

        def first_note(sections):
            return int([l for l in sections['HitObjects'] if l.strip()][0].split(',')[2])

        def bpm(sections):
            red = [l for l in sections['TimingPoints']
                   if l.strip() and l.split(',')[6] == '1'][0]
            return 60000 / float(red.split(',')[1])

        self.assertEqual(first_note(fast), int(first_note(base) / 1.25))
        self.assertAlmostEqual(bpm(fast), bpm(base) * 1.25, places=6)

    def test_note_count_survives_every_rate(self):
        path = write_mc(self.dir, 'count.mc')
        wanted = len([l for l in self.convert(path, 1.0)[1]['HitObjects'] if l.strip()])
        for rate in (0.5, 0.75, 1.1, 1.5, 2.0):
            got = len([l for l in self.convert(path, rate)[1]['HitObjects'] if l.strip()])
            self.assertEqual(got, wanted, f'{rate}x lost notes')

    def test_sv_values_are_left_alone(self):
        """A green line is relative to the red line above it, so a rate must not touch it."""
        path = write_mc(self.dir, 'sv.mc', effect=[{'beat': [1, 0, 0], 'scale': 1.5}])
        for rate in (0.5, 1.0, 2.0):
            _, out, _ = self.convert(path, rate)
            green = [l for l in out['TimingPoints'] if l.strip() and l.split(',')[6] == '0']
            self.assertEqual(green[0].split(',')[1], '-66.666667')

    def test_rate_difficulties_are_stamped(self):
        path = write_mc(self.dir, 'mark.mc')
        _, base, _ = self.convert(path, 1.0)
        _, fast, target = self.convert(path, 1.2)
        with open(target, encoding='utf-8') as fp:
            text = fp.read()
        self.assertIn(core.MARKER, text)
        self.assertIn('rate=1.2x', text)

    def test_the_original_speed_is_not_stamped(self):
        path = write_mc(self.dir, 'nomark.mc')
        _, _, target = self.convert(path, 1.0)
        with open(target, encoding='utf-8') as fp:
            self.assertNotIn(core.MARKER, fp.read())

    def test_version_carries_the_rate(self):
        path = write_mc(self.dir, 'ver.mc')
        chart = core.Chart(path)
        self.assertTrue(chart.diffname(1.0).endswith('[Normal].osu'))
        self.assertTrue(chart.diffname(1.25).endswith('[Normal 1.25x].osu'))


if __name__ == '__main__':
    unittest.main()
