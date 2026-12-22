"""Mapsets and osu! processes that used to defeat rating an existing beatmap."""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core
from fixtures import write_osu, OSU


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.songs = self.tmp.name
        patch = mock.patch.object(core, 'FFMPEG', None)
        patch.start()
        self.addCleanup(patch.stop)

    def mapset(self, name):
        folder = os.path.join(self.songs, name)
        os.makedirs(folder)
        return folder

    def rate(self, source, rate=0.95):
        return core.rate_osu(source, rate, core.Job(core.Options(rates=[rate])))


class TestBrackets(Folder):
    NAME = '1939725 [Kyoro] - Mochio-'

    def test_difficulties_are_listed(self):
        folder = self.mapset(self.NAME)
        source = write_osu(folder)
        self.assertEqual(core.files_in(folder, '*.osu'), [source])

    def test_cleanup_finds_them_and_keeps_audio_still_in_use(self):
        folder = self.mapset(self.NAME)
        source = write_osu(folder)
        first, second = self.rate(source, 1.2), self.rate(source, 1.4)
        found = core.find_generated(self.songs)
        self.assertEqual(sorted(g.path for g in found), sorted([first, second]))

        shared = os.path.join(folder, 'song.mp3')       #no ffmpeg, so every rate uses it
        open(shared, 'wb').close()
        core.delete_generated(found, log=lambda m: None)
        self.assertTrue(os.path.isfile(shared), 'the original still plays it')


class TestLongNames(Folder):
    def long_source(self, version='V' * 120):
        folder = self.mapset('m' * max(1, 200 - len(self.songs)))
        text = OSU.replace('Version:Normal', f'Version:{version}')
        return write_osu(folder, 'short.osu', text)

    def test_the_rate_file_fits_and_keeps_its_rate(self):
        made = self.rate(self.long_source())
        self.assertTrue(os.path.isfile(made))
        self.assertLessEqual(len(os.path.abspath(made)), core.MAX_PATH)
        self.assertTrue(made.endswith(' 0.95x].osu'), made)

    def test_the_difficulty_name_inside_is_not_cut(self):
        made = self.rate(self.long_source())
        self.assertEqual(core.osu_head(made)['Version'], 'V' * 120 + ' 0.95x')

    def test_names_differing_only_past_the_cut_stay_apart(self):
        source = self.long_source('V' * 120 + 'a')
        other = write_osu(os.path.dirname(source), 'other.osu',
                          OSU.replace('Version:Normal', 'Version:' + 'V' * 120 + 'b'))
        self.assertNotEqual(self.rate(source), self.rate(other))

    def test_the_same_difficulty_lands_on_the_same_file(self):
        source = self.long_source()
        self.assertEqual(self.rate(source), self.rate(source))

    def test_a_short_name_is_left_alone(self):
        made = self.rate(write_osu(self.mapset('set')))
        self.assertEqual(os.path.basename(made), 'Artist - Song (mapper) [Normal 0.95x].osu')


class TestReload(Folder):
    """Reload rebuilt the lists and left nothing selected."""

    def window(self, selection=None):
        import tkinter as tk
        import gui
        folder = self.mapset('1 Artist - Song')
        write_osu(folder, 'a [Easy].osu')
        write_osu(folder, 'b [Hard].osu')
        try:
            root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f'no display ({e})')
        self.addCleanup(root.destroy)
        root.withdraw()
        for patch in (mock.patch.object(gui, 'load_settings',
                                        lambda: {'songsdir': self.songs, 'follow': False}),
                      mock.patch.object(core.OsuMemory, 'selection', lambda _: selection)):
            patch.start()
            self.addCleanup(patch.stop)
        return gui.App(root)

    def chosen(self, app):
        return [os.path.basename(app.diffpaths[n]) for n in app.diffs.curselection()]

    def test_what_was_picked_stays_picked(self):
        app = self.window()
        app.mapsets.selection_set(0)
        app.show_difficulties()
        app.diffs.selection_set(1)
        app.reload_songs()
        self.assertEqual(self.chosen(app), ['b [Hard].osu'])

    def test_following_osu_picks_its_difficulty_again(self):
        app = self.window({'folder': '1 Artist - Song', 'file': 'b [Hard].osu'})
        app.follow.set(True)
        app.lastseen = 'b [Hard].osu'       #osu! has not moved since it was last looked at
        app.reload_songs()
        self.assertEqual(self.chosen(app), ['b [Hard].osu'])


class FakeMemory(core.OsuMemory):
    """osu! processes by pid; True marks the ones that hold the signature."""

    def __init__(self, processes):
        super().__init__()
        self.processes = processes

    def _pids(self):
        return list(self.processes)

    def _open(self, pid):
        return pid

    def _scan(self):
        return 0x1000 if self.processes[self.handle] else None

    def _alive(self):
        return bool(self.handle)

    def _detach(self):
        self.handle = self.pid = self.sig = None


class TestStaleProcess(unittest.TestCase):
    def test_a_dead_osu_listed_first_is_passed_over(self):
        memory = FakeMemory({111: False, 222: True})
        self.assertTrue(memory._attach())
        self.assertEqual(memory.pid, 222)

    def test_nothing_usable_is_not_held_on_to(self):
        memory = FakeMemory({111: False})
        self.assertFalse(memory._attach())
        self.assertIsNone(memory.handle)
        memory.processes[222] = True            #osu! is started afterwards
        self.assertTrue(memory._attach())


if __name__ == '__main__':
    unittest.main()
