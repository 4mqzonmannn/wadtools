import os
import json
import sys
import zipfile
import bisect
import re
from shutil import rmtree
from msvcrt import getch
import ctypes
import traceback
from datetime import datetime

lastfile = "N/A"
version = "Final-fork1"
date = "August 20th, 2026"

#Characters Windows refuses in a file name. Titles straight out of .mc files
#regularly contain ':' or '?', which used to crash the program while compressing.
def sanitize(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .') or 'Untitled'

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
    
    def convert(i, bgtmp, soundtmp):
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
        if not sound=="": soundtmp.append(f'{os.path.dirname(i)}\\{sound}')
        creator = meta["creator"]
        version = meta["version"]

        #Per-note hitsound samples sit next to the .mc and have to travel with the mapset,
        #otherwise the .osu points at files that never made it into the .osz.
        for n in note:
            hit = n.get('sound')
            if hit and not n.get('type',0):
                soundtmp.append(f'{os.path.dirname(i)}\\{hit.replace(chr(34),"")}')

        #osu! identifies a difficulty by its file name, so give it the name osu! expects
        #rather than "<mc file name>.mc.osu".
        osuname[i] = f'{sanitize(artist)} - {sanitize(title)} ({sanitize(creator)}) [{sanitize(version)}].osu'

        lastfile = f'{i} (Crashed while converting)'
    
        with open(f'{os.path.splitext(i)[0]}.osu',mode='w',encoding='utf-8') as osu:
            osuformat = ['osu file format v14',
                         '',
                         '[General]',
                         f'AudioFilename: {sound}',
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
    
            #osu! expects [TimingPoints] in chronological order. Writing every red line
            #first and every green line afterwards leaves multi-BPM charts out of order,
            #so collect both kinds and sort them (red before green on ties).
            points = []
            for x in range(len(bpm)):
                points.append((bpmoffset[x], 0, f'{bpmoffset[x]},{60000/bpm[x]},{int(line[x].get("sign",4))},1,0,0,1,0'))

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

                points.append((at(bt), 1, f'{at(bt)},{-100/value},{int(line[j].get("sign",4))},1,0,0,0,0'))

            points.sort(key=lambda p: (p[0], p[1]))
            for p in points:
                osu.write(f'{p[2]}\n')

            osu.write('\n\n[HitObjects]')

            seen = set()
            early = 0
            dupes = 0
            for n in note:
                if n.get('type',0):
                    continue

                #The old build tested the note against an absolute time computed with the
                #wrong BPM section, which dropped valid notes in multi-BPM charts.
                start = at(beat(n['beat']))
                if start < 0:
                    early += 1
                    continue

                start = int(start)
                column = n["column"]
                if (start, column) in seen:
                    dupes += 1
                    continue
                seen.add((start, column))

                osu.write(f'\n{col(column, keys)},192,{start}')

                end = int(at(beat(n['endbeat']))) if n.get('endbeat') is not None else None
                if end is None or end <= start:  #Regular Note (or a zero length hold)
                    osu.write(',1,0,0:0:0:')
                else:  #Long Note
                    osu.write(f',128,0,{end}:0:0:0:')

                if n.get('sound') == None:
                    osu.write('0:')
                else:  #Hitsound Note
                    osu.write('{0}:{1}'.format(n.get('vol',100),n['sound'].replace('"','')))

        if early:
            print(f'[!] TimeWarning: {early} note(s) in {os.path.basename(i)} start before the audio does and were dropped.')
        if dupes:
            print(f'[!] NoteWarning: {dupes} overlapping note(s) in {os.path.basename(i)} were merged.')
        return 0
    
    def compress(compressname, name, bglist, soundlist):
        global lastfile
        osz = zipfile.ZipFile(f'{sanitize(compressname)}.osz','w')

        taken = set()
        for i in name:
            lastfile = f'{i} (Crashed while compressing)'
            #Two difficulties can produce the same name, and a duplicate entry makes the
            #.osz unimportable, so disambiguate before writing.
            entry = osuname.get(i, f'{os.path.basename(i)}.osu')
            if entry in taken:
                stem, ext = os.path.splitext(entry)
                n = 2
                while f'{stem} ({n}){ext}' in taken:
                    n += 1
                entry = f'{stem} ({n}){ext}'
            taken.add(entry)

            osz.write(f'{os.path.splitext(i)[0]}.osu', entry)
            os.remove(f'{os.path.splitext(i)[0]}.osu')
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
    osuname = {}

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
    
    print("\n\n(i) Converting . . .\n")
    
    #Converting to .osu (dragged .mc files)
    if MCDragged:
        bgtmp = []
        soundtmp = []
        for i in mcname[0][:]: #https://stackoverflow.com/questions/7210578
            if not convert(i, bgtmp, soundtmp):
                print(f'[O] Converted: {os.path.basename(i)}')
                MCValid = True
            else:
                mcname[0].remove(i)
        mctitle = title
        mcartist = artist
        bglist.append(bgtmp)
        soundlist.append(soundtmp)
    
    
    #Converting to .osu (dragged .mcz/.zip files)
    if ZIPDragged:
        for folder in zipname:
            print(f'\n\n(i) Converting {os.path.basename(folder)} . . .\n')
            c=0
            bgtmp = []
            soundtmp = []
            mctmp = []
            filelist = list(recursive_file_gen(folder))
            for files in filelist:
                if os.path.splitext(files)[1].lower() == ".mc":
                    if not convert(files, bgtmp, soundtmp):
                        print(f'[O] Converted: {os.path.basename(files)}')
                        c+=1
                        MCValid = True
                        mctmp.append(files)
            if c>0:
                foldername.append(folder)
                bglist.append(bgtmp)
                soundlist.append(soundtmp)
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
        compress(f'{mcartist} - {mctitle}', mcname[0], set(bglist[0]), set(soundlist[0]))
    
    if ZIPDragged:
        i = 1 if MCDragged else 0
        for folder in zipname:
            print(f'\n(i) Compressing {os.path.basename(folder)} . . .\n')
            compress(f'{os.path.basename(folder)}', mcname[i], set(bglist[i]), set(soundlist[i]))
            i+=1
            rmtree(folder)
    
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