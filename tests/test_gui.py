"""The window itself, driven the way a person would, against a throwaway Songs folder."""

import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core
from fixtures import write_mc, write_osu, OSU


class Window(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        import gui
        import ui
        self.gui, self.ui = gui, ui
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.songs = os.path.join(self.tmp.name, 'Songs')
        self.mapset = os.path.join(self.songs, '1 Artist - Song')
        os.makedirs(self.mapset)
        write_osu(self.mapset, 'a [Easy].osu', OSU.replace('Version:Normal', 'Version:Easy'))
        write_osu(self.mapset, 'b [Hard].osu', OSU.replace('Version:Normal', 'Version:Hard'))
        os.makedirs(os.path.join(self.songs, '2 Other - Thing'))
        self.saved = {}
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f'no display ({e})')
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda *a: self.errors.append(a[1])
        for patch in (mock.patch.object(gui, 'load_settings', lambda: {'songsdir': self.songs}),
                      mock.patch.object(gui, 'save_settings', self.saved.update),
                      mock.patch.object(gui.analysis, 'DAN', ''),
                      mock.patch.object(core, 'findffmpeg', lambda saved='': None),
                      mock.patch.object(core, 'FFMPEG', None),
                      mock.patch.object(gui.App, 'nag_ffmpeg', lambda _: None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.app = gui.App(self.root)

    def until(self, ready, seconds=10):
        end = time.time() + seconds
        while not ready():
            self.assertLess(time.time(), end, 'gave up waiting')
            self.root.update()
            time.sleep(.005)
        self.root.update()
        self.assertEqual(self.errors, [])

    def tab(self, name):
        self.app.tab.set(name)
        self.app.show_tab()

    def pick(self, *diffs):
        self.tab('songs')
        self.app.mapsets.selection_set(self.app.shown.index('1 Artist - Song'))
        self.app.show_difficulties()
        for n in diffs:
            self.app.diffs.selection_set(n)
        self.app.refresh_rates()

    def run_it(self):
        self.app.start()
        self.assertTrue(self.app.running())
        self.until(lambda: self.app.worker is None)

    def test_rating_then_cleaning_up(self):
        app = self.app
        self.pick(0, 1)
        app.strip.set([1.2, .8])
        self.assertEqual(app.headline.cget('text'), '4 new difficulties')
        self.run_it()
        self.assertEqual(len(app.created), 4)
        self.assertEqual(app.headline.cget('text'), 'Created 4 files')
        self.assertEqual(len(app.diffpaths), 6)             #listed without a reload
        self.assertEqual(len(app.diffs.curselection()), 2)  #and still picked
        self.assertEqual(self.saved['rates'], [.8, 1.2])

        self.tab('clean')
        self.until(lambda: len(app.generated) == 4)
        app.made.select_all()
        app.delete_generated()
        ask = [w for w in self.root.winfo_children() if isinstance(w, self.ui.Ask)][0]
        self.assertEqual(len(os.listdir(self.mapset)), 6)   #nothing goes before the answer
        for w in self.walk(ask):
            if isinstance(w, self.ui.Button) and w.kind == 'danger':
                w.press()
                break
        self.until(lambda: not app.generated)
        self.assertEqual(sorted(os.listdir(self.mapset)), ['a [Easy].osu', 'b [Hard].osu'])

    def walk(self, widget):
        yield widget
        for child in widget.winfo_children():
            yield from self.walk(child)

    def test_rating_to_a_bpm(self):
        app = self.app
        self.pick(0)
        app.ratemode.set('bpm')
        app.show_ratemode()
        app.bpm_from.set('200')
        app.bpm_to.set('240')
        app.bpm_step.set('20')                              #220 is what it already is
        self.assertEqual(app.headline.cget('text'), '2 new difficulties')
        self.run_it()
        self.assertEqual(sorted(core.osu_info(p)['version'] for p in app.created), ['Easy 200bpm', 'Easy 240bpm'])

    def test_converting_dropped_files(self):
        app = self.app
        folder = os.path.join(self.tmp.name, 'my charts')
        os.makedirs(folder)
        write_mc(folder, 'one.mc')
        with open(os.path.join(folder, 'notes.txt'), 'w') as fp:
            fp.write('not a chart')
        app.on_drop(mock.Mock(data='{' + folder + '}'))
        self.assertEqual([os.path.basename(f) for f in app.files.get_items()], ['one.mc'])
        self.run_it()
        self.assertTrue(app.created[0].endswith('.osz'))

        app.remove_file(0)
        self.assertEqual(app.files.get_items(), [])

    def test_convert_with_nothing_picked_says_so(self):
        self.app.start()
        self.assertFalse(self.app.running())
        self.assertEqual(self.app.headline.cget('text'), 'Add some files first')
        self.pick()
        self.app.start()
        self.assertEqual(self.app.headline.cget('text'), 'Pick a difficulty first')

    def test_searching_keeps_the_picked_mapset(self):
        self.pick(1)
        self.app.filter.set('nothing like it')
        self.assertEqual(self.app.shown, [])
        self.app.filter.set('SONG artist')
        self.assertEqual(self.app.shown, ['1 Artist - Song'])
        self.assertEqual(self.app.mapsets.curselection(), (0,))
        self.assertEqual(self.app.diffs.curselection(), (1,))

    def test_following_osu(self):
        self.app.filter.set('thing')
        self.app.follow.set(True)
        self.app.osu_seen({'folder': '1 Artist - Song', 'file': 'b [Hard].osu'})
        self.assertEqual(self.app.current, '1 Artist - Song')
        self.assertEqual(self.app.diffs.curselection(), (1,))

    def test_animations_settle_on_what_is_picked(self):
        self.root.deiconify()
        self.tab('songs')
        app = self.app
        self.until(lambda: app.strip.winfo_viewable())
        for motion in (True, False):
            with mock.patch.object(self.ui, 'MOTION', motion):
                #Changed again and again before any fade is over.
                for rates in ([.8, .9], [1.1], [1.2, 1.3], []):
                    app.strip.set(rates)
                    self.root.update()
                app.strip.set([1.1, 1.5])
                lit = lambda: {k[1] for k, v in app.strip.levels.items() if k[0] == 'on' and v == 1}
                self.until(lambda: lit() == {'1.10x', '1.50x'} and
                           sum(v for k, v in app.strip.levels.items() if k[0] == 'on') == 2)
                app.hero.analysis(5.0, '', '', [1, 2])
                app.hero.analysis(3.0, 'x', '', [2, 1])
                app.hero.analysis(3.0, 'y', '', [2, 1])
                self.until(lambda: (app.hero.rolling, app.hero.grown) == (3.0, 1.0))
                app.progress.set(.2)
                app.progress.set(.6)
                self.until(lambda: app.progress.part == .6)
                app.progress.set(None)
                self.assertIsNone(app.progress.part)
                app.strip.set([])
                app.hero.analysis()

    def test_analysis_reaches_the_window(self):
        from test_analysis import mania
        for name in ('a [Easy].osu', 'b [Hard].osu'):
            write_osu(self.mapset, name, mania(150, seed=len(name)))
        self.tab('songs')
        app = self.app
        app.mapsets.selection_set(0)
        app.show_difficulties()
        app.diffs.selection_set(0)
        app.refresh_rates()
        self.until(lambda: 1.5 in app.strip.stars and app.hero.facts[2])
        self.assertGreater(app.strip.stars[1.5], app.hero.facts[0])
        app.strip._hover(app.strip.rates.index(1.2))
        self.until(lambda: app.analyst.get(app.artpath, 'dan', 1.2) is not None)
        self.until(lambda: app.detail.cget('text').startswith('1.2x'))
        self.assertEqual(app.detail.cget('text').split()[1][0], '★')
        self.assertNotIn('…', app.detail.cget('text'))
        app.strip._hover(None)
        self.assertFalse(app.detail.cget('text').startswith('1.2x'))
        app.diffs.select_all()
        app.refresh_rates()
        self.assertIsNone(app.hero.facts[0])


class TestInfo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_info(self):
        info = core.osu_info(write_osu(self.tmp.name, text=OSU.replace('[Metadata]', 'Mode: 3\n\n[Metadata]')))
        self.assertEqual((info['title'], info['version'], info['kind'], info['length'], info['made']),
                         ('Song', 'Normal', '4K', 1600000, False))
        self.assertAlmostEqual(info['bpm'], 220)

    def test_background(self):
        path = write_osu(self.tmp.name)
        self.assertEqual(core.osu_background(path), '')     #named, but not there
        picture = os.path.join(self.tmp.name, 'bg.jpg')
        open(picture, 'w').close()
        self.assertEqual(core.osu_background(path), picture)


if __name__ == '__main__':
    unittest.main()
