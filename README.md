# Malody to osu!mania Converter

Converts Malody Key mode charts to osu!mania\
Roughly coded in python by request\
Supports all keys (4K~9K)

This is a fork of [jakads/malody2osu](https://github.com/jakads/malody2osu), which was
discontinued in 2019. Charts exported by current Malody builds crash the original
program, so this fork keeps it working and adds rate difficulties.

## How to Use

1. **Drag Key Mode .mc files or .mcz/.zip package files into the program.** This will convert all the files you dragged into .osu files in an instant. .osu files will be created right next to .mc files.
2. **Type the rates you want** (e.g. `1.1 1.2 1.3`) to get a rate difficulty per rate alongside the original, or just press Enter for the original speed only.
3. You can move the files manually if wanted, but **to compress all .osu files into a mapset(.osz), hit any key.**
4. .osz files will be created right next to the .exe. **Run the files** to add the charts to osu!.

## ffmpeg

The audio of every mapset is converted to **mp3**, and rate difficulties need their own
sped-up copy of the song, so **ffmpeg** has to be reachable. Either install it and leave
it on your `PATH`, or drop `ffmpeg.exe` next to this program.

Without ffmpeg the charts still convert, but the audio is packed in whatever format the
.mc file used and rate difficulties will run against the original, unsped audio.

Rate difficulties keep the original pitch. For a nightcore style pitch shift, set
`KEEPPITCH = False` at the top of `convert.py`.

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
* Dropped the `Convert by Jakads` tag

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
