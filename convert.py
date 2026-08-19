import os
import json
import sys
import zipfile
import bisect
import re
import subprocess
from shutil import rmtree, which
from msvcrt import getch
import ctypes
import traceback
from datetime import datetime

lastfile = "N/A"
version = "Final-fork1"
date = "August 20th, 2026"

#Rate difficulties keep the original pitch. Set this to False for a nightcore style
#pitch shift, where the audio is simply played back faster.
KEEPPITCH = True

#Characters Windows refuses in a file name. Titles straight out of .mc files
#regularly contain ':' or '?', which used to crash the program while compressing.
def sanitize(name):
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

FFMPEG = findffmpeg()
audiocache = {}
tempfiles = []

def samplerate(src, default=44100):
    probe = which('ffprobe') or (os.path.join(os.path.dirname(FFMPEG), 'ffprobe.exe') if FFMPEG else None)
    if not probe or not os.path.isfile(probe):
        return default
    try:
        out = subprocess.run([probe, '-v', 'error', '-select_streams', 'a:0', '-show_entries',
                              'stream=sample_rate', '-of', 'default=nw=1:nk=1', src],
                             check=True, capture_output=True, text=True).stdout.strip()
        return int(out.splitlines()[0])
    except Exception:
        return default

def to_mp3(src, rate):
    """Return an mp3 of src playing at the given rate, transcoding it if needed.

    osu! is happiest with mp3 audio, and a rate difficulty needs its own copy of the
    song anyway, so both jobs are done here. The result is cached because every
    difficulty of a mapset points at the same file."""
    if not os.path.isfile(src):
        return src

    stem = os.path.splitext(os.path.basename(src))[0]
    suffix = '' if rate == 1 else f' {ratetag(rate)}x'
    out = os.path.join(os.path.dirname(src), f'{stem}{suffix}.mp3')

    key = os.path.normcase(os.path.abspath(out))
    if key in audiocache:
        return audiocache[key]

    if rate == 1 and os.path.splitext(src)[1].lower() == '.mp3':
        audiocache[key] = src  #already mp3 at the right speed, re-encoding would only lose quality
        return src

    if not FFMPEG:
        print(f'[!] AudioWarning: ffmpeg was not found, so {os.path.basename(src)} is packed as is.')
        audiocache[key] = src
        return src

    cmd = [FFMPEG, '-y', '-loglevel', 'error', '-i', src]
    if rate != 1:
        if KEEPPITCH:
            cmd += ['-filter:a', tempofilter(rate)]
        else:
            #Nightcore style: speed the samples up and let the pitch rise with them.
            #asetrate needs the real sample rate of the source, not an assumed one.
            sr = samplerate(src)
            cmd += ['-filter:a', f'asetrate={sr}*{rate:.6f},aresample={sr}']
    cmd += ['-vn', '-c:a', 'libmp3lame', '-q:a', '2', out]

    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except Exception as e:
        print(f'[!] AudioWarning: could not transcode {os.path.basename(src)} ({e}). Packing the original.')
        audiocache[key] = src
        return src

    tempfiles.append(out)
    audiocache[key] = out
    print(f'[O] Audio: {os.path.basename(out)}')
    return out

try:
    ctypes.windll.kernel32.SetConsoleTitleW(f"Malody to osu!mania Converter v{version}") #https://stackoverflow.com/questions/7387276
    
    if getattr(sys, 'frozen', False):
        os.chdir(os.path.dirname(sys.executable))
        #https://codeday.me/ko/qa/20190316/78831.html
        
    print(f"Malody to osu!mania Converter v{version}")
    print(date)
    print("by Jakads\n\n")
    
    def choose():
        choice = getch().decode()
        while choice not in 'yYnN':
            choice = getch().decode()
        
        if choice in 'nN':
            return 0
        
        else:
            return 1
    
    """
    if len(sys.argv) > 1 and sys.argv[1] == '--:update': #added ":" to disallow user to view this message by dragging in files
    #checks the first condition first so it will not give IndexError
        if os.path.isfile(sys.argv[2]):
            os.remove(sys.argv[2])
        else:
            print(f'[X] Failed to remove the temporary batch file({sys.argv[2]}). Please remove it manually. This message is not supposed to be shown.\n')
        print(f"[O] Successfully updated to v{version}! :D\n[!] Would you like to check out the changelog? (Y/N)\n")
        if choose():
            webbrowser.open('https://github.com/jakads/Malody-to-Osumania#changelog')
        del sys.argv[1], sys.argv[1] #Deleting second element twice actually deletes second and third
    
    print("(i) Checking for new updates . . .")
    try:
        latest = requests.get('https://github.com/jakads/Malody-to-Osumania/raw/master/version.txt')
        latest.raise_for_status()
        print(f"\n(i) Latest Version = v{latest.text}")
    
        if latest.text != version:
            print("\n[!] New update is available! Would you like to download? (Y/N)")
            if not choose():
                print("(i) Skipping the update.\n\n")
    
            else:
                print("(i) Downloading . . .")
                exe = requests.get("https://github.com/jakads/Malody-to-Osumania/raw/master/convert.exe", stream=True)
                exe.raise_for_status()
                total = int(exe.headers.get('content-length'))
                progress = tqdm(total=total, unit='B', unit_scale=True, unit_divisor=1024, ncols=80) #https://github.com/tqdm/tqdm/wiki/How-to-make-a-great-Progress-Bar
                rand=''.join(random.choice(string.ascii_letters + string.digits) for i in range(16)) #https://pynative.com/python-generate-random-string/
                filename=os.path.basename(sys.executable)
                with open(f"{rand}.exe", 'wb') as f: #https://stackoverflow.com/questions/37573483
                    for chunk in exe.iter_content(chunk_size=8192):
                        if chunk:
                            progress.update(8192)
                            f.write(chunk)
                with open(f'{rand}.bat', 'w', encoding='utf-8') as f:
                    f.write('\n'.join(['@echo off',
                                       'echo (i) Restarting . . .',
                                       "echo (i) All the files you've dragged in will be converted very soon!",
                                       'timeout /t 5 /nobreak >nul',
                                       f'del "{filename}"',
                                       f'rename {rand}.exe "{filename}"',
                                       'cls',
                                       '"{0}" --:update {1}.bat {2}'.format(filename, rand, ' '.join(f'"{file}\"' for file in sys.argv[1:]) if len(sys.argv)>1 else '')])) #https://stackoverflow.com/questions/12007686
                os.startfile(f'{rand}.bat')
                sys.exit()
                
        else:
            print("\n[O] Your program is as good as new! We're good to go.\n\n")
    except Exception as e:
        print("\n[!] Error while connecting:", e)
        print("\n[!] Connection to GitHub failed. Will just continue...\n\n")
    """
        
    def recursive_file_gen(mydir):
        for root, dirs, files in os.walk(mydir):
            for file in files:
                yield os.path.join(root, file)
                #https://stackoverflow.com/questions/2865278
    
    def convert(i, bgtmp, soundtmp, osutmp):
        global lastfile
        lastfile = f'{i} (Crashed while reading)'

        try:
            with open(f'{i}',encoding='utf-8') as mc:
                mcFile = json.loads(mc.read())
            mcFile['meta']['mode']
        except:
            print(f"[!] FileWarning: {os.path.basename(i)} is not a valid .mc file. Ignoring...")
            return 1
    
        if not mcFile['meta']['mode'] == 0:
            print(f"[!] KeyWarning: {os.path.basename(i)} is not a Key difficulty. Ignoring...")
            return 1

        ms = lambda beats, bpm, offset: 1000*(60/bpm)*beats+offset
        #beats = [measure, nth beat, divisor]. Malody writes the divisor as 0 whenever the
        #numerator is 0, so guard the division instead of trusting the file.
        beat = lambda b: b[0] + (b[1]/b[2] if b[2] else 0)
        col = lambda column, keys: int(512*(2*column+1)/(2*keys))

        line = mcFile['time']
        meta = mcFile['meta']
        note = mcFile['note']
        sv = mcFile.get('effect') or []
        soundnote = {}

        keys = meta.get("mode_ext",{}).get("column",0)
        if not keys:
            print(f"[!] KeyWarning: {os.path.basename(i)} does not declare a key count. Ignoring...")
            return 1

        for x in note:
            if x.get('type',0):
                soundnote = x
    
        bpm = [line[0]['bpm']]
        bpmoffset = [-soundnote.get('offset',0)]
    
        if len(line)>1:
            j=0
            lastbeat=line[0]['beat']
            for x in line[1:]:
                bpm.append(x['bpm'])
                bpmoffset.append(ms(beat(x['beat'])-beat(lastbeat),line[j]['bpm'],bpmoffset[j]))
                j+=1
                lastbeat=x['beat']

        if any(b<=0 for b in bpm):
            print(f"[!] BPMWarning: {os.path.basename(i)} contains a non-positive BPM. Ignoring...")
            return 1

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
        #onto one timestamp, so take whichever reading actually moves forwards in time and
        #fall back to the fraction when both do, which keeps older charts working.
        sign = int(line[0].get('sign',4)) or 4
        svfrac = [beat(n['beat']) for n in sv]
        svgrid = [n['beat'][0]*sign + n['beat'][1] + n['beat'][2]/48 for n in sv]
        svbeat = svgrid if (svfrac != sorted(svfrac) and svgrid == sorted(svgrid)) else svfrac

        global title, artist #I know using global is a bad practice but c'mon
        title = meta["song"]["title"]
        artist = meta["song"]["artist"]
    
        preview = meta.get('preview',-1)
        titleorg = meta['song'].get('titleorg',title)
        artistorg = meta['song'].get('artistorg',artist)
    
        background = meta.get("background","")
        if not background=="": bgtmp.append(f'{os.path.dirname(i)}\\{background}')
        sound = soundnote.get("sound","")
        creator = meta["creator"]
        version = meta["version"]

        #Per-note hitsound samples sit next to the .mc and have to travel with the mapset,
        #otherwise the .osu points at files that never made it into the .osz.
        for n in note:
            hit = n.get('sound')
            if hit and not n.get('type',0):
                soundtmp.append(f'{os.path.dirname(i)}\\{hit.replace(chr(34),"")}')

        lastfile = f'{i} (Crashed while converting)'

        #Build the chart once at its original speed. A rate difficulty is nothing more
        #than this same data with every timestamp divided by the rate, so the parsing
        #work is not repeated per rate.

        #osu! expects [TimingPoints] in chronological order. Writing every red line
        #first and every green line afterwards leaves multi-BPM charts out of order,
        #so collect both kinds and sort them (red before green on ties).
        points = []
        for x in range(len(bpm)):
            points.append([bpmoffset[x], 0, bpm[x], int(line[x].get("sign",4))])

        #Newer Malody releases renamed the scroll velocity key from "scroll" to "scale";
        #reading only "scroll" made every modern SV chart die with a KeyError.
        svkey = lambda n: n.get('scroll', n.get('scale', 1))
        lastsv = None
        lastsection = None
        for n, bt in zip(sv, svbeat):
            if at(bt) < bpmoffset[0]:
                continue
            j = section(bt)

            #osu!mania reads a green line as beatLength = -100/SV and only honours
            #0.01x~10x, so clamp here instead of letting the client do it silently.
            value = svkey(n)
            value = min(max(abs(value), 0.01), 10) if value else 0.01

            #A red line resets the scroll speed to 1.0x, so the first green line after
            #one must be written even when its value did not change.
            if value == lastsv and j == lastsection:
                continue
            lastsv, lastsection = value, j

            points.append([at(bt), 1, value, int(line[j].get("sign",4))])

        points.sort(key=lambda p: (p[0], p[1]))

        objects = []
        early = 0
        for n in note:
            if n.get('type',0):
                continue

            #The old build tested the note against an absolute time computed with the
            #wrong BPM section, which dropped valid notes in multi-BPM charts.
            start = at(beat(n['beat']))
            if start < 0:
                early += 1
                continue

            end = at(beat(n['endbeat'])) if n.get('endbeat') is not None else None
            if n.get('sound') == None:
                tail = '0:'
            else:  #Hitsound Note
                tail = '{0}:{1}'.format(n.get('vol',100), n['sound'].replace('"',''))
            objects.append((n["column"], start, end, tail))

        if early:
            print(f'[!] TimeWarning: {early} note(s) in {os.path.basename(i)} start before the audio does and were dropped.')

        for rate in rates:
            suffix = '' if rate == 1 else f' {ratetag(rate)}x'
            target = f'{os.path.splitext(i)[0]}{suffix}.osu'
            #osu! identifies a difficulty by its file name, so give it the name osu!
            #expects rather than "<mc file name>.mc.osu".
            osutmp.append((target, f'{sanitize(artist)} - {sanitize(title)} ({sanitize(creator)}) [{sanitize(version + suffix)}].osu'))

            audio = os.path.basename(to_mp3(f'{os.path.dirname(i)}\\{sound}', rate)) if sound else ''
            if sound:
                soundtmp.append(to_mp3(f'{os.path.dirname(i)}\\{sound}', rate))

            emit(target, rate, audio, points, objects, keys, background,
                 title, titleorg, artist, artistorg, creator, version + suffix,
                 int(preview/rate) if preview >= 0 else preview)

        return 0

    def emit(target, rate, audio, points, objects, keys, background,
             title, titleorg, artist, artistorg, creator, version, preview):
        col = lambda column, keys: int(512*(2*column+1)/(2*keys))

        with open(target,mode='w',encoding='utf-8') as osu:
            osuformat = ['osu file format v14',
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
                         f'Title:{title}',
                         f'TitleUnicode:{titleorg}',
                         f'Artist:{artist}',
                         f'ArtistUnicode:{artistorg}',
                         f'Creator:{creator}',
                         f'Version:{version}',
                         'Source:Malody',
                         'Tags:Malody',
                         'BeatmapID:0',
                         'BeatmapSetID:-1',
                         '',
                         '[Difficulty]',
                         'HPDrainRate:8',
                         f'CircleSize:{keys}',
                         'OverallDifficulty:8',
                         'ApproachRate:5',
                         'SliderMultiplier:1.4',
                         'SliderTickRate:1',
                         '',
                         '[Events]',
                         '//Background and Video events',
                         f'0,0,\"{background}\",0,0',
                         '',
                         '[TimingPoints]\n']
            osu.write('\n'.join(osuformat))
            #https://thrillfighter.tistory.com/310

            #Playing the chart `rate` times faster means every timestamp happens that much
            #sooner, and every red line ticks that much quicker. Green lines are relative
            #to the red line they sit under, so their SV value is left alone.
            for time, kind, value, sign in points:
                if kind:
                    osu.write(f'{time/rate},{-100/value},{sign},1,0,0,0,0\n')
                else:
                    osu.write(f'{time/rate},{60000/(value*rate)},{sign},1,0,0,1,0\n')

            osu.write('\n\n[HitObjects]')

            seen = set()
            dupes = 0
            for column, start, end, tail in objects:
                start = int(start/rate)
                if (start, column) in seen:
                    dupes += 1
                    continue
                seen.add((start, column))

                osu.write(f'\n{col(column, keys)},192,{start}')

                end = int(end/rate) if end is not None else None
                if end is None or end <= start:  #Regular Note (or a zero length hold)
                    osu.write(',1,0,0:0:0:')
                else:  #Long Note
                    osu.write(f',128,0,{end}:0:0:0:')

                osu.write(tail)

        if dupes:
            print(f'[!] NoteWarning: {dupes} overlapping note(s) in {os.path.basename(target)} were merged.')


    def compress(compressname, name, bglist, soundlist):
        global lastfile
        osz = zipfile.ZipFile(f'{sanitize(compressname)}.osz','w')

        taken = set()
        for path, entry in name:
            lastfile = f'{path} (Crashed while compressing)'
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
            print(f'[O] Compressed: {entry}')
        if not len(bglist)==0:
            for i in bglist:
                lastfile = f'{i} (Crashed while compressing)'
                if os.path.isfile(i):
                    osz.write(i, os.path.basename(i))
                    print(f'[O] Compressed: {os.path.basename(i)}')
                else:
                    print(f'[!] {os.path.basename(i)} is not found and thus not compressed.')
        if not len(soundlist)==0:
            for i in soundlist:
                lastfile = f'{i} (Crashed while compressing)'
                if os.path.isfile(i):
                    osz.write(i, os.path.basename(i))
                    print(f'[O] Compressed: {os.path.basename(i)}\n')
                else:
                    print(f'[!] {os.path.basename(i)} is not found and thus not compressed.')
        osz.close()
        oszname.append(f'{sanitize(compressname)}.osz')
    
    if len(sys.argv)<=1:
        print("(i) Drag .mc or .mcz/.zip files into this program to convert them to .osu or .osz!")
        print("(i) Press any key to exit.")
        getch()
        sys.exit()
    
    MCDragged = False
    MCValid = False
    ZIPDragged = False
    #FolderDragged = False
    mcname = []
    zipname = []
    foldername = []
    oszname = []

    mctmp = []
    print('(i) Checking file validity . . .\n')
    for x in sys.argv[1:]:
        lastfile = f'{x} (Crashed while checking)'
        if os.path.isdir(x):
            #zipname.append(os.path.splitext(x)[0])
            #FolderDragged = True
            print(f"[!] FileWarning: {os.path.basename(x)} is a directory, not a file. Ignoring...")
        elif not os.path.isfile(x):
            print(f"[!] FileWarning: {os.path.basename(x)} is not found. You normally aren't supposed to see this message. Ignoring...")
        elif os.path.splitext(x)[1].lower() == ".mc":
            mctmp.append(x)
            MCDragged = True
        elif os.path.splitext(x)[1].lower() in [".mcz", ".zip"]:
            #zipfile does not care about the extension, so there is no need to rename the
            #user's .mcz back and forth - a crash in between used to leave it as a .zip.
            with zipfile.ZipFile(x) as mcz:
                mcz.extractall(os.path.splitext(x)[0])
            zipname.append(os.path.splitext(x)[0])
            ZIPDragged = True
        else:
            print(f"[!] FileWarning: The file type of {os.path.basename(x)} is not supported. Ignoring...")
    
    if MCDragged:
        mcname.append(mctmp)
    
    if not MCDragged and not ZIPDragged:
        #print("\n[X] FILEERROR: None of the files you've dragged in are supported. This program only accepts .mc, .mcz, .zip files, or folders with them.")
        print("\n[X] FILEERROR: None of the files you've dragged in are supported. This program only accepts .mc, .mcz, or .zip files.")
        print("(i) Press any key to exit.")
        getch()
        sys.exit()
    
    title = ""
    artist = ""
    mctitle = ""
    mcartist = ""
    bglist = []
    soundlist = []
    osulist = []

    #Rate difficulties. Asking once up front keeps the rest of the run unattended.
    rates = [1.0]
    print('\n(i) Rate difficulties: type the rates you want alongside the original,')
    print('(i) e.g. "1.1 1.2 1.3". Press Enter for the original speed only.')
    try:
        for token in input('  > ').replace(',', ' ').split():
            r = round(float(token.lower().rstrip('x')), 4)
            if not 0.1 <= r <= 5:
                print(f'[!] RateWarning: {r}x is out of the 0.1x~5x range. Skipping it.')
            elif r not in rates:
                rates.append(r)
    except (ValueError, EOFError, KeyboardInterrupt):
        print('[!] RateWarning: those rates could not be read. Using the original speed only.')
        rates = [1.0]
    rates.sort()
    if len(rates) > 1:
        print(f'(i) Rates: {", ".join(f"{ratetag(r)}x" for r in rates)}')
        if not FFMPEG:
            print('[!] RateWarning: ffmpeg was not found, so the audio cannot be sped up.')
            print('[!] Put ffmpeg.exe next to this program, or the rate maps will play against the original audio.')

    print("\n\n(i) Converting . . .\n")

    #Converting to .osu (dragged .mc files)
    if MCDragged:
        bgtmp = []
        soundtmp = []
        osutmp = []
        for i in mcname[0][:]: #https://stackoverflow.com/questions/7210578
            if not convert(i, bgtmp, soundtmp, osutmp):
                print(f'[O] Converted: {os.path.basename(i)}')
                MCValid = True
            else:
                mcname[0].remove(i)
        mctitle = title
        mcartist = artist
        bglist.append(bgtmp)
        soundlist.append(soundtmp)
        osulist.append(osutmp)


    #Converting to .osu (dragged .mcz/.zip files)
    if ZIPDragged:
        for folder in zipname:
            print(f'\n\n(i) Converting {os.path.basename(folder)} . . .\n')
            c=0
            bgtmp = []
            soundtmp = []
            osutmp = []
            mctmp = []
            filelist = list(recursive_file_gen(folder))
            for files in filelist:
                if os.path.splitext(files)[1].lower() == ".mc":
                    if not convert(files, bgtmp, soundtmp, osutmp):
                        print(f'[O] Converted: {os.path.basename(files)}')
                        c+=1
                        MCValid = True
                        mctmp.append(files)
            if c>0:
                foldername.append(folder)
                bglist.append(bgtmp)
                soundlist.append(soundtmp)
                osulist.append(osutmp)
                mcname.append(mctmp)

    if not MCValid:
        print("\n[X] FILEERROR: None of the files you've dragged are supported.")
        print("(i) Press any key to exit.")
        getch()
        sys.exit()
    
    print('\n\n(i) All the supported .mc files have been converted to .osu!\n(i) Either close the program now and move the files manually,\n(i) or press Enter to compress all into .osz.')
    getch()
    
    print('\n\n\n(i) Compressing  . . .\n')
    #Compress to .osz (dragged .mc files as single mapset)
    if MCDragged:
        compress(f'{mcartist} - {mctitle}', osulist[0], set(bglist[0]), set(soundlist[0]))

    if ZIPDragged:
        i = 1 if MCDragged else 0
        for folder in zipname:
            print(f'\n(i) Compressing {os.path.basename(folder)} . . .\n')
            compress(f'{os.path.basename(folder)}', osulist[i], set(bglist[i]), set(soundlist[i]))
            i+=1
            rmtree(folder)

    #The transcoded audio only existed to be packed, so do not leave it behind next to
    #the user's .mc files.
    for f in tempfiles:
        try:
            if os.path.isfile(f):
                os.remove(f)
        except OSError:
            pass

    print('\n(i) The following .osz files have been created! Run the files to add the maps to osu! automatically.\n')
    for i in oszname:
        print(f'* {i}')
    print('\n(i) Press any key to exit.')
    getch()
    
except Exception as e:
    print(f'\n\n\n[X] FATAL ERROR : {repr(e)}\n')
    traceback.print_exc()
    crashlog = f'CrashLog_{datetime.now().strftime("%Y%m%d%H%M%S")}.log'
    with open(crashlog,mode='w',encoding='utf-8') as crash:
        crash.write('lol rip xd\n\n')
        crash.write(f"Target File: {lastfile}\n")
        crash.write("If you would like to tell the dev about this issue, please attach the file above if available (and the whole folder too if possible) with this crash report.\n")
        crash.write('DO NOT EDIT ANYTHING WRITTEN HERE.\n\n')
        crash.write(traceback.format_exc())
    print(f'\n[X] The crash log has been saved as {crashlog}.')
    print('[X] Please tell the dev about this!')
    print('(i) Press any key to exit.')
    getch()
    exit()