"""Rating a beatmap that is already in the Songs folder."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core
from fixtures import write_osu, sections_of


class Rated(unittest.TestCase):
    RATE = 0.5

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.addCleanup(self.tmp.cleanup)
        self.source = write_osu(self.dir)
        self.job = core.Job(core.Options(rates=[self.RATE]))
        self.made = core.rate_osu(self.source, self.RATE, self.job)
        self.before = sections_of(self.source)
        self.after = sections_of(self.made)

    def lines(self, section, of='after'):
        return [l for l in getattr(self, of)[section] if l.strip()]


class TestNumbers(Rated):
    def test_no_scientific_notation_on_long_maps(self):
        """A timestamp past 999999 used to come out as 1.2e+06, which osu! cannot read."""
        for section in ('TimingPoints', 'HitObjects', 'Events'):
            for stored in self.lines(section):
                self.assertNotIn('e+', stored.lower(), f'{section}: {stored}')

    def test_hit_object_times_scale(self):
        before = [int(l.split(',')[2]) for l in self.lines('HitObjects', 'before')]
        after = [int(l.split(',')[2]) for l in self.lines('HitObjects')]
        self.assertEqual(after, [int(t / self.RATE) for t in before])

    def test_hold_and_spinner_ends_scale(self):
        hold = [l for l in self.lines('HitObjects') if int(l.split(',')[3]) & 128][0]
        spin = [l for l in self.lines('HitObjects') if int(l.split(',')[3]) & 8][0]
        self.assertEqual(hold.split(',')[5].split(':')[0], '2800000')
        self.assertEqual(spin.split(',')[5], '3200000')

    def test_red_line_beat_length_scales_and_green_line_does_not(self):
        red = [l for l in self.lines('TimingPoints') if l.split(',')[6] == '1'][0]
        green = [l for l in self.lines('TimingPoints') if l.split(',')[6] == '0'][0]
        self.assertEqual(red.split(',')[0], '2400000')
        self.assertAlmostEqual(float(red.split(',')[1]), 272.72727272727275 / self.RATE, places=4)
        self.assertEqual(green.split(',')[1], '-125')

    def test_object_positions_are_untouched(self):
        before = [l.split(',')[:2] for l in self.lines('HitObjects', 'before')]
        after = [l.split(',')[:2] for l in self.lines('HitObjects')]
        self.assertEqual(after, before)

    def test_preview_time_scales(self):
        general = dict(l.split(':', 1) for l in self.lines('General') if ':' in l)
        self.assertEqual(general['PreviewTime'].strip(), '1200000')


class TestEvents(Rated):
    def find(self, prefix):
        return [l for l in self.lines('Events') if l.lstrip(' _').startswith(prefix)]

    def test_break_scales(self):
        self.assertEqual(self.find('2,')[0], '2,1200000,1320000')

    def test_video_offset_scales(self):
        self.assertEqual(self.find('Video,')[0], 'Video,2400000,"v.mp4"')

    def test_sprite_commands_scale(self):
        self.assertEqual(self.find('F,')[0].strip(), 'F,0,1200000,1320000,0,1')

    def test_empty_end_time_is_preserved(self):
        self.assertEqual(self.find('M,')[0].strip(), 'M,0,1200000,,320,240')

    def test_loop_start_scales_but_the_count_does_not(self):
        self.assertEqual(self.find('L,')[0].strip(), 'L,2400000,4')

    def test_trigger_times_scale(self):
        self.assertEqual(self.find('T,')[0].strip(), 'T,HitSoundClap,1200000,1800000')

    def test_animation_frame_delay_scales(self):
        self.assertEqual(self.find('Animation,')[0].split(',')[7], '200')

    def test_storyboard_sample_time_scales(self):
        self.assertEqual(self.find('Sample,')[0], 'Sample,2400000,0,"hit.wav",70')

    def test_background_is_untouched(self):
        self.assertIn('0,0,"bg.jpg",0,0', self.lines('Events'))


class TestMetadata(Rated):
    def fields(self):
        return dict(l.split(':', 1) for l in self.lines('Metadata') if ':' in l)

    def test_version_gains_the_rate(self):
        self.assertEqual(self.fields()['Version'], 'Normal 0.5x')

    def test_beatmap_id_is_cleared_but_the_set_is_kept(self):
        self.assertEqual(self.fields()['BeatmapID'], '0')
        self.assertEqual(self.fields()['BeatmapSetID'], '999')

    def test_tags_are_kept_when_the_box_is_empty(self):
        self.assertEqual(self.fields()['Tags'], 'original tags')

    def test_tags_are_replaced_when_the_box_is_filled(self):
        job = core.Job(core.Options(rates=[1.2], tags='mine'))
        made = core.rate_osu(self.source, 1.2, job)
        fields = dict(l.split(':', 1) for l in sections_of(made)['Metadata'] if ':' in l)
        self.assertEqual(fields['Tags'], 'mine')

    def test_the_copy_is_stamped(self):
        with open(self.made, encoding='utf-8') as fp:
            self.assertIn(core.MARKER, fp.read())

    def test_the_original_is_left_alone(self):
        with open(self.source, encoding='utf-8') as fp:
            text = fp.read()
        self.assertNotIn(core.MARKER, text)
        self.assertIn('Version:Normal\n', text)
        self.assertIn('BeatmapID:12345', text)

    def test_file_is_named_the_way_osu_expects(self):
        self.assertEqual(os.path.basename(self.made),
                         'Artist - Song (mapper) [Normal 0.5x].osu')


class TestEveryRate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = write_osu(self.tmp.name)

    def test_nothing_is_lost_at_any_rate(self):
        wanted = len([l for l in sections_of(self.source)['HitObjects'] if l.strip()])
        for rate in (0.5, 0.75, 1.05, 1.4, 2.0):
            job = core.Job(core.Options(rates=[rate]))
            made = core.rate_osu(self.source, rate, job)
            out = sections_of(made)
            self.assertEqual(len([l for l in out['HitObjects'] if l.strip()]), wanted)
            for stored in out['TimingPoints'] + out['HitObjects']:
                self.assertNotIn('e+', stored.lower())


if __name__ == '__main__':
    unittest.main()
