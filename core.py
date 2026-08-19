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
import zipfile
import subprocess
from shutil import rmtree, which

VERSION = 'Final-fork2'
DATE = 'August 20th, 2026'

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


def findffmpeg():
    exe = which('ffmpeg')
    if exe:
        return exe
    #Fall back to an ffmpeg.exe dropped next to the program.
    here = os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__))
    local = os.path.join(here, 'ffmpeg.exe')
    return local if os.path.isfile(local) else None


FFMPEG = findffmpeg()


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


class Skipped(Exception):
    """A file we deliberately do not convert. Not a failure, just not for us."""


class Options:
    def __init__(self, rates=None, keeppitch=True, tomp3=True, compress=True):
        self.rates = sorted({round(float(r), 4) for r in (rates or [])} | {1.0})
        self.keeppitch = keeppitch   #False gives a nightcore style pitch shift
        self.tomp3 = tomp3           #convert the audio to mp3 even at 1.0x
        self.compress = compress     #pack the results into .osz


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

    def diffname(self, rate):
        suffix = '' if rate == 1 else f' {ratetag(rate)}x'
        return f'{sanitize(self.artist)} - {sanitize(self.title)} ' \
               f'({sanitize(self.creator)}) [{sanitize(self.version + suffix)}].osu'

    def write(self, target, rate, audio, log=lambda m: None):
        """Write this chart to `target` as an .osu playing `rate` times faster."""
        col = lambda column: int(512 * (2 * column + 1) / (2 * self.keys))
        suffix = '' if rate == 1 else f' {ratetag(rate)}x'
        preview = int(self.preview / rate) if self.preview >= 0 else self.preview

        with open(target, mode='w', encoding='utf-8') as osu:
            osu.write('\n'.join([
                'osu file format v14',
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
                'Source:Malody',
                'Tags:',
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
                if kind:
                    osu.write(f'{time/rate},{-100/value},{sign},1,0,0,0,0\n')
                else:
                    osu.write(f'{time/rate},{60000/(value*rate)},{sign},1,0,0,1,0\n')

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
        ismp3 = os.path.splitext(src)[1].lower() == '.mp3'
        ext = '.mp3' if self.opts.tomp3 else os.path.splitext(src)[1]
        out = os.path.join(os.path.dirname(src), f'{stem}{suffix}{ext}')

        key = os.path.normcase(os.path.abspath(out))
        if key in self.audiocache:
            return self.audiocache[key]

        if rate == 1 and (ismp3 or not self.opts.tomp3):
            #Nothing to do: right speed, right container. Re-encoding would only lose quality.
            self.audiocache[key] = src
            return src

        if not FFMPEG:
            if not self.warnedffmpeg:
                self.log('[!] ffmpeg was not found, so the audio is packed as it is.')
                self.warnedffmpeg = True
            self.audiocache[key] = src
            return src

        cmd = [FFMPEG, '-y', '-loglevel', 'error', '-i', src]
        if rate != 1:
            if self.opts.keeppitch:
                cmd += ['-filter:a', tempofilter(rate)]
            else:
                #Nightcore style: speed the samples up and let the pitch rise with them.
                #asetrate needs the real sample rate of the source, not an assumed one.
                sr = samplerate(src)
                cmd += ['-filter:a', f'asetrate={sr}*{rate:.6f},aresample={sr}']
        cmd += ['-vn', '-c:a', 'libmp3lame', '-q:a', '2', out]

        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, creationflags=NOWINDOW)
        except Exception as e:
            self.log(f'[!] Could not transcode {os.path.basename(src)} ({e}). Packing the original.')
            self.audiocache[key] = src
            return src

        if not keep:
            self.tempfiles.append(out)
        self.audiocache[key] = out
        self.log(f'[O] Audio: {os.path.basename(out)}')
        return out

    def convert(self, path):
        """Convert one .mc into an .osu per rate. Returns a Mapset piece."""
        chart = Chart(path)
        if chart.early:
            self.log(f'[!] {chart.early} note(s) in {os.path.basename(path)} start before '
                     f'the audio does and were dropped.')

        source = os.path.join(os.path.dirname(path), chart.audio) if chart.audio else ''
        osus, audios = [], []
        for rate in self.opts.rates:
            suffix = '' if rate == 1 else f' {ratetag(rate)}x'
            target = f'{os.path.splitext(path)[0]}{suffix}.osu'
            audio = self.audio_for(source, rate) if source else ''
            chart.write(target, rate, os.path.basename(audio) if audio else '', self.log)
            osus.append((target, chart.diffname(rate)))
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
        for cfg in glob.glob(os.path.join(base, 'osu!.*.cfg')):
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


def _scaled(text, rate, integer=True):
    try:
        value = float(text)
    except ValueError:
        return text
    value /= rate
    return str(int(round(value))) if integer else f'{value:g}'


def rate_osu(path, rate, job, log=lambda m: None):
    """Write a `rate` times faster copy of an existing .osu beside it.

    Only time is rescaled: hit objects keep their positions, sliders keep their
    lengths, and inherited (green) timing points keep their SV, which is relative to
    the red line above them."""
    sections = read_osu(path)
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
    title = osu_field(sections, 'Metadata', 'Title')
    creator = osu_field(sections, 'Metadata', 'Creator')

    storyboard = False
    out = []
    for name, lines in sections:
        if name is not None:
            out.append(f'[{name}]')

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

            elif name == 'Events':
                parts = stored.split(',')
                if parts[0] in ('2', 'Break') and len(parts) >= 3:
                    parts[1] = _scaled(parts[1], rate)
                    parts[2] = _scaled(parts[2], rate)
                    stored = ','.join(parts)
                elif parts[0] in ('1', 'Video') and len(parts) >= 2:
                    parts[1] = _scaled(parts[1], rate)
                    stored = ','.join(parts)
                elif parts[0] in ('Sprite', 'Animation', 'Sample') or stored[:1] in (' ', '_'):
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
        log(f'[!] {os.path.basename(path)} has a storyboard, which is left at its original '
            f'timing and will drift out of sync.')

    target = os.path.join(folder, f'{sanitize(artist)} - {sanitize(title)} '
                                  f'({sanitize(creator)}) [{sanitize(version + suffix)}].osu')
    with open(target, 'w', encoding='utf-8') as fp:
        fp.write('\n'.join(out))
        fp.write('\n')
    return target


def _positive(text):
    try:
        return float(text) > 0
    except ValueError:
        return True


def run_rates(paths, opts, log=print, progress=None, cancelled=lambda: False):
    """Add rate difficulties to beatmaps that are already in the Songs folder."""
    rates = [r for r in opts.rates if r != 1.0]
    if not rates:
        log('[X] Pick at least one rate. The original speed is already in your Songs folder.')
        return []

    job = Job(opts, log)
    created = []
    total = len(paths) * len(rates) or 1
    done = 0

    for path in paths:
        for rate in rates:
            if cancelled():
                log('[X] Cancelled.')
                return created
            try:
                made = rate_osu(path, rate, job, log)
            except Exception as e:
                log(f'[!] {os.path.basename(path)} at {ratetag(rate)}x failed ({e}). Skipping...')
            else:
                created.append(made)
                log(f'[O] Created: {os.path.basename(made)}')
            done += 1
            if progress:
                progress(done, total)

    #Nothing here is scratch: every file created has to stay for osu! to play it.
    job.tempfiles = []
    log('\n(i) Press F5 in osu! song select to make the new difficulties show up.')
    return created


def run(inputs, opts, outdir=None, log=print, progress=None, cancelled=lambda: False):
    """Convert every input and return the list of .osz files created.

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
        log('[X] None of those files are supported. This program accepts .mc, .mcz and .zip.')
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

    total = sum(len(g[1]) for g in groups) or 1
    done = 0
    job = Job(opts, log)
    created = []

    try:
        for name, files, folder in groups:
            osus, extras, last = [], [], None
            for path in files:
                if cancelled():
                    log('[X] Cancelled.')
                    return created
                try:
                    chart, made, audios = job.convert(path)
                except Skipped as why:
                    log(f'[!] {os.path.basename(path)} {why}. Ignoring...')
                    continue
                except Exception as e:
                    log(f'[!] {os.path.basename(path)} could not be read ({e}). Ignoring...')
                    continue
                finally:
                    done += 1
                    if progress:
                        progress(done, total)

                log(f'[O] Converted: {os.path.basename(path)}')
                osus += made
                extras += audios + chart.backgrounds + chart.samples
                last = chart

            if not osus:
                continue
            if opts.compress:
                created.append(build_osz(name or f'{last.artist} - {last.title}',
                                         osus, extras, outdir, log))
            else:
                created += [p for p, _ in osus]

            if folder and opts.compress:
                rmtree(folder, ignore_errors=True)
    finally:
        job.cleanup()

    return created
