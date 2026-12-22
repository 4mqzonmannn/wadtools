# Malody to osu!mania Converter

Converts Malody Key mode charts to osu!mania\
Roughly coded in python by request\
Supports all keys (4K~9K)

This is based on [malody2osu](https://github.com/jakads/malody2osu) by Jakads, which was
discontinued in 2019. Its author is not involved in this version. Charts exported by current
Malody builds crash the original program, so this one keeps it working and adds rate
difficulties.

## How to Use

`convert.exe` opens a window with three tabs.

### Convert files

**Drop .mc / .mcz / .zip / .osz files anywhere on the window** (or onto the program icon),
or use **Add files**. Pick your rates, press **Convert**, and run the .osz files that come
out. Dropping a folder adds every chart inside it.

An **.osz** is an osu! mapset that already exists, so it is not converted from Malody:
every difficulty in it gets the rates you picked, and the result is written as a new
`<name> (rates).osz` holding the original difficulties, the new ones and their sped-up
audio. The .osz you dropped is never overwritten, and picking no rate does nothing for it.

The **Tags** box in Settings (the gear) fills in the beatmap's `Tags` field. Left empty, converted
charts get no tags, and rate difficulties of existing maps keep the tags they already had.

### Rate a beatmap

Point it at your **osu! Songs folder** in Settings (it finds it by itself), pick a mapset on
the right and the difficulties you want on the left, then press **Convert**. The rate difficulties are written
straight into the Songs folder next to the original, each with its own sped-up audio.
Press F5 in song select to see them.

**Get osu!'s selection** picks whatever difficulty osu! is sitting on right now, and
**Follow osu!** keeps the list in step as you move around song select. This reads the
running osu! process, so osu! has to be open; nothing is written to it.

Nothing already in the folder is touched or replaced, and the original difficulty stays
exactly as it was.

### Clean up

Rate difficulties are written into the Songs folder and stay there, one extra audio file
each, so they add up. This tab scans for the ones this program made, shows what they cost
in disk space, and removes the ones you pick.

Original difficulties are never listed and never touched, and a rate's audio is only
removed once nothing left in that folder still plays it. Difficulties made before this
program started stamping its output — or by another rate changer — are found by their
name instead and flagged as guesses, so check those before deleting.

### Difficulty analysis

For osu!mania maps, every speed and BPM shows the **star rating the new difficulty will have**, before
anything is made. The picked difficulty shows its stars,
main patterns, notes per second, long note share and a density graph.

* The stars are osu!'s own calculation (version 20241007), so they match what osu! shows. When osu!
  changes its formula, this has to be updated along with it
* The patterns are found by [ManiaMapAnalyser](https://github.com/LeoBlackMT/osumania_map_analyser)'s analysis
* osu!, taiko and catch maps can still be rated, but are not analysed

#### Dan estimates

Not included, because the calculation behind them,
[Star-Rating-Rebirth](https://github.com/sunnyxxy/Star-Rating-Rebirth), has no licence that would allow passing it on.
If you have ManiaMapAnalyser yourself, this adds them to the program on your own computer:

    python analysis/bundle.py "<the ManiaMapAnalyser folder that holds config.js>" --dan

It writes `%LOCALAPPDATA%\malody2osu\dan.js`; delete that file to be rid of them. Please do not share it.

### Rates

Rates run from **0.5x to 2.0x in 0.05 steps**. **Drag across them** to take a whole
range at once; press a selected cell and drag to clear a range. Slower is
green and faster is red, as with osu!'s own mods, and 1.00x is not there at all because the
original speed is always there already.

### BPMs

Switch **Speed** to **BPM** to aim each difficulty at a BPM instead of a speed:
pick a range (**From 160 to 240 every 10**) and/or type single BPMs into **Other BPMs**.
Every difficulty gets its own rate, worked out from the BPM it spends the longest at,
the same one osu! shows — so a 180bpm map and a 220bpm map dropped in together both
come out at exactly 200bpm. On the *rate a beatmap* tab the rates each
picked difficulty will get are shown before you press Convert.

BPM difficulties are named `Normal 200bpm`. A BPM the chart is already at is skipped,
and so is one that would need a rate outside 0.1x~5x. In the console version, type
`200bpm` next to (or instead of) the rates.

Your rates and options are saved to `%LOCALAPPDATA%\malody2osu\settings.json`, so the
next conversion at the same rates is just "add files, press Convert".

### Console version

`convert.py` is the original drag-and-drop console program and still works the same way:
drag files onto it, type the rates when asked, press a key to pack the mapsets. Both
front-ends share `core.py`, so they convert identically.

## ffmpeg

The audio of every mapset is converted to **mp3**, and rate difficulties need their own
sped-up copy of the song, so **ffmpeg** has to be reachable. Either install it and leave
it on your `PATH`, or drop `ffmpeg.exe` next to this program.

Without ffmpeg the charts still convert, but the audio is packed in whatever format the
.mc file used and rate difficulties will run against the original, unsped audio.

Rate difficulties keep the original pitch. Untick **Keep pitch** for a nightcore style
pitch shift instead.

With **Convert audio to mp3** turned off, the sped-up audio stays in the container the
song already used (ogg, opus, flac, wav, m4a). Anything else becomes an mp3.

## Running the tests

    python -m unittest discover -s tests

The window's own tests need `pillow`; the rest is only the standard library. The suite covers the things that have
actually broken here: Malody's zero denominators, the `scroll` -> `scale` rename, the
bar/beat/48th grid the effect array uses, timestamps large enough to reach scientific
notation, storyboard rescaling, and the rules the cleanup tab deletes by.

## Rebuilding the analysis

Not needed to run or change the rest of the program. `analysis/bundle.js` is joined from the `.js` files
beside it and a checkout of ManiaMapAnalyser by `analysis/bundle.py`, and `analysis/quickjs.dll` is built from
QuickJS by `analysis/engine/build.py`. Each script says how at its top.

## Credits

Code this program contains:

| Project | Used for | Licence |
|---|---|---|
| [malody2osu](https://github.com/Jakads/malody2osu) by Jakads | The original converter this is based on | MIT |
| [osu!](https://github.com/ppy/osu) by ppy | The star rating calculation, and the colours of the window | MIT |
| [ManiaMapAnalyser](https://github.com/LeoBlackMT/osumania_map_analyser) by Leo_Black | Pattern analysis | MIT |
| [YAVSRG prelude](https://github.com/YAVSRG/YAVSRG) by percyqaz | What that pattern analysis comes from | MIT |
| [QuickJS](https://bellard.org/quickjs/) by Fabrice Bellard and Charlie Gordon | Running the analysis | MIT |
| [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2) and [tkdnd](https://github.com/petasis/tkdnd) | Dropping files onto the window | MIT, BSD style |
| [Pillow](https://python-pillow.github.io) | Pictures | MIT-CMU |
| [Python](https://www.python.org), Tcl/Tk and [PyInstaller](https://pyinstaller.org)'s starter | Running as one .exe | PSF, BSD style, GPL with an exception for this use |

Looked at, with no code or artwork taken:

* [osu-trainer](https://github.com/FunOrange/osu-trainer) by FunOrange, for the layout of the window
* [tosu](https://github.com/tosuapp/tosu) and [gosumemory](https://github.com/l3lackShark/gosumemory), for where osu! keeps the selected beatmap

[ffmpeg](https://ffmpeg.org) does the audio. It is a separate program that you install yourself.

The full licence texts are in [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt). The changes and additions made here
are under the MIT licence too, see [LICENSE](LICENSE).

This is an unofficial tool. It is not affiliated with or endorsed by osu!, ppy Pty Ltd, Malody or any project above,
and those names belong to their owners.

## Disclaimer

* This program is tested in **Windows** only. Execution in the other OS's not guaranteed.
* **Expect bugs.** Please report if you ever experience one!
* All the **.mc files** you have dragged in will be compressed into a **single mapset.**
* All the **.mcz/.zip files** you have dragged in will be compressed into **seperate mapsets.** A mapset per file.
* In case of negative SVs, absolute value of the SV value is used for conversion.
* Bare in mind that osu!mania can only interpret SV values between 0.01x and 10x. Values outside that range are clamped during conversion.\
This might cause some unexpected and possibly disappointing consequences, such as some SV gimmicks in Malody not being converted properly to osu!mania.
* Rate difficulties only rescale time. HP and OD are left at the values the original chart converted to.
