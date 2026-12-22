"""Difficulty analysis: QuickJS, the star rating, and the thread that feeds the window."""

import os
import queue
import random
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import analysis
import core
from fixtures import OSU

HEAD = OSU.split('[HitObjects]')[0].replace('[General]', '[General]\nMode: 3')


def mania(notes=600, seed=1, keys=4):
    """A busy chart with chords, holds and odd milliseconds."""
    pick, lines, t, held = random.Random(seed), [], 1000, [0] * keys
    for _ in range(notes):
        for column in pick.sample(range(keys), pick.choice((1, 1, 2, 3))):
            if held[column] >= t:
                continue
            x = int((column + .5) * 512 / keys)
            if pick.random() < .2:
                held[column] = t + pick.randrange(40, 700)
                lines.append(f'{x},192,{t},128,0,{held[column]}:0:0:0:0:')
            else:
                lines.append(f'{x},192,{t},1,0,0:0:0:0:')
        t += pick.choice((67, 68, 101, 135))
    return HEAD.replace('CircleSize:4', f'CircleSize:{keys}') + '[HitObjects]\n' + '\n'.join(lines) + '\n'


class Rating(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = analysis.Engine()
        cls.addClassCleanup(cls.engine.close)

    def test_only_mania_is_rated(self):
        self.assertIsNone(self.engine.call('overview', OSU.encode()))
        self.assertIsNone(self.engine.call('overview', b''))

    def test_overview(self):
        about = self.engine.call('overview', mania(keys=7).encode())
        self.assertEqual(about['keys'], 7)
        self.assertEqual(len(about['density']), 120)
        self.assertGreater(about['stars'], 1)
        self.assertTrue(0 < about['ln'] < 1)

    def test_a_steady_stream(self):
        #Worked out by hand from osu!'s formula: 8 notes 100 ms apart, one 400 ms section
        #after another, so any change to the constants or the sectioning shows.
        lines = '\n'.join(f'{(n % 4) * 128 + 64},192,{1000 + n * 100},1,0,0:0:0:0:' for n in range(8))
        individual, overall, last, peaks, end, peak = [0] * 4, 1, {}, [], 1200, 0
        for n in range(1, 8):
            t, c = 1000 + n * 100, n % 4
            while t > end:
                peaks.append(peak)
                gap = (end - (t - 100)) / 1000
                peak = highest * .125 ** gap + overall * .3 ** gap
                end += 400
            individual[c] = individual[c] * .125 ** ((t - last.get(c, 0)) / 1000) + 2
            highest, overall = individual[c], overall * .3 ** .1 + 1
            peak, last[c] = max(peak, highest + overall), t
        peaks = sorted(peaks + [peak], reverse=True)
        expected = .018 * sum(p * .9 ** n for n, p in enumerate(peaks))
        got = self.engine.call('overview', (HEAD + '[HitObjects]\n' + lines).encode())['stars']
        self.assertAlmostEqual(got, expected, places=9)

    def test_the_stars_shown_are_the_stars_made(self):
        #What a speed button promises has to be what the file it makes turns out to be.
        class Silent:
            opts = core.Options()

            def audio_for(self, src, rate, keep=False):
                return src

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'a.osu')
            text = mania()
            with open(path, 'w', encoding='utf-8') as fp:
                fp.write(text)
            for rate in (.75, 1.1, 1.25, 1.5, 233 / 220):
                made = core.rate_osu(path, rate, Silent())
                promised, = self.engine.call('stars', text.encode(), f'[{rate!r}]')
                self.assertAlmostEqual(self.engine.call('overview', analysis.read(made))['stars'], promised, places=9)

    def test_patterns(self):
        self.assertTrue(self.engine.call('patterns', mania().encode())['clusters'])

    def test_dan_is_an_extra(self):
        self.assertEqual(self.engine.call('dan', mania(50).encode(), 1.0), '')
        with tempfile.TemporaryDirectory() as folder:
            extra = os.path.join(folder, 'dan.js')
            for code, expected in (('globalThis.dan = (text, rate) => JSON.stringify("Dan " + rate);', 'Dan 1.5'),
                                   ('this is not JavaScript', '')):
                with open(extra, 'w') as fp:
                    fp.write(code)
                engine = analysis.Engine(extra)
                self.assertEqual(engine.call('dan', mania(50).encode(), 1.5), expected)
                self.assertTrue(engine.call('overview', mania(50).encode()))
                engine.close()

    def test_nothing_unlicensed_is_in_the_bundle(self):
        with open(os.path.join(analysis.HERE, 'bundle.js'), encoding='utf-8') as fp:
            bundle = fp.read()
        for name in ('sunnyAlgorithm', 'reworkMathCore', 'sunnyEstimator', 'reworkEstimatorUtils', 'osuFileParser'):
            self.assertNotIn(f'// {name}.js', bundle)

    def test_mistakes_do_not_end_the_engine(self):
        with self.assertRaises(RuntimeError):
            self.engine.call('no such thing', b'')
        self.assertTrue(self.engine.call('overview', mania(50).encode()))

    def test_stopping(self):
        osu = mania(6000).encode()
        threading.Timer(.15, self.engine.stop).start()
        begin = time.time()
        with self.assertRaises(analysis.Stopped):
            for _ in range(50):
                self.engine.call('patterns', osu)
        self.assertLess(time.time() - begin, 10)
        self.assertTrue(self.engine.call('overview', osu))


class Thread(unittest.TestCase):
    def test_everything_wanted_arrives_and_only_once(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for n in range(3):
                paths.append(os.path.join(folder, f'{n}.osu'))
                with open(paths[-1], 'w', encoding='utf-8') as fp:
                    fp.write(mania(150, seed=n))
            gone = os.path.join(folder, 'gone.osu')
            news = queue.Queue()
            analyst = analysis.Analyst(news.put)
            analyst.look(paths[0], [1.1, 1.2], [1.2], paths)
            analyst.look(paths[1], [1.1, 1.2], [1.2], paths + [gone])
            end = time.time() + 20
            while time.time() < end and not (analyst.get(paths[1], 'dan', 1.2) is not None
                                             and gone in analyst.known and paths[2] in analyst.known):
                time.sleep(.01)
            time.sleep(.2)
            seen = []
            while not news.empty():
                kind, path, value = news.get()
                seen += [(kind, path, r) for r in value] if kind in ('stars', 'dan') else [(kind, path)]
            self.assertEqual(len(seen), len(set(seen)))
            self.assertGreater(analyst.get(paths[1], 'stars', 1.2), analyst.get(paths[1], 'stars', 1.1))
            self.assertTrue(analyst.get(paths[2], 'overview'))
            self.assertIsNone(analyst.get(gone, 'overview'))


if __name__ == '__main__':
    unittest.main()
