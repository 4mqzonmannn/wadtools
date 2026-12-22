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

## Changelog

### **vFinal-fork16**

* Dan estimates are no longer included, as they rest on code without a licence. They [can be added](#dan-estimates) on your own computer
* A new icon, without Malody's name
* Credits, and the licences of everything the program contains

### **vFinal-fork15**

* **Difficulty analysis for osu!mania**: the star rating of every speed and BPM before it is made, dan estimates, patterns and a density graph. See [Difficulty analysis](#difficulty-analysis)
* Speeds, stars, the density graph, backgrounds and the progress line move softly when they change. Nothing moves when Windows' animation effects are off
* Fixed the hint in a text box covering part of the text in it

### **vFinal-fork14**

* **A new window, after osu!lazer and osu-trainer**: song select style mapset list with backgrounds, the picked beatmap over its artwork, and rates coloured like the mods they amount to. Colours are taken from lazer's MIT licensed source; osu!'s logo and typeface are not used
* Difficulties show their key count and BPM, and ones made by this program are marked
* Tags, output folder, Songs folder and ffmpeg moved into Settings, and the log into a panel of its own
* New difficulties show up in the list as soon as they are made
* *Follow osu!* and the cleanup scan no longer make the window stutter
* Choices are also remembered when the window is closed, not only when converting
* Running from source now needs `pillow`

### **vFinal-fork13**

* **Rate difficulties by BPM.** Pick target BPMs (a range, single values, or both) and each difficulty is sped up or slowed down to land on them, measured from its own main BPM. Works for Malody charts, .osz files and the Songs folder alike, and the cleanup tab finds them like any other rate difficulty

### **vFinal-fork12**

* **Fixed *Reload* dropping the selection.** The mapset and difficulties stay selected, and with *Follow osu!* on, osu!'s current difficulty is picked again

### **vFinal-fork11**

* **Fixed mapsets with `[` or `]` in their folder name showing no difficulties**, so they could not be rated, and cleanup did not see them
* **Fixed rating long-named maps failing.** When the new file's path would pass Windows' 260 character limit, the file name is cut short (the rate is kept, and the difficulty name inside the map is unchanged)
* **Fixed *Follow osu!* reading nothing when an old osu! process that never finished closing was still around.** Every osu! process is now tried

### **vFinal-fork10**

* **.osz files can be opened.** Drop one in (or use *Add files…*) and every difficulty in it gets the rates you picked, written as a new `<name> (rates).osz` beside it. Previously only .mc, .mcz and .zip were accepted, and an .osz was ignored
* A difficulty inside an .osz that is already a rate difficulty from this program is skipped, so rates do not stack (`Normal 1.2x 1.2x`)

### **vFinal-fork8**

* **A tab for cleaning up rate difficulties.** Scan the Songs folder, see what they and their audio cost, and delete the ones you no longer want. Originals are never listed, and audio is only removed when nothing left plays it
* Rate difficulties are stamped with a marker line, so they can be recognised later rather than guessed at from their names. Older ones are still found by name and flagged as such
* **A test suite** covering the format edge cases that have caused every bug so far: `python -m unittest discover -s tests`

### **vFinal-fork7**

* **Fixed dropping files onto the window doing nothing.** tkdnd registers a drop target per widget and a drop does not fall through to the parent, so only the file list and the bare tab background had ever accepted one. Every widget in the window is registered now
* **A Tags box**, written into the converted beatmap's `Tags` field. It also overwrites the tags of a rate difficulty when something is typed in it
* `Source` is no longer set to `Malody`

### **vFinal-fork6**

* **The difficulty osu! has selected can be picked up directly**, the way osu-trainer does it. One button grabs it, or leave *Follow osu!* on and the list keeps up as you move through song select. It reads osu!'s memory - read only, nothing is written and nothing about gameplay is touched

### **vFinal-fork5**

* Saved options moved to `%LOCALAPPDATA%\malody2osu\settings.json`. They used to be written next to the program, which meant a `settings.json` appearing on the Desktop after every run. An existing file is moved over the first time the program starts, so nothing is lost

### **vFinal-fork4**

* **Fixed rate difficulties of long maps being unreadable.** Timestamps past 999999 came out as `1.2e+06`, which osu! cannot parse - a ten minute map at 0.5x was enough to reach it
* **Fixed rate audio silently staying at the original speed** when *Convert audio to mp3* was off and the song was not already an mp3. The encoder was hardcoded to mp3 whatever the container was, so ffmpeg failed and the original file was used instead. Each container now gets an encoder that fits it, and a failed encode no longer leaves an empty file behind
* **Storyboards follow the rate now** - sprite commands, loops, triggers, animation frame delays, samples, breaks and video offsets. A shared `.osb` still cannot be rescaled, and says so
* **Files can be dropped straight onto the window**, not just onto the program icon
* **Audio is encoded several files at a time** instead of one after another
* Loose .mc files from different songs are named after the folder they came from, rather than after whichever chart happened to convert last
* The rate list no longer counts 1x on the tab that cannot create it
* Timing values keep more precision (`545.454545` rather than `545.455`)

### **vFinal-fork3**

* **Rate difficulties for beatmaps that are already in osu!**, chosen from your Songs folder, with no Malody chart involved. Only time is rescaled: hit objects keep their positions, sliders keep their lengths, and green lines keep their SV
  * A storyboard is left at its original timing and is reported when one is found
* **The rate picker is a strip covering 0.5x to 2.0x in 0.05 steps** that you drag across to take a whole range at once, instead of a handful of checkboxes

### **vFinal-fork2**

* **The program is now a window.** Files can still be dropped onto its icon, but the rates are one click each instead of something to type, and every setting is remembered between runs
* Pick where the .osz files go, keep the loose .osu files instead of packing them, and turn the mp3 conversion off, all from the window
* Conversion runs in the background with a progress bar and can be stopped
* The conversion itself moved into `core.py`, which both the window and the console program drive, so the two cannot drift apart
* The `Tags` field is now left completely empty

### **vFinal-fork1**

* **Fixed conversion of charts exported by current Malody builds**, which used to crash before writing a single hit object
  * `beat()` divided by a divisor that Malody writes as `0` whenever the numerator is `0`
  * The scroll velocity key was renamed `scroll` -> `scale`, so every SV chart raised a `KeyError`
* **Fixed SV timing.** The `effect` array uses a `[bar, beat, 1/48th]` grid rather than the `[beat, numerator, denominator]` fraction the `note` array uses, so reading it as a fraction collapsed whole SV ramps onto a single timestamp
* **Rate difficulties.** Type the rates you want and each one is added to the mapset as its own difficulty, with its own sped-up audio
* **Audio is always converted to mp3**
* Notes were tested against an absolute time computed from the wrong BPM section, which dropped valid notes in multi-BPM charts
* Custom hitsound samples were referenced by the .osu but never packed into the .osz
* Timing points are emitted in chronological order, and redundant green lines are collapsed
* Difficulties are named `Artist - Title (Creator) [Version].osu` instead of `<file>.mc.osu`
* File names are sanitized, so a title containing `:` or `?` no longer crashes the program while compressing
* Crash logs name the file that actually failed
* .mcz files are no longer renamed to .zip and back, which used to leave them as .zip after a crash
* The `Tags` field is left empty instead of being filled with `Malody Convert by Jakads`

### **vFinal** (v1.4)

* **Final Version, discontinued**
* Support custom hitsounds
* Support SVs
  * In case of negative SVs, absolute value of the SV value is converted.
* Source code improvements
* Removed auto-update feature, faster loading
* Miscellaneous visual fixes
* Bug fixes
  * [#10](https://github.com/jakads/Malody-to-Osumania/issues/10) - The whole tree of converted files are compressed in .osz
  * [#11](https://github.com/jakads/Malody-to-Osumania/issues/11) - Doesn't accept .zip files
  * [#12](https://github.com/jakads/Malody-to-Osumania/issues/12) - "Target File" is not specified in the crash reports

### v1.3.2

* Exports a crash traceback log file upon crash
* Faster download speed by using 8KB chunks instead of 4KB
* Bug fixes
  * [#8](https://github.com/jakads/Malody-to-Osumania/issues/8) - sys.argv Not Delivered Properly Midst of an Update
  * Temporary batch file fails to pass arguments to the updated .exe file
  * v1.3.2.1 : Fails to create a new batch file if the arguments contain UTF-8 characters

### v1.3.1

* Added window title
* Typo, whoops
* Bug fixes
  * Updating fails if the original .exe has a whitespace in its name

### v1.3

* [#4](https://github.com/jakads/Malody-to-Osumania/issues/4) - __**Supports multiple BPMs**__
* Supports time signature changes
* Exports offsets of timing points as floats instead of integers for better accuracy
  * Offset of notes are still exported as integers since osu cannot read it properly
* **Displays error message instead of just crashing**
  * Please report if this ever happens!
* Added .exe details
* New program icon by [@Nakaisu1](https://twitter.com/Nakaisu1)
* Bug fixes
  * [#6](https://github.com/jakads/Malody-to-Osumania/issues/6) - If the target .osu already exists, it adds to it instead of overwriting it
  * [#5](https://github.com/jakads/Malody-to-Osumania/issues/5) - Crashes when the BG and Audio file specified in .mc file is not found
  * Randomly crashes while compressing

### v1.2.1

* This update partially is to check if the auto-download feature implemented in v1.2 works as intended.
* Better wording (Press any key to turn off the program. → Press any key to exit.)
* Opens this page(changelog) after finishing update
* Bug fixes
  * [#3](https://github.com/jakads/Malody-to-Osumania/issues/3) - Unable to deny the update

### v1.2

* **Downloads new .exe automatically and then replaces the current one after detecting available update**
* Bug fixes
  * Can't detect files with uppercase extensions (e.g. '.MC', '.MCZ', '.ZIP')

### v1.1

* **Automatically ignores unsupported files**
* **Supports .mcz/.zip files**
* Waits until user's keyboard input using msvcrt.getch() instead of waiting 7 seconds using time.sleep(7)
* Auto-Update feature ~~(temporary, might make it optional or create a seperate Update.exe program)~~\
Made it optional
* Supports multiple BG/Audio files

### v1.0

* **Initial Release**
