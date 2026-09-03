"""Small pieces that the rest leans on."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core
from fixtures import write_mc


class TestNumber(unittest.TestCase):
    def test_never_scientific(self):
        """'%g' turned a timestamp past 999999 into '1.2e+06', which osu! cannot read."""
        for value in (1_000_000, 1_200_000, 2_400_000, 9_876_542.4, 1e9):
            self.assertNotIn('e', core.number(value, integer=False).lower())
            self.assertNotIn('e', core.number(value).lower())

    def test_integers_round(self):
        self.assertEqual(core.number(2000.4), '2000')
        self.assertEqual(core.number(2000.6), '2001')
        self.assertEqual(core.number(-109.6), '-110')

    def test_floats_keep_six_decimals_not_six_digits(self):
        self.assertEqual(core.number(272.72727272727275, integer=False), '272.727273')
        self.assertEqual(core.number(2400000.0, integer=False), '2400000')

    def test_trailing_zeros_are_trimmed(self):
        self.assertEqual(core.number(1.500000, integer=False), '1.5')
        self.assertEqual(core.number(3.0, integer=False), '3')

    def test_zero_never_comes_out_as_minus_zero(self):
        self.assertEqual(core.number(-0.0000001, integer=False), '0')
        self.assertEqual(core.number(-0.0), '0')


class TestSanitize(unittest.TestCase):
    def test_windows_reserved_characters(self):
        self.assertEqual(core.sanitize('a:b?c*d|e"f<g>h/i\\j'), 'a_b_c_d_e_f_g_h_i_j')

    def test_trailing_dots_and_spaces_go(self):
        self.assertEqual(core.sanitize('name. '), 'name')

    def test_empty_gets_a_name(self):
        self.assertEqual(core.sanitize(''), 'Untitled')
        self.assertEqual(core.sanitize('...'), 'Untitled')

    def test_japanese_is_left_alone(self):
        self.assertEqual(core.sanitize('再生 ナナツカゼ'), '再生 ナナツカゼ')


class TestRates(unittest.TestCase):
    def test_the_picker_covers_the_documented_range(self):
        rates = core.selectable_rates()
        self.assertEqual(rates[0], 0.5)
        self.assertEqual(rates[-1], 2.0)
        self.assertEqual(len(rates), 30)

    def test_the_original_speed_is_not_offered(self):
        self.assertNotIn(1.0, core.selectable_rates())

    def test_steps_are_five_hundredths(self):
        rates = core.selectable_rates()
        gaps = {round(b - a, 4) for a, b in zip(rates, rates[1:])}
        self.assertEqual(gaps, {0.05, 0.1})  # 0.1 only where 1.0 was taken out

    def test_options_always_include_the_original(self):
        self.assertEqual(core.Options(rates=[1.2]).rates, [1.0, 1.2])
        self.assertEqual(core.Options(rates=[]).rates, [1.0])
        self.assertEqual(core.Options(rates=[1.2, 1.2]).rates, [1.0, 1.2])

    def test_rate_tags_read_the_way_people_write_them(self):
        self.assertEqual(core.ratetag(1.0), '1')
        self.assertEqual(core.ratetag(1.25), '1.25')
        self.assertEqual(core.ratetag(1.10), '1.1')


class TestTempoFilter(unittest.TestCase):
    def test_a_plain_rate_is_one_stage(self):
        self.assertEqual(core.tempofilter(1.25), 'atempo=1.250000')

    def test_the_stages_multiply_back_to_the_rate(self):
        """A single atempo is only guaranteed to accept 0.5x-2.0x, so wide rates chain."""
        for rate in (0.2, 0.25, 0.5, 1.0, 2.0, 3.0, 4.0, 8.0):
            stages = [float(s.split('=')[1]) for s in core.tempofilter(rate).split(',')]
            product = 1.0
            for s in stages:
                product *= s
            self.assertAlmostEqual(product, rate, places=5, msg=f'{rate}x')
            for s in stages:
                self.assertTrue(0.5 <= s <= 2.0, f'{rate}x produced a stage of {s}')


class TestMapsetName(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = os.path.join(self.tmp.name, 'My Pack')
        os.makedirs(self.folder)

    def charts(self, *songs):
        made = []
        for n, (artist, title) in enumerate(songs):
            path = write_mc(self.folder, f'{n}.mc',
                            meta={'song': {'title': title, 'artist': artist}})
            made.append(core.Chart(path))
        return made, [c.path for c in made]

    def test_one_song_is_named_after_itself(self):
        charts, files = self.charts(('Artist', 'Song'), ('Artist', 'Song'))
        self.assertEqual(core.mapset_name(charts, files), 'Artist - Song')

    def test_several_songs_are_named_after_their_folder(self):
        charts, files = self.charts(('A', 'One'), ('B', 'Two'))
        said = []
        self.assertEqual(core.mapset_name(charts, files, said.append), 'My Pack')
        self.assertTrue(said, 'the choice should be explained')


class TestEncoders(unittest.TestCase):
    def test_every_container_has_an_encoder_that_fits_it(self):
        """Forcing mp3 into an .ogg made ffmpeg fail and the rate silently vanish."""
        self.assertIn('libmp3lame', core.ENCODERS['.mp3'])
        self.assertIn('libvorbis', core.ENCODERS['.ogg'])
        self.assertNotIn('libmp3lame', core.ENCODERS['.ogg'])
        for ext, args in core.ENCODERS.items():
            self.assertTrue(ext.startswith('.'), ext)
            self.assertIn('-c:a', args)


class TestDroppedPaths(unittest.TestCase):
    """The window's drop handler, which has to unpick Tk's brace quoting."""

    @classmethod
    def setUpClass(cls):
        try:
            import gui
        except Exception as e:                       # tkinter missing on this machine
            raise unittest.SkipTest(f'gui not importable: {e}')
        cls.gui = gui

    def test_plain_paths(self):
        self.assertEqual(self.gui.dropped_paths('C:/a.mc C:/b.mcz'), ['C:/a.mc', 'C:/b.mcz'])

    def test_paths_with_spaces_are_braced(self):
        self.assertEqual(self.gui.dropped_paths('{C:/My Songs/a b.mc} C:/c.mcz'),
                         ['C:/My Songs/a b.mc', 'C:/c.mcz'])

    def test_several_braced_paths(self):
        self.assertEqual(self.gui.dropped_paths('{C:/one two/x.mc} {C:/three four/y.mcz}'),
                         ['C:/one two/x.mc', 'C:/three four/y.mcz'])

    def test_a_single_path(self):
        self.assertEqual(self.gui.dropped_paths('C:/solo.mc'), ['C:/solo.mc'])

    def test_nothing_dropped(self):
        self.assertEqual(self.gui.dropped_paths(''), [])


class TestOsuHead(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, text):
        path = os.path.join(self.tmp.name, 'x.osu')
        with open(path, 'w', encoding='utf-8') as fp:
            fp.write(text)
        return path

    def test_reads_the_fields_it_needs(self):
        path = self.write('osu file format v14\n\n[General]\nAudioFilename: a.mp3\n'
                          '\n[Metadata]\nVersion:Insane\nCreator:me\n')
        head = core.osu_head(path)
        self.assertEqual(head['AudioFilename'], 'a.mp3')
        self.assertEqual(head['Version'], 'Insane')
        self.assertEqual(head['Creator'], 'me')
        self.assertIsNone(head['marker'])

    def test_sees_the_stamp(self):
        path = self.write(f'osu file format v14\n{core.marker_line(1.2, "src.osu")}\n'
                          '\n[Metadata]\nVersion:Insane 1.2x\n')
        self.assertIn('rate=1.2x', core.osu_head(path)['marker'])

    def test_a_missing_file_is_empty_not_an_error(self):
        self.assertEqual(core.osu_head(os.path.join(self.tmp.name, 'nope.osu')), {})


if __name__ == '__main__':
    unittest.main()
