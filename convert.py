"""Console front-end. Drag .mc / .mcz / .zip files onto the program.

The conversion itself lives in core.py, which the GUI drives as well."""

import os
import sys
import ctypes
import traceback
from datetime import datetime
from msvcrt import getch

import core

lastfile = "N/A"

try:
    ctypes.windll.kernel32.SetConsoleTitleW(f"Malody to osu!mania Converter v{core.VERSION}") #https://stackoverflow.com/questions/7387276

    if getattr(sys, 'frozen', False):
        os.chdir(os.path.dirname(sys.executable))
        #https://codeday.me/ko/qa/20190316/78831.html

    print(f"Malody to osu!mania Converter v{core.VERSION}")
    print(core.DATE)
    print("by Jakads\n\n")

    if len(sys.argv) <= 1:
        print("(i) Drag .mc or .mcz/.zip files into this program to convert them to .osz!")
        print("(i) Drag .osz files into it to make rate difficulties of them.")
        print("(i) Press any key to exit.")
        getch()
        sys.exit()

    #Rate difficulties. Asking once up front keeps the rest of the run unattended.
    rates, bpms = [], []
    print('(i) Rate difficulties: type the rates you want alongside the original,')
    print('(i) e.g. "1.1 1.2 1.3", or target BPMs, e.g. "180bpm 200bpm".')
    print('(i) Press Enter for the original speed only.')
    try:
        for token in input('  > ').replace(',', ' ').split():
            if token.lower().endswith('bpm'):
                b = round(float(token[:-3]), 3)
                if not 1 <= b <= 999:
                    print(f'[!] {b}bpm is out of the 1~999 range. Skipping it.')
                else:
                    bpms.append(b)
                continue
            r = round(float(token.lower().rstrip('x')), 4)
            if not 0.1 <= r <= 5:
                print(f'[!] {r}x is out of the 0.1x~5x range. Skipping it.')
            else:
                rates.append(r)
    except (ValueError, EOFError, KeyboardInterrupt):
        print('[!] Those rates could not be read. Using the original speed only.')
        rates, bpms = [], []

    opts = core.Options(rates=rates, bpms=bpms)
    if opts.wants_more():
        if len(opts.rates) > 1:
            print(f'(i) Rates: {", ".join(f"{core.ratetag(r)}x" for r in opts.rates)}')
        if opts.bpms:
            print(f'(i) BPMs: {", ".join(f"{core.ratetag(b)}bpm" for b in opts.bpms)}')
        if not core.FFMPEG:
            print('[!] ffmpeg was not found, so the audio cannot be sped up.')
            print('[!] Put ffmpeg.exe next to this program, or the rate maps will run')
            print('[!] against the original, unsped audio.')

    print("\n\n(i) Converting . . .\n")
    lastfile = ' | '.join(sys.argv[1:])
    created = core.run(sys.argv[1:], opts, outdir=os.getcwd())

    if not created:
        print("\n[X] Nothing was converted.")
        print("(i) Press any key to exit.")
        getch()
        sys.exit()

    print('\n(i) The following files have been created! Run the .osz files to add the maps to osu!.\n')
    for f in created:
        print(f'* {f}')
    print('\n(i) Press any key to exit.')
    getch()

except SystemExit:
    raise
except Exception as e:
    print(f'\n\n\n[X] FATAL ERROR : {repr(e)}\n')
    traceback.print_exc()
    crashlog = f'CrashLog_{datetime.now().strftime("%Y%m%d%H%M%S")}.log'
    with open(crashlog, mode='w', encoding='utf-8') as crash:
        crash.write('lol rip xd\n\n')
        crash.write(f"Target File: {lastfile}\n")
        crash.write("If you would like to tell the dev about this issue, please attach the file above if available (and the whole folder too if possible) with this crash report.\n")
        crash.write('DO NOT EDIT ANYTHING WRITTEN HERE.\n\n')
        crash.write(traceback.format_exc())
    print(f'\n[X] The crash log has been saved as {crashlog}.')
    print('(i) Press any key to exit.')
    getch()
    sys.exit(1)
