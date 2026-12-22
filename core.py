"""Malody (.mc / .mcz) to osu!mania conversion.

Nothing in this module prints or prompts. Both the console program and the GUI drive
the same functions here and receive their output through the `log` callback they pass
in, so the two front-ends can never drift apart in behaviour.
"""

import os
import sys
import glob
import json
import re
import bisect
import hashlib
import zipfile
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from shutil import rmtree, which

VERSION = 'Final-fork16'
DATE = 'December 23rd, 2026'

MODE_KEY = 0            #Malody's mode id for Key (the only one osu!mania can hold)
SUBDIVISIONS = 48       #Malody's effect grid: 48 steps per beat

#The range the rate picker offers. 1.0x is left out of it because the original speed is
#always converted, so it is never something to choose.
RATE_MIN = 0.5
RATE_MAX = 2.0
RATE_STEP = 0.05


def selectable_rates():
    steps = int(round((RATE_MAX - RATE_MIN) / RATE_STEP)) + 1
    return [r for r in (round(RATE_MIN + n * RATE_STEP, 2) for n in range(steps)) if r != 1.0]


def sanitize(name):
    """Make a string safe to use as a file name.

    Titles straight out of .mc files regularly contain ':' or '?', which used to crash
    the original program while compressing."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .') or 'Untitled'


def ratetag(rate):
    return f'{rate:g}'


def files_in(folder, pattern):
    """The files in `folder` matching `pattern`, with the folder's own name taken as it is.

    Mapset folders are full of '[' and ']', which a bare glob reads as a character class,
    so "... [Kyoro] - Mochio-" came back as holding no difficulties at all."""
    return glob.glob(os.path.join(glob.escape(folder), pattern))


MAX_PATH = 259      #the longest path Windows, and so osu!, can be relied on to open
MAX_NAME = 255      #the longest single file name


def fit_path(folder, head, tail, ext):
    """`folder/head + tail + ext`, with `head` cut short if that would be too long to open.

    `tail` (the rate) is always kept. A short hash of the full name goes in where the cut
    was made, so two difficulties that only differ past that point cannot overwrite each
    other, and running the same one again still lands on the same file."""
    def width(text):
        return len(text.encode('utf-16-le', 'surrogatepass')) // 2     #as Windows counts

    name = head + tail + ext
    room = min(MAX_PATH - width(os.path.abspath(folder)) - 1, MAX_NAME)
    if width(name) <= room:
        return os.path.join(folder, name)

    mark = '~' + hashlib.sha1(name.encode('utf-8', 'surrogatepass')).hexdigest()[:6]
    keep = head
    while keep and width(keep + mark + tail + ext) > room:
        keep = keep[:-1]
    #With the folder alone already too long nothing can help: the write fails and says so.
    return os.path.join(folder, keep.rstrip(' .') + mark + tail + ext)


#Stamped into every rate difficulty this program writes, so they can be found again and
#cleaned up later without guessing from file names. osu! ignores lines it does not
#recognise, and other rate changers put a line of their own here too.
MARKER = '//malody2osu'


def marker_line(rate, source='', bpm=None):
    line = f'{MARKER} rate={ratetag(rate)}x source={source}'
    return f'{line} bpm={ratetag(bpm)}' if bpm else line


#Difficulty names this program produces end in " 1.2x". Used to recognise older rate
#difficulties, made before the marker existed. Names ending in " 200bpm" are not guessed
#at: BPM targets came after the marker, so every one of them is stamped, and a mapper's
#own "4K 180bpm" difficulty must never be mistaken for one.
RATE_SUFFIX = re.compile(r'\s(\d+(?:\.\d+)?)x$')
MARKER_RATE = re.compile(r'\brate=(\d+(?:\.\d+)?)x')

#A BPM target becomes a rate per chart, and the same bounds as a typed rate apply to it.
RATE_LIMITS = (0.1, 5.0)


def main_bpm(reds, end=None):
    """The BPM a chart spends the longest at, which is the one osu! shows for it.

    `reds` is [(time, bpm)] for every red line, `end` the time of the last hit object.
    The first BPM wins ties, and with nothing to measure the first BPM is the answer."""
    reds = sorted((t, b) for t, b in reds if b and b > 0)
    if not reds:
        return None
    if end is None or end <= reds[0][0]:
        return reds[0][1]
    spent = {}
    for n, (time, bpm) in enumerate(reds):
        if time >= end:
            break
        until = min(reds[n + 1][0], end) if n + 1 < len(reds) else end
        key = round(bpm, 3)
        spent[key] = spent.get(key, 0) + max(0, until - time)
    if not spent:
        return reds[0][1]
    best = max(spent.values())
    #First in chart order among the longest, so a tie does not depend on dict ordering.
    for _, bpm in reds:
        if spent.get(round(bpm, 3)) == best:
            return bpm
    return reds[0][1]


def number(value, integer=True):
    """Format a number the way an .osu file needs it.

    Never scientific notation: '%g' turns a timestamp past 999999 into '1.2e+06', which
    osu! cannot read, and a ten minute map at 0.5x reaches that easily."""
    if integer:
        return str(int(round(value)))
    text = f'{value:.6f}'.rstrip('0').rstrip('.')
    return '0' if text in ('', '-', '-0') else text


def program_dir():
    return os.path.dirname(sys.executable if getattr(sys, 'frozen', False)
                           else os.path.abspath(__file__))


def findffmpeg(saved=''):
    """Locate ffmpeg: where the user pointed us, then beside us, then on PATH.

    Beside the program comes before PATH because that is where someone handed this
    program will have put it, and it is the copy they meant to use."""
    if saved and os.path.isfile(saved):
        return saved
    local = os.path.join(program_dir(), 'ffmpeg.exe')
    if os.path.isfile(local):
        return local
    return which('ffmpeg')


FFMPEG = findffmpeg()


def set_ffmpeg(path):
    """Point at a particular ffmpeg.exe, or re-run the search when given nothing."""
    global FFMPEG
    FFMPEG = findffmpeg(path)
    return FFMPEG


def samplerate(src, default=44100):
    probe = which('ffprobe') or (os.path.join(os.path.dirname(FFMPEG), 'ffprobe.exe') if FFMPEG else None)
    if not probe or not os.path.isfile(probe):
        return default
    try:
        out = subprocess.run([probe, '-v', 'error', '-select_streams', 'a:0', '-show_entries',
                              'stream=sample_rate', '-of', 'default=nw=1:nk=1', src],
                             check=True, capture_output=True, text=True,
                             creationflags=NOWINDOW).stdout.strip()
        return int(out.splitlines()[0])
    except Exception:
        return default


def tempofilter(rate):
    #A single atempo instance is only guaranteed to accept 0.5x-2.0x, so chain them.
    chain = []
    r = rate
    while r > 2.0:
        chain.append('atempo=2.0')
        r /= 2.0
    while r < 0.5:
        chain.append('atempo=0.5')
        r *= 2.0
    chain.append(f'atempo={r:.6f}')
    return ','.join(chain)


#Keep ffmpeg from flashing a console window over the GUI on every transcode.
NOWINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

#How to encode into each container we might have to write back into. Forcing libmp3lame
#into a .ogg used to make ffmpeg fail, which silently left the rate difficulty playing
#the original, unsped audio.
ENCODERS = {
    '.mp3': ['-c:a', 'libmp3lame', '-q:a', '2'],
    '.ogg': ['-c:a', 'libvorbis', '-q:a', '6'],
    '.oga': ['-c:a', 'libvorbis', '-q:a', '6'],
    '.opus': ['-c:a', 'libopus', '-b:a', '192k'],
    '.flac': ['-c:a', 'flac'],
    '.wav': ['-c:a', 'pcm_s16le'],
    '.m4a': ['-c:a', 'aac', '-b:a', '256k'],
}


#Only needed for reading osu!'s current selection, which is Windows only anyway.
try:
    import ctypes
    import ctypes.wintypes as wintypes
    import struct

    class _MEMORY_BASIC_INFORMATION(ctypes.Structure):
        _fields_ = [('BaseAddress', ctypes.c_void_p),
                    ('AllocationBase', ctypes.c_void_p),
                    ('AllocationProtect', wintypes.DWORD),
                    ('RegionSize', ctypes.c_size_t),
                    ('State', wintypes.DWORD),
                    ('Protect', wintypes.DWORD),
                    ('Type', wintypes.DWORD)]

    _KERNEL32 = None

    def _k32():
        global _KERNEL32
        if _KERNEL32 is None:
            _KERNEL32 = ctypes.WinDLL('kernel32', use_last_error=True)
        return _KERNEL32
except Exception:
    ctypes = struct = None


class Skipped(Exception):
    """A file we deliberately do not convert. Not a failure, just not for us."""


class Options:
    def __init__(self, rates=None, keeppitch=True, tomp3=True, compress=True, tags='',
                 bpms=None):
        self.rates = sorted({round(float(r), 4) for r in (rates or [])} | {1.0})
        #Target BPMs. Each becomes a different rate per chart, worked out from the BPM
        #that chart spends the longest at (see targets()).
        self.bpms = sorted({round(float(b), 3) for b in (bpms or []) if float(b) > 0})
        self.keeppitch = keeppitch   #False gives a nightcore style pitch shift
        self.tomp3 = tomp3           #convert the audio to mp3 even at 1.0x
        self.compress = compress     #pack the results into .osz
        self.tags = tags             #written into the Tags field; empty leaves it blank

    def wants_more(self):
        """Is anything besides the original speed asked for?"""
        return len(self.rates) > 1 or bool(self.bpms)

    def targets(self, base=None, log=lambda m: None, name=''):
        """Every difficulty to make of one chart, as [(rate, suffix, bpm)].

        The original comes first, as (1.0, '', None). A rate is named " 1.2x"; a target
        BPM is named " 200bpm" and its rate is that BPM over `base`, the chart's main BPM.
        A BPM the chart is already at, or one that would need a rate outside RATE_LIMITS,
        is skipped and said so."""
        found = [(r, '' if r == 1 else f' {ratetag(r)}x', None) for r in self.rates]
        if not self.bpms:
            return found
        what = f'{name} ' if name else ''
        if not base or base <= 0:
            log(f'[!] {what}has no BPM to measure from, so the BPM targets are skipped.')
            return found
        low, high = RATE_LIMITS
        for bpm in self.bpms:
            rate = round(bpm / base, 6)
            if abs(rate - 1) < 1e-6:
                log(f'[!] {what}is already {ratetag(bpm)}bpm. Skipping that one.')
            elif not low <= rate <= high:
                log(f'[!] {what}is {ratetag(round(base, 3))}bpm, so {ratetag(bpm)}bpm would '
                    f'need {ratetag(rate)}x, outside {low:g}x~{high:g}x. Skipping that one.')
            else:
                found.append((rate, f' {ratetag(bpm)}bpm', bpm))
        return found


class Chart:
    """One parsed Malody Key difficulty, held at its original speed.

    Every rate difficulty is this same data with the timestamps divided by the rate,
    so a chart is parsed once no matter how many rates are asked for."""

    def __init__(self, path):
        self.path = path
        with open(path, encoding='utf-8') as fp:
            mc = json.load(fp)

        meta = mc['meta']
        if meta.get('mode') != MODE_KEY:
            raise Skipped('not a Key difficulty')

        self.keys = meta.get('mode_ext', {}).get('column', 0)
        if not self.keys:
            raise Skipped('does not declare a key count')

        line = mc['time']
        note = mc['note']
        sv = mc.get('effect') or []

        ms = lambda beats, bpm, offset: 1000 * (60 / bpm) * beats + offset
        #beat = [beat number, numerator, denominator]. Malody writes the denominator as 0
        #whenever the numerator is 0, so guard the division instead of trusting the file.
        beat = lambda b: b[0] + (b[1] / b[2] if b[2] else 0)

        soundnote = {}
        for x in note:
            if x.get('type', 0):
                soundnote = x

        bpm = [line[0]['bpm']]
        bpmoffset = [-soundnote.get('offset', 0)]
        for j, x in enumerate(line[1:]):
            bpm.append(x['bpm'])
            bpmoffset.append(ms(beat(x['beat']) - beat(line[j]['beat']), line[j]['bpm'], bpmoffset[j]))

        if any(b <= 0 for b in bpm):
            raise Skipped('contains a non-positive BPM')

        #Absolute beat of every timing line, so a beat can be mapped onto its BPM section
        #with a binary search instead of rescanning the whole list per note.
        linebeat = [beat(b['beat']) for b in line]

        def section(bt):
            return max(0, bisect.bisect_right(linebeat, bt) - 1)

        def at(bt):  #beat -> absolute time in ms
            j = section(bt)
            return ms(bt - linebeat[j], bpm[j], bpmoffset[j])

        #Notes store their position as [beat, numerator, denominator], but the effect array
        #uses a [bar, beat within bar, 1/48th of a beat] grid instead - the carry runs
        #[36,3,47] -> [37,0,0]. Reading an effect as a fraction collapses an entire SV ramp
        #onto one timestamp, so take whichever reading actually moves forwards in time, and
        #fall back to the fraction when both do, which keeps older charts working.
        sign = int(line[0].get('sign', 4)) or 4
        svfrac = [beat(n['beat']) for n in sv]
        svgrid = [n['beat'][0] * sign + n['beat'][1] + n['beat'][2] / SUBDIVISIONS for n in sv]
        svbeat = svgrid if (svfrac != sorted(svfrac) and svgrid == sorted(svgrid)) else svfrac

        song = meta['song']
        self.title = song['title']
        self.artist = song['artist']
        self.titleorg = song.get('titleorg', self.title)
        self.artistorg = song.get('artistorg', self.artist)
        self.creator = meta['creator']
        self.version = meta['version']
        self.preview = meta.get('preview', -1)
        self.background = meta.get('background', '')
        self.audio = soundnote.get('sound', '')

        folder = os.path.dirname(path)
        self.backgrounds = [os.path.join(folder, self.background)] if self.background else []
        #Per-note hitsound samples sit next to the .mc and have to travel with the mapset,
        #otherwise the .osu points at files that never made it into the .osz.
        self.samples = [os.path.join(folder, n['sound'].replace('"', ''))
                        for n in note if n.get('sound') and not n.get('type', 0)]

        #osu! expects [TimingPoints] in chronological order. Writing every red line first
        #and every green line afterwards leaves multi-BPM charts out of order, so collect
        #both kinds and sort them (red before green on ties).
        points = [[bpmoffset[x], 0, bpm[x], int(line[x].get('sign', 4))] for x in range(len(bpm))]

        #Newer Malody releases renamed the scroll velocity key from "scroll" to "scale";
        #reading only "scroll" made every modern SV chart die with a KeyError.
        lastsv = lastsection = None
        for n, bt in zip(sv, svbeat):
            if at(bt) < bpmoffset[0]:
                continue
            j = section(bt)

            #osu!mania reads a green line as beatLength = -100/SV and only honours
            #0.01x~10x, so clamp here instead of letting the client do it silently.
            value = n.get('scroll', n.get('scale', 1))
            value = min(max(abs(value), 0.01), 10) if value else 0.01

            #A red line resets the scroll speed to 1.0x, so the first green line after one
            #must be written even when its value did not change.
            if value == lastsv and j == lastsection:
                continue
            lastsv, lastsection = value, j
            points.append([at(bt), 1, value, int(line[j].get('sign', 4))])

        points.sort(key=lambda p: (p[0], p[1]))
        self.points = points

        self.objects = []
        self.early = 0
        for n in note:
            if n.get('type', 0):
                continue
            start = at(beat(n['beat']))
            if start < 0:
                self.early += 1
                continue
            end = at(beat(n['endbeat'])) if n.get('endbeat') is not None else None
            if n.get('sound') is None:
                tail = '0:'
            else:  #Hitsound Note
                tail = '{0}:{1}'.format(n.get('vol', 100), n['sound'].replace('"', ''))
            self.objects.append((n['column'], start, end, tail))

        last = max((max(s, e or s) for _, s, e, _ in self.objects), default=None)
        self.bpm = main_bpm([(p[0], p[2]) for p in self.points if p[1] == 0], last)

    def diffname(self, rate, suffix=None):
        if suffix is None:
            suffix = '' if rate == 1 else f' {ratetag(rate)}x'
        return f'{sanitize(self.artist)} - {sanitize(self.title)} ' \
               f'({sanitize(self.creator)}) [{sanitize(self.version + suffix)}].osu'

    def write(self, target, rate, audio, tags='', log=lambda m: None, suffix=None, bpm=None):
        """Write this chart to `target` as an .osu playing `rate` times faster.

        `suffix` names the difficulty (" 1.2x" when left out); `bpm` is the target BPM
        it was made for, if it was made for one."""
        col = lambda column: int(512 * (2 * column + 1) / (2 * self.keys))
        if suffix is None:
            suffix = '' if rate == 1 else f' {ratetag(rate)}x'
        preview = int(self.preview / rate) if self.preview >= 0 else self.preview

        with open(target, mode='w', encoding='utf-8') as osu:
            osu.write('\n'.join([
                'osu file format v14',
                *([marker_line(rate, os.path.basename(self.path), bpm)] if rate != 1 else []),
                '',
                '[General]',
                f'AudioFilename: {audio}',
                'AudioLeadIn: 0',
                f'PreviewTime: {preview}',
                'Countdown: 0',
                'SampleSet: Soft',
                'StackLeniency: 0.7',
                'Mode: 3',
                'LetterboxInBreaks: 0',
                'SpecialStyle: 0',
                'WidescreenStoryboard: 0',
                '',
                '[Editor]',
                'DistanceSpacing: 1.2',
                'BeatDivisor: 4',
                'GridSize: 8',
                'TimelineZoom: 2.4',
                '',
                '[Metadata]',
                f'Title:{self.title}',
                f'TitleUnicode:{self.titleorg}',
                f'Artist:{self.artist}',
                f'ArtistUnicode:{self.artistorg}',
                f'Creator:{self.creator}',
                f'Version:{self.version}{suffix}',
                'Source:',
                f'Tags:{tags}',
                'BeatmapID:0',
                'BeatmapSetID:-1',
                '',
                '[Difficulty]',
                'HPDrainRate:8',
                f'CircleSize:{self.keys}',
                'OverallDifficulty:8',
                'ApproachRate:5',
                'SliderMultiplier:1.4',
                'SliderTickRate:1',
                '',
                '[Events]',
                '//Background and Video events',
                f'0,0,"{self.background}",0,0',
                '',
                '[TimingPoints]\n']))

            #Playing the chart `rate` times faster means every timestamp happens that much
            #sooner and every red line ticks that much quicker. Green lines are relative to
            #the red line they sit under, so their SV value is left alone.
            for time, kind, value, sign in self.points:
                when = number(time / rate, integer=False)
                if kind:
                    osu.write(f'{when},{number(-100/value, integer=False)},{sign},1,0,0,0,0\n')
                else:
                    osu.write(f'{when},{number(60000/(value*rate), integer=False)},{sign},1,0,0,1,0\n')

            osu.write('\n\n[HitObjects]')

            seen = set()
            dupes = 0
            for column, start, end, tail in self.objects:
                start = int(start / rate)
                if (start, column) in seen:
                    dupes += 1
                    continue
                seen.add((start, column))

                osu.write(f'\n{col(column)},192,{start}')
                end = int(end / rate) if end is not None else None
                if end is None or end <= start:  #Regular Note (or a zero length hold)
                    osu.write(',1,0,0:0:0:')
                else:  #Long Note
                    osu.write(f',128,0,{end}:0:0:0:')
                osu.write(tail)

        if dupes:
            log(f'[!] {dupes} overlapping note(s) in {os.path.basename(target)} were merged.')


class Job:
    """One conversion run. Owns the audio cache and the files that need cleaning up."""

    def __init__(self, opts, log=lambda m: None):
        self.opts = opts
        self.log = log
        self.audiocache = {}
        self.tempfiles = []
        self.warnedffmpeg = False
        self.lock = threading.Lock()  #transcodes run several at a time

    def audio_for(self, src, rate, keep=False):
        """Return the audio to pack for `rate`, transcoding to mp3 when needed.

        osu! is happiest with mp3 audio and a rate difficulty needs its own copy of the
        song anyway, so both jobs happen here. Results are cached because every
        difficulty of a mapset points at the same file.

        `keep` marks the file as one the finished map plays from, so it survives cleanup
        instead of being treated as scratch that only existed to be zipped."""
        if not src or not os.path.isfile(src):
            return src

        stem = os.path.splitext(os.path.basename(src))[0]
        suffix = '' if rate == 1 else f' {ratetag(rate)}x'
        srcext = os.path.splitext(src)[1].lower()
        #Stay in the source container when not converting to mp3, but only if we know how
        #to encode into it. Anything exotic becomes an mp3 rather than a broken file.
        ext = '.mp3' if (self.opts.tomp3 or srcext not in ENCODERS) else srcext
        out = fit_path(os.path.dirname(src), stem, suffix, ext)

        key = os.path.normcase(os.path.abspath(out))
        with self.lock:
            if key in self.audiocache:
                return self.audiocache[key]

        if rate == 1 and srcext == ext:
            #Nothing to do: right speed, right container. Re-encoding would only lose quality.
            return self._remember(key, src, keep=True)

        if not FFMPEG:
            with self.lock:
                if not self.warnedffmpeg:
                    self.log('[!] ffmpeg was not found, so the audio is packed as it is.')
                    self.warnedffmpeg = True
            return self._remember(key, src, keep=True)

        cmd = [FFMPEG, '-y', '-loglevel', 'error', '-i', src]
        if rate != 1:
            if self.opts.keeppitch:
                cmd += ['-filter:a', tempofilter(rate)]
            else:
                #Nightcore style: speed the samples up and let the pitch rise with them.
                #asetrate needs the real sample rate of the source, not an assumed one.
                sr = samplerate(src)
                cmd += ['-filter:a', f'asetrate={sr}*{rate:.6f},aresample={sr}']
        cmd += ['-vn'] + ENCODERS[ext] + [out]

        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, creationflags=NOWINDOW)
        except Exception as e:
            #A half written or empty file is worse than none: it would be packed and played.
            try:
                if os.path.isfile(out):
                    os.remove(out)
            except OSError:
                pass
            self.log(f'[!] Could not transcode {os.path.basename(src)} ({e}). Using the original.')
            return self._remember(key, src, keep=True)

        self.log(f'[O] Audio: {os.path.basename(out)}')
        return self._remember(key, out, keep)

    def _remember(self, key, path, keep):
        with self.lock:
            self.audiocache[key] = path
            if not keep and path not in self.tempfiles:
                self.tempfiles.append(path)
        return path

    def transcode(self, pairs, progress=None, cancelled=lambda: False):
        """Prepare every (source, rate, keep) up front, several at a time.

        ffmpeg is by far the slowest part of a run and each file is independent, so a
        small pool keeps the machine busy instead of encoding one song at a time."""
        pairs = list(dict.fromkeys(pairs))
        if not pairs:
            return
        done = 0
        workers = max(1, min(4, (os.cpu_count() or 2) - 1))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for _ in pool.map(lambda p: None if cancelled() else self.audio_for(*p), pairs):
                done += 1
                if progress:
                    progress(done, len(pairs))

    def convert(self, path, chart=None, targets=None):
        """Convert one .mc into an .osu per target. Returns a Mapset piece.

        `targets` is what Options.targets() gave for this chart; left out, it is asked for."""
        if chart is None:
            chart = Chart(path)
        if targets is None:
            targets = self.opts.targets(chart.bpm, self.log, os.path.basename(path))
        if chart.early:
            self.log(f'[!] {chart.early} note(s) in {os.path.basename(path)} start before '
                     f'the audio does and were dropped.')

        source = os.path.join(os.path.dirname(path), chart.audio) if chart.audio else ''
        osus, audios = [], []
        for rate, suffix, bpm in targets:
            target = f'{os.path.splitext(path)[0]}{suffix}.osu'
            audio = self.audio_for(source, rate) if source else ''
            chart.write(target, rate, os.path.basename(audio) if audio else '',
                        self.opts.tags, self.log, suffix=suffix, bpm=bpm)
            osus.append((target, chart.diffname(rate, suffix)))
            if audio:
                audios.append(audio)

        return chart, osus, audios

    def cleanup(self):
        #The transcoded audio only existed to be packed, so do not leave it behind next
        #to the user's .mc files.
        for f in self.tempfiles:
            try:
                if os.path.isfile(f):
                    os.remove(f)
            except OSError:
                pass
        self.tempfiles = []


def build_osz(name, osus, extras, outdir, log=lambda m: None):
    """Pack .osu files plus their backgrounds and audio into one .osz."""
    target = os.path.join(outdir, f'{sanitize(name)}.osz')
    with zipfile.ZipFile(target, 'w') as osz:
        taken = set()
        for path, entry in osus:
            #Two difficulties can produce the same name, and a duplicate entry makes the
            #.osz unimportable, so disambiguate before writing.
            if entry in taken:
                stem, ext = os.path.splitext(entry)
                n = 2
                while f'{stem} ({n}){ext}' in taken:
                    n += 1
                entry = f'{stem} ({n}){ext}'
            taken.add(entry)

            osz.write(path, entry)
            os.remove(path)
            log(f'[O] Packed: {entry}')

        for path in sorted(set(extras)):
            if not os.path.isfile(path):
                log(f'[!] {os.path.basename(path)} is not found and thus not packed.')
                continue
            entry = os.path.basename(path)
            if entry in taken:
                continue
            taken.add(entry)
            osz.write(path, entry)
            log(f'[O] Packed: {entry}')

    return target


def walk(folder):
    for root, _, files in os.walk(folder):
        for f in files:
            yield os.path.join(root, f)


def mapset_name(charts, files, log=lambda m: None):
    """Name for a mapset built out of loose .mc files.

    They all land in one mapset, so when they are difficulties of the same song the
    answer is obvious. When they are different songs - which is what a hand-picked
    pack looks like - naming the set after whichever chart happened to be converted
    last is arbitrary, so fall back to the folder they came from."""
    songs = {(c.artist, c.title) for c in charts}
    if len(songs) == 1:
        artist, title = songs.pop()
        return f'{artist} - {title}'

    folder = os.path.basename(os.path.dirname(os.path.abspath(files[0])))
    name = folder or f'{charts[0].artist} - {charts[0].title}'
    log(f'[!] Those {len(charts)} charts are {len(songs)} different songs but osu! takes '
        f'them as one mapset. Naming it "{name}".')
    return name


# --------------------------------------------------------------------------------
# Rate difficulties for beatmaps that are already in osu!
# --------------------------------------------------------------------------------

def find_songs():
    """Best guess at the osu! Songs folder, or '' if it cannot be found."""
    bases = []
    try:
        import winreg
        for root, key in ((winreg.HKEY_CLASSES_ROOT, r'osu\shell\open\command'),
                          (winreg.HKEY_CURRENT_USER, r'Software\Classes\osu\shell\open\command')):
            try:
                with winreg.OpenKey(root, key) as handle:
                    command = winreg.QueryValueEx(handle, '')[0]
            except OSError:
                continue
            found = re.match(r'"([^"]+)"', command) or re.match(r'(\S+)', command)
            if found:
                bases.append(os.path.dirname(found.group(1)))
    except ImportError:
        pass
    bases.append(os.path.join(os.environ.get('LOCALAPPDATA', ''), 'osu!'))
    bases.append(r'C:\osu!')

    for base in bases:
        if not base or not os.path.isdir(base):
            continue
        #osu! can be told to keep its songs somewhere else entirely.
        for cfg in files_in(base, 'osu!.*.cfg'):
            try:
                with open(cfg, encoding='utf-8', errors='ignore') as fp:
                    for stored in fp:
                        if stored.startswith('BeatmapDirectory'):
                            where = stored.split('=', 1)[1].strip()
                            if not os.path.isabs(where):
                                where = os.path.join(base, where)
                            if os.path.isdir(where):
                                return where
            except OSError:
                pass
        songs = os.path.join(base, 'Songs')
        if os.path.isdir(songs):
            return songs
    return ''


class OsuMemory:
    """Reads which beatmap osu! stable currently has selected.

    osu! does not put the selected difficulty anywhere on disk or in its window title,
    so the only way to follow along is the one every osu! companion tool uses: find the
    beatmap pointer in the running process and read it. This only ever reads - nothing
    is written to osu! and nothing about gameplay is touched.

    The signature scan takes a moment, so its address is kept and only looked for again
    when it stops making sense (osu! restarted, or was updated)."""

    #The bytes just past osu!'s current-beatmap pointer, which osu! memory readers such as
    #tosu and gosumemory look for too. The pointer itself sits 0xC bytes before them.
    SIGNATURE = b'\xF8\x01\x74\x04\x83\x65'
    OFFSETS = {'artist': 0x18, 'title': 0x24, 'audio': 0x64, 'md5': 0x6C,
               'folder': 0x78, 'creator': 0x7C, 'file': 0x90, 'difficulty': 0xAC}

    PROCESS_QUERY_INFORMATION = 0x0400
    PROCESS_VM_READ = 0x0010
    MEM_COMMIT = 0x1000
    PAGE_GUARD = 0x100
    READABLE = (0x02, 0x04, 0x20, 0x40)

    def __init__(self):
        self.handle = None
        self.pid = None
        self.sig = None

    # -- process plumbing --------------------------------------------------

    @staticmethod
    def _pids():
        """Every process called osu!.exe, which is not always just the one being played."""
        try:
            out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq osu!.exe', '/FO', 'CSV', '/NH'],
                                 capture_output=True, text=True, creationflags=NOWINDOW).stdout
        except OSError:
            return []
        found = []
        for stored in out.splitlines():
            parts = [p.strip('"') for p in stored.split('","')]
            if len(parts) > 1 and parts[0].lower() == 'osu!.exe' and parts[1].isdigit():
                found.append(int(parts[1]))
        return found

    def _alive(self):
        """Is the handle we already hold still a running osu!?

        Cheap enough to call on every poll, unlike asking the system for the pid again."""
        if not self.handle:
            return False
        code = wintypes.DWORD()
        if not _k32().GetExitCodeProcess(self.handle, ctypes.byref(code)):
            return False
        return code.value == 259  #STILL_ACTIVE

    def _open(self, pid):
        return _k32().OpenProcess(self.PROCESS_QUERY_INFORMATION | self.PROCESS_VM_READ, False, pid)

    def _attach(self):
        #Looking the pid up means spawning tasklist, which is far too slow to do on
        #every poll, so only go looking when there is no live handle already.
        if self._alive():
            return True
        self._detach()
        #An osu! that failed to shut down can sit in the process list for days, ahead of
        #the one actually running, so take the first that holds what is being looked for.
        for pid in self._pids():
            handle = self._open(pid)
            if not handle:
                continue
            self.pid, self.handle = pid, handle
            self.sig = self._scan()
            if self.sig is not None:
                return True
            self._detach()
        return False

    def _detach(self):
        if self.handle:
            _k32().CloseHandle(self.handle)
        self.handle = self.pid = self.sig = None

    def _read(self, addr, size):
        if not self.handle or not addr:
            return None
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t()
        ok = _k32().ReadProcessMemory(self.handle, ctypes.c_void_p(addr), buf,
                                      size, ctypes.byref(got))
        return buf.raw[:got.value] if ok else None

    def _int32(self, addr):
        data = self._read(addr, 4)
        return struct.unpack('<i', data)[0] if data and len(data) == 4 else None

    def _string(self, addr):
        """A .NET string: type pointer, then the length, then UTF-16 characters."""
        head = self._read(addr, 8)
        if not head or len(head) < 8:
            return None
        length = struct.unpack('<i', head[4:8])[0]
        if not 0 <= length <= 4096:
            return None
        data = self._read(addr + 8, length * 2)
        return data.decode('utf-16-le', 'replace') if data is not None else None

    def _scan(self):
        info = _MEMORY_BASIC_INFORMATION()
        addr = 0
        while addr < 0x7FFFFFFF:
            if not _k32().VirtualQueryEx(self.handle, ctypes.c_void_p(addr),
                                         ctypes.byref(info), ctypes.sizeof(info)):
                break
            size = info.RegionSize
            if (info.State == self.MEM_COMMIT and info.Protect in self.READABLE
                    and not info.Protect & self.PAGE_GUARD and size <= 64 * 1024 * 1024):
                chunk = self._read(info.BaseAddress or 0, size)
                found = chunk.find(self.SIGNATURE) if chunk else -1
                if found >= 0:
                    return (info.BaseAddress or 0) + found
            addr += size or 0x1000
        return None

    # -- the part anyone outside calls -------------------------------------

    def selection(self):
        """What osu! has selected right now, or None if it cannot be read."""
        if ctypes is None or not self._attach():
            return None

        beatmap = self._int32(self._int32(self.sig - 0xC) or 0)
        found = {}
        if beatmap:
            found = {name: self._string(self._int32(beatmap + off) or 0)
                     for name, off in self.OFFSETS.items()}

        if not found.get('file'):
            #osu! restarted or moved: the cached address is stale, so look again once.
            self.sig = self._scan()
            if self.sig is None:
                self._detach()      #this process is no use any more, so look afresh next time
                return None
            beatmap = self._int32(self._int32(self.sig - 0xC) or 0)
            if not beatmap:
                return None
            found = {name: self._string(self._int32(beatmap + off) or 0)
                     for name, off in self.OFFSETS.items()}

        return found if found.get('file') else None


def read_osu(path):
    """Split an .osu into (section name -> list of lines), keeping the order of both."""
    sections = []
    current = None
    with open(path, encoding='utf-8-sig', errors='replace') as fp:
        for raw in fp:
            stored = raw.rstrip('\n').rstrip('\r')
            if stored.startswith('[') and stored.endswith(']'):
                current = (stored[1:-1], [])
                sections.append(current)
            elif current is None:
                sections.append((None, [stored]))  #the format header
            else:
                current[1].append(stored)
    return sections


def osu_field(sections, section, key, default=''):
    for name, lines in sections:
        if name != section:
            continue
        for stored in lines:
            if stored.lower().startswith(key.lower() + ':'):
                return stored.split(':', 1)[1].strip()
    return default


def osu_summary(path):
    """Artist, title and difficulty name of an .osu, for showing in a list."""
    try:
        sections = read_osu(path)
    except OSError:
        return os.path.basename(path), ''
    return (osu_field(sections, 'Metadata', 'Version') or os.path.basename(path),
            osu_field(sections, 'General', 'AudioFilename'))


def osu_end(sections):
    """When the last hit object of a parsed .osu ends, in ms, or None without any."""
    last = None
    for name, lines in sections:
        if name != 'HitObjects':
            continue
        for stored in lines:
            parts = stored.split(',')
            if len(parts) < 4:
                continue
            try:
                end = float(parts[2])
                kind = int(parts[3])
                if kind & 8 and len(parts) > 5:
                    end = max(end, float(parts[5]))
                elif kind & 128 and len(parts) > 5:
                    end = max(end, float(parts[5].split(':')[0]))
            except ValueError:
                continue
            last = end if last is None else max(last, end)
    return last


def osu_bpm(sections):
    """The main BPM of a parsed .osu (see main_bpm), or None when it has no red line."""
    reds = []
    for name, lines in sections:
        if name != 'TimingPoints':
            continue
        for stored in lines:
            parts = stored.split(',')
            if len(parts) < 2:
                continue
            try:
                time, length = float(parts[0]), float(parts[1])
            except ValueError:
                continue
            uninherited = parts[6].strip() != '0' if len(parts) > 6 else length > 0
            if uninherited and length > 0:
                reds.append((time, 60000 / length))

    return main_bpm(reds, osu_end(sections))


MODES = {'0': 'osu!', '1': 'taiko', '2': 'catch'}


def osu_info(path):
    """Everything worth showing about a difficulty, from a single read of the file."""
    sections = read_osu(path)
    keys = osu_field(sections, 'Difficulty', 'CircleSize')
    mode = osu_field(sections, 'General', 'Mode', '0')
    try:
        kind = f'{float(keys):g}K' if mode == '3' else MODES.get(mode, '')
    except ValueError:
        kind = ''
    return {'title': osu_field(sections, 'Metadata', 'Title'),
            'artist': osu_field(sections, 'Metadata', 'Artist'),
            'creator': osu_field(sections, 'Metadata', 'Creator'),
            'version': osu_field(sections, 'Metadata', 'Version') or os.path.basename(path),
            'kind': kind,
            'bpm': osu_bpm(sections),
            'length': osu_end(sections),
            'made': any(l.startswith(MARKER) for name, lines in sections if name is None
                        for l in lines)}


_BACKGROUND = re.compile(r'\s*0\s*,[^,]*,\s*"?([^",]+)')


def osu_background(path):
    """Full path of the picture a difficulty shows, or '' when it has none.

    Stops at the end of [Events], so asking for a whole list of mapsets stays cheap."""
    inside = False
    try:
        with open(path, encoding='utf-8-sig', errors='replace') as fp:
            for stored in fp:
                stored = stored.strip()
                if stored.startswith('['):
                    if inside:
                        break
                    inside = stored == '[Events]'
                elif inside:
                    found = _BACKGROUND.match(stored)
                    if found:
                        full = os.path.join(os.path.dirname(path), found.group(1).strip())
                        return full if os.path.isfile(full) else ''
    except OSError:
        pass
    return ''


def osu_targets(path, opts, log=lambda m: None):
    """Options.targets() for an existing .osu, without the original speed.

    Returns (targets, audio file name), or None when the file cannot be read."""
    try:
        sections = read_osu(path)
    except OSError as e:
        log(f'[!] {os.path.basename(path)} could not be read ({e}). Skipping...')
        return None
    bpm = osu_bpm(sections) if opts.bpms else None
    targets = [t for t in opts.targets(bpm, log, os.path.basename(path)) if t[0] != 1.0]
    return targets, osu_field(sections, 'General', 'AudioFilename')


def _scaled(text, rate, integer=True):
    try:
        value = float(text)
    except ValueError:
        return text
    return number(value / rate, integer)


def rate_osu(path, rate, job, log=lambda m: None, suffix=None, bpm=None):
    """Write a `rate` times faster copy of an existing .osu beside it.

    Only time is rescaled: hit objects keep their positions, sliders keep their
    lengths, and inherited (green) timing points keep their SV, which is relative to
    the red line above them. `suffix` names the copy (" 1.2x" when left out), and `bpm`
    is the target BPM it was made for, if any."""
    sections = read_osu(path)
    if suffix is None:
        suffix = f' {ratetag(rate)}x'

    folder = os.path.dirname(path)
    audio = osu_field(sections, 'General', 'AudioFilename')
    newaudio = audio
    if audio:
        #The sped-up audio has to stay in the Songs folder for the map to play.
        made = job.audio_for(os.path.join(folder, audio), rate, keep=True)
        newaudio = os.path.basename(made)

    version = osu_field(sections, 'Metadata', 'Version')
    artist = osu_field(sections, 'Metadata', 'Artist')
    tags = job.opts.tags
    title = osu_field(sections, 'Metadata', 'Title')
    creator = osu_field(sections, 'Metadata', 'Creator')

    storyboard = False
    out = []
    for name, lines in sections:
        if name is not None:
            out.append(f'[{name}]')
        elif lines:
            #The format header. Stamp the copy so it can be found and cleaned up later.
            out.append(lines[0])
            out.append(marker_line(rate, os.path.basename(path), bpm))
            continue

        for stored in lines:
            if name == 'General':
                if stored.lower().startswith('audiofilename:'):
                    stored = f'AudioFilename: {newaudio}'
                elif stored.lower().startswith(('previewtime:', 'audioleadin:')):
                    key, value = stored.split(':', 1)
                    stored = f'{key}:{_scaled(value.strip(), rate)}'

            elif name == 'Metadata':
                if stored.lower().startswith('version:'):
                    stored = f'Version:{version}{suffix}'
                elif stored.lower().startswith('beatmapid:'):
                    #This is no longer the submitted map, so do not claim its id.
                    stored = 'BeatmapID:0'
                elif tags and stored.lower().startswith('tags:'):
                    #Only when something was typed - otherwise keep the map's own tags.
                    stored = f'Tags:{tags}'

            elif name == 'Events':
                parts = stored.split(',')
                if stored[:1] in (' ', '_'):
                    #A storyboard command belonging to the sprite above it.
                    stored = _scale_storyboard(stored, rate)
                    storyboard = True
                elif parts[0] in ('2', 'Break') and len(parts) >= 3:
                    parts[1] = _scaled(parts[1], rate)
                    parts[2] = _scaled(parts[2], rate)
                    stored = ','.join(parts)
                elif parts[0] in ('1', 'Video') and len(parts) >= 2:
                    parts[1] = _scaled(parts[1], rate)
                    stored = ','.join(parts)
                elif parts[0] == 'Sample' and len(parts) >= 2:
                    parts[1] = _scaled(parts[1], rate)
                    stored = ','.join(parts)
                    storyboard = True
                elif parts[0] == 'Animation' and len(parts) >= 8:
                    #The frame delay is a duration, so it has to shorten with everything else.
                    parts[7] = _scaled(parts[7], rate)
                    stored = ','.join(parts)
                    storyboard = True
                elif parts[0] == 'Sprite':
                    storyboard = True

            elif name == 'TimingPoints' and ',' in stored:
                parts = stored.split(',')
                parts[0] = _scaled(parts[0], rate, integer=False)
                uninherited = parts[6].strip() != '0' if len(parts) > 6 else _positive(parts[1])
                if uninherited:
                    #Red line: beatLength is ms per beat, so the beat gets shorter.
                    parts[1] = _scaled(parts[1], rate, integer=False)
                stored = ','.join(parts)

            elif name == 'HitObjects' and ',' in stored:
                parts = stored.split(',')
                parts[2] = _scaled(parts[2], rate)
                kind = int(parts[3]) if parts[3].lstrip('-').isdigit() else 0
                if kind & 8 and len(parts) > 5:        #Spinner
                    parts[5] = _scaled(parts[5], rate)
                elif kind & 128 and len(parts) > 5:    #Mania hold
                    end, _, sample = parts[5].partition(':')
                    parts[5] = _scaled(end, rate) + (':' + sample if sample else '')
                stored = ','.join(parts)

            out.append(stored)

    if storyboard:
        log(f'[O] Storyboard in {os.path.basename(path)} rescaled with the chart.')

    #An .osb is shared by every difficulty in the folder, so rescaling it would throw the
    #original out of sync. It has to be left alone, and it will not follow the new speed.
    if files_in(folder, '*.osb'):
        log(f'[!] This mapset has an .osb storyboard, which is shared with the original '
            f'difficulty and cannot be rescaled. It will drift out of sync.')

    target = fit_path(folder, f'{sanitize(artist)} - {sanitize(title)} '
                              f'({sanitize(creator)}) [{sanitize(version)}',
                      f'{suffix}]', '.osu')
    with open(target, 'w', encoding='utf-8') as fp:
        fp.write('\n'.join(out))
        fp.write('\n')
    return target


#Storyboard commands whose second and third fields are a start and an end time. The
#odd ones out are L (start, loop count) and T (trigger name, start, end).
_SB_TIMED = set('FMSVRCP') | {'MX', 'MY'}


def _scale_storyboard(stored, rate):
    """Rescale the times in one storyboard line so the visuals follow the new speed."""
    body = stored.lstrip(' _')
    indent = stored[:len(stored) - len(body)]
    parts = body.split(',')
    cmd = parts[0].strip()

    if cmd == 'L' and len(parts) >= 2:          #Loop: start time, then a loop count
        parts[1] = _scaled(parts[1], rate)
    elif cmd == 'T' and len(parts) >= 4:        #Trigger: name, start, end
        parts[2] = _scaled(parts[2], rate)
        parts[3] = _scaled(parts[3], rate)
    elif cmd in _SB_TIMED and len(parts) >= 4:
        parts[2] = _scaled(parts[2], rate)
        parts[3] = _scaled(parts[3], rate)      #may be blank, which _scaled leaves alone
    else:
        return stored
    return indent + ','.join(parts)


def _positive(text):
    try:
        return float(text) > 0
    except ValueError:
        return True


def osu_head(path, size=8192):
    """The fields near the top of an .osu, without reading the whole file.

    [General] and [Metadata] always come first, so a few kilobytes is enough to know
    what a difficulty is - and a Songs folder holds thousands of these."""
    try:
        with open(path, encoding='utf-8-sig', errors='replace') as fp:
            head = fp.read(size)
    except OSError:
        return {}

    found = {'marker': None}
    for stored in head.splitlines():
        if stored.startswith(MARKER):
            found['marker'] = stored
        elif stored.startswith('[') and stored.endswith(']') and stored not in ('[General]', '[Metadata]'):
            if 'Version' in found and 'AudioFilename' in found:
                break
        elif ':' in stored:
            key, _, value = stored.partition(':')
            if key.strip() in ('AudioFilename', 'Version', 'Title', 'Artist', 'Creator'):
                found[key.strip()] = value.strip()
    return found


class Generated:
    """One rate difficulty this program left in the Songs folder."""

    def __init__(self, path, head):
        self.path = path
        self.folder = os.path.dirname(path)
        self.mapset = os.path.basename(self.folder)
        self.version = head.get('Version', '')
        self.audio = head.get('AudioFilename', '')
        self.marked = bool(head.get('marker'))
        found = RATE_SUFFIX.search(self.version) or MARKER_RATE.search(head.get('marker') or '')
        self.rate = float(found.group(1)) if found else None
        try:
            self.size = os.path.getsize(path)
        except OSError:
            self.size = 0

    @property
    def label(self):
        sure = '' if self.marked else '  (not stamped - identified by its name)'
        return f'{self.mapset}  |  [{self.version}]{sure}'


def find_generated(songs, log=lambda m: None, progress=None, cancelled=lambda: False):
    """Every rate difficulty in the Songs folder that this program made.

    A stamped file is certain. One that merely ends in " 1.2x" is only a guess, so it is
    reported as such rather than quietly swept up with the rest."""
    if not os.path.isdir(songs):
        log(f'[X] {songs} is not a folder.')
        return []

    folders = [e.path for e in os.scandir(songs) if e.is_dir()]
    found = []
    for n, folder in enumerate(folders, 1):
        if cancelled():
            break
        for path in files_in(folder, '*.osu'):
            head = osu_head(path)
            version = head.get('Version', '')
            if head.get('marker') or RATE_SUFFIX.search(version):
                found.append(Generated(path, head))
        if progress:
            progress(n, len(folders))

    found.sort(key=lambda g: (g.mapset.lower(), g.version.lower()))
    return found


def audio_waste(items):
    """Audio files that would stop being used once `items` are deleted.

    A rate's audio is shared by every difficulty made at that rate, so it can only go
    when nothing left in the folder still points at it."""
    doomed = {os.path.normcase(g.path) for g in items}
    waste = {}
    for folder in {g.folder for g in items}:
        wanted = {g.audio for g in items if g.folder == folder and g.audio}
        still = set()
        for path in files_in(folder, '*.osu'):
            if os.path.normcase(path) in doomed:
                continue
            still.add(osu_head(path).get('AudioFilename', ''))
        for name in wanted - still:
            full = os.path.join(folder, name)
            if os.path.isfile(full):
                waste[full] = os.path.getsize(full)
    return waste


def delete_generated(items, log=print, audio=True):
    """Remove the given rate difficulties, and the audio nothing else needs any more."""
    waste = audio_waste(items) if audio else {}
    freed = 0
    gone = 0

    for g in items:
        try:
            os.remove(g.path)
        except OSError as e:
            log(f'[!] Could not remove {os.path.basename(g.path)} ({e}).')
            continue
        freed += g.size
        gone += 1
        log(f'[O] Removed: {os.path.basename(g.path)}')

    for path, size in waste.items():
        #Only now that the .osu files are gone: if one failed to delete, it still needs
        #its audio, so check once more rather than trusting the earlier scan.
        folder = os.path.dirname(path)
        name = os.path.basename(path)
        if any(osu_head(p).get('AudioFilename') == name for p in files_in(folder, '*.osu')):
            continue
        try:
            os.remove(path)
        except OSError as e:
            log(f'[!] Could not remove {name} ({e}).')
            continue
        freed += size
        log(f'[O] Removed: {name}')

    log(f'\n(i) Removed {gone} difficulties, freeing {human(freed)}.')
    return gone, freed


def human(size):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return f'{size:.0f} {unit}' if unit == 'B' else f'{size:.1f} {unit}'
        size /= 1024


def run_rates(paths, opts, log=print, progress=None, cancelled=lambda: False):
    """Add rate difficulties to beatmaps that are already in the Songs folder."""
    if not opts.wants_more():
        log('[X] Pick at least one rate. The original speed is already in your Songs folder.')
        return []

    job = Job(opts, log)
    created = []

    #What to make of each difficulty. A BPM target is a different rate per difficulty.
    plans = []
    for path in paths:
        found = osu_targets(path, opts, log)
        if found and found[0]:
            plans.append((path, *found))

    #Encode every rate of every song first so the pool can work on all of them at once.
    wanted = []
    for path, targets, audio in plans:
        if audio:
            src = os.path.join(os.path.dirname(path), audio)
            wanted += [(src, rate, True) for rate, _, _ in targets]

    total = len(dict.fromkeys(wanted)) + sum(len(t) for _, t, _ in plans)
    done = 0

    def step(*_):
        nonlocal done
        done += 1
        if progress:
            progress(done, total)

    job.transcode(wanted, progress=lambda d, t: step(), cancelled=cancelled)

    for path, targets, _ in plans:
        for rate, suffix, bpm in targets:
            if cancelled():
                log('[X] Cancelled.')
                return created
            try:
                made = rate_osu(path, rate, job, log, suffix, bpm)
            except Exception as e:
                log(f'[!] {os.path.basename(path)} at {ratetag(rate)}x failed ({e}). Skipping...')
            else:
                created.append(made)
                log(f'[O] Created: {os.path.basename(made)}')
            step()

    #Nothing here is scratch: every file created has to stay for osu! to play it.
    job.tempfiles = []
    log('\n(i) Press F5 in osu! song select to make the new difficulties show up.')
    return created


def unique_path(path):
    """`path`, or `path (2)`, `path (3)`... when that is already taken.

    Used for anything this program writes beside a file it was given, so the input is
    never overwritten."""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(f'{stem} ({n}){ext}'):
        n += 1
    return f'{stem} ({n}){ext}'


#Containers that are already compressed. Deflating them again costs time for nothing.
_STORED = {'.mp3', '.ogg', '.opus', '.m4a', '.flac', '.jpg', '.jpeg', '.png',
           '.mp4', '.avi', '.flv', '.webm', '.mkv'}


def pack_folder(folder, target):
    """Zip everything under `folder` into `target`, keeping the relative layout."""
    with zipfile.ZipFile(target, 'w') as osz:
        for path in sorted(walk(folder)):
            entry = os.path.relpath(path, folder).replace(os.sep, '/')
            kind = (zipfile.ZIP_STORED if os.path.splitext(path)[1].lower() in _STORED
                    else zipfile.ZIP_DEFLATED)
            osz.write(path, entry, compress_type=kind)
    return target


def run_osz(archives, opts, outdir=None, log=print, progress=None, cancelled=lambda: False):
    """Add rate difficulties to existing .osz mapsets and write them out as new .osz files.

    An .osz is an ordinary beatmap that has been zipped, so it goes through the same
    rescaling as a mapset in the Songs folder (rate_osu). Everything in the original is
    kept as it was and the rate difficulties and their audio are added next to it. The
    result is a new file named `<name> (rates).osz`; the one that was dropped in is never
    touched."""
    if not opts.wants_more():
        log('[X] Pick at least one rate. An .osz is only useful here for the rates made from it.')
        return []

    job = Job(opts, log)
    created = []
    work = []      #(archive, folder, [.osu paths]) for everything that opened

    def finish():
        job.cleanup()
        if opts.compress:
            for _, folder, _ in work:
                rmtree(folder, ignore_errors=True)

    try:
        for archive in archives:
            where = outdir or os.path.dirname(os.path.abspath(archive))
            os.makedirs(where, exist_ok=True)
            stem = sanitize(os.path.splitext(os.path.basename(archive))[0])
            folder = unique_path(os.path.join(where, stem))
            try:
                with zipfile.ZipFile(archive) as z:
                    z.extractall(folder)
            except (zipfile.BadZipFile, OSError) as e:
                log(f'[!] {os.path.basename(archive)} could not be opened ({e}). Ignoring...')
                rmtree(folder, ignore_errors=True)
                continue

            work.append((archive, folder, []))
            for path in sorted(walk(folder)):
                if os.path.splitext(path)[1].lower() != '.osu':
                    continue
                if osu_head(path).get('marker'):
                    #Already a rate difficulty from this program; rating it again would
                    #stack suffixes ("Normal 1.2x 1.2x").
                    log(f'[!] {os.path.basename(path)} is already a rate difficulty. Skipping...')
                    continue
                found = osu_targets(path, opts, log)
                if found and found[0]:
                    work[-1][2].append((path, *found))

            if not work[-1][2]:
                log(f'[!] {os.path.basename(archive)} holds no difficulties to rate. Ignoring...')

        wanted = []
        for _, _, osus in work:
            for path, targets, audio in osus:
                if audio:
                    src = os.path.join(os.path.dirname(path), audio)
                    wanted += [(src, rate, True) for rate, _, _ in targets]

        total = len(dict.fromkeys(wanted)) + sum(len(t) for _, _, o in work for _, t, _ in o)
        done = 0

        def step(*_):
            nonlocal done
            done += 1
            if progress:
                progress(done, total)

        job.transcode(wanted, progress=lambda d, t: step(), cancelled=cancelled)

        for archive, folder, osus in work:
            made = 0
            for path, targets, _ in osus:
                for rate, suffix, bpm in targets:
                    if cancelled():
                        log('[X] Cancelled.')
                        return created
                    try:
                        out = rate_osu(path, rate, job, log, suffix, bpm)
                    except Exception as e:
                        log(f'[!] {os.path.basename(path)} at {ratetag(rate)}x failed ({e}). Skipping...')
                    else:
                        made += 1
                        log(f'[O] Created: {os.path.basename(out)}')
                    step()

            if not made:
                continue
            if opts.compress:
                where = outdir or os.path.dirname(os.path.abspath(archive))
                stem = sanitize(os.path.splitext(os.path.basename(archive))[0])
                target = unique_path(os.path.join(where, f'{stem} (rates).osz'))
                pack_folder(folder, target)
                log(f'[O] Packed: {os.path.basename(target)}')
                created.append(target)
            else:
                created.append(folder)
    finally:
        finish()

    return created


def run(inputs, opts, outdir=None, log=print, progress=None, cancelled=lambda: False):
    """Convert every input and return the list of files created.

    `inputs` is a mix of .mc files, .mcz/.zip Malody archives and .osz mapsets. Malody
    charts are converted to .osz (see _run_charts); an .osz is given the chosen rates."""
    oszs, others = [], []
    for x in inputs:
        if os.path.isfile(x) and os.path.splitext(x)[1].lower() == '.osz':
            oszs.append(x)
        else:
            others.append(x)

    created = []
    if oszs:
        created += run_osz(oszs, opts, outdir, log, progress, cancelled)
        if cancelled():
            return created
    if others or not oszs:
        created += _run_charts(others, opts, outdir, log, progress, cancelled)
    return created


def _run_charts(inputs, opts, outdir=None, log=print, progress=None, cancelled=lambda: False):
    """Convert Malody charts and return the list of .osz files created.

    `inputs` is a mix of .mc files and .mcz/.zip archives. Loose .mc files are packed
    together into one mapset, while each archive becomes a mapset of its own."""
    loose, archives = [], []
    for x in inputs:
        if os.path.isdir(x):
            log(f'[!] {os.path.basename(x)} is a directory, not a file. Ignoring...')
        elif not os.path.isfile(x):
            log(f'[!] {os.path.basename(x)} is not found. Ignoring...')
        elif os.path.splitext(x)[1].lower() == '.mc':
            loose.append(x)
        elif os.path.splitext(x)[1].lower() in ('.mcz', '.zip'):
            archives.append(x)
        else:
            log(f'[!] {os.path.basename(x)} is not a supported file type. Ignoring...')

    if not loose and not archives:
        log('[X] None of those files are supported. This program accepts .mc, .mcz, .zip and .osz.')
        return []

    if outdir is None:
        outdir = os.path.dirname(os.path.abspath((loose + archives)[0]))
    os.makedirs(outdir, exist_ok=True)

    #Groups of (mapset name, .mc files, folder to delete afterwards).
    groups = []
    if loose:
        groups.append([None, loose, None])
    for archive in archives:
        folder = os.path.splitext(archive)[0]
        #zipfile does not care about the extension, so there is no need to rename a .mcz
        #back and forth - a crash in between used to leave it as a .zip.
        with zipfile.ZipFile(archive) as z:
            z.extractall(folder)
        found = [f for f in walk(folder) if os.path.splitext(f)[1].lower() == '.mc']
        groups.append([os.path.basename(folder), found, folder])

    job = Job(opts, log)
    created = []

    #Read every chart first. Knowing all of them up front is what lets the audio be
    #encoded in parallel instead of one song at a time in the middle of converting.
    charts = {}
    for gi, (_, files, _) in enumerate(groups):
        for path in files:
            if cancelled():
                log('[X] Cancelled.')
                return created
            try:
                charts[path] = (gi, Chart(path))
            except Skipped as why:
                log(f'[!] {os.path.basename(path)} {why}. Ignoring...')
            except Exception as e:
                log(f'[!] {os.path.basename(path)} could not be read ({e}). Ignoring...')

    if not charts:
        log('[X] None of those files held a Key difficulty.')
        return created

    #Worked out once per chart: a BPM target is a different rate for each of them.
    targets = {path: opts.targets(chart.bpm, log, os.path.basename(path))
               for path, (_, chart) in charts.items()}

    wanted = []
    for path, (_, chart) in charts.items():
        if chart.audio:
            src = os.path.join(os.path.dirname(path), chart.audio)
            wanted += [(src, rate, False) for rate, _, _ in targets[path]]

    total = len(dict.fromkeys(wanted)) + len(charts)
    done = 0

    def step(*_):
        nonlocal done
        done += 1
        if progress:
            progress(done, total)

    try:
        job.transcode(wanted, progress=lambda d, t: step(), cancelled=cancelled)

        for gi, (name, files, folder) in enumerate(groups):
            osus, extras, picked = [], [], []
            for path in files:
                if path not in charts:
                    continue
                if cancelled():
                    log('[X] Cancelled.')
                    return created
                chart = charts[path][1]
                _, made, audios = job.convert(path, chart, targets[path])
                step()

                log(f'[O] Converted: {os.path.basename(path)}')
                osus += made
                extras += audios + chart.backgrounds + chart.samples
                picked.append(chart)

            if not osus:
                continue
            if name is None:
                name = mapset_name(picked, files, log)
            if opts.compress:
                created.append(build_osz(name, osus, extras, outdir, log))
            else:
                created += [p for p, _ in osus]

            if folder and opts.compress:
                rmtree(folder, ignore_errors=True)
    finally:
        job.cleanup()

    return created
