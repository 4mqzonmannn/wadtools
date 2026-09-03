"""Build convert.exe and wrap it into a zip to hand to someone.

    python release.py                 build and zip
    python release.py --with-ffmpeg   also put an ffmpeg.exe in the zip

ffmpeg is not included by default: the usual Windows builds are around 200 MB each,
which dwarfs the program. Pass --with-ffmpeg to bundle whichever one is on this machine
so the person receiving it does not have to fetch anything.
"""

import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core  # noqa: E402  (needs HERE on the path first)

NAME = 'convert'
ENTRY = 'gui.py'
ICON = os.path.join(HERE, 'favicon.ico')
OUT = os.path.join(HERE, 'release')


def run(*args):
    print('  $', ' '.join(os.path.basename(a) if os.path.sep in a else a for a in args))
    subprocess.run(args, check=True, cwd=HERE)


def build():
    for junk in ('build', 'dist'):
        shutil.rmtree(os.path.join(HERE, junk), ignore_errors=True)
    run(sys.executable, '-m', 'PyInstaller',
        '--onefile', '--windowed', '--clean', '--noconfirm',
        '--icon', ICON,
        '--add-data', f'{ICON};.',
        '--collect-all', 'tkinterdnd2',
        '--name', NAME,
        '--distpath', os.path.join(HERE, 'dist'),
        '--workpath', os.path.join(HERE, 'build'),
        '--specpath', os.path.join(HERE, 'build'),
        os.path.join(HERE, ENTRY))
    return os.path.join(HERE, 'dist', f'{NAME}.exe')


def test():
    print('running the tests')
    result = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'],
                            cwd=HERE, capture_output=True, text=True)
    print('  ' + result.stderr.strip().splitlines()[-1])
    if result.returncode:
        sys.exit('tests failed, not building a release')


def package(exe, ffmpeg=None):
    os.makedirs(OUT, exist_ok=True)
    suffix = '-with-ffmpeg' if ffmpeg else ''
    target = os.path.join(OUT, f'malody2osu-{core.VERSION}{suffix}.zip')

    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.write(exe, 'convert.exe')
        #The upstream project is MIT, so its notice travels with anything built from it.
        zf.write(os.path.join(HERE, 'LICENSE'), 'LICENSE')
        if ffmpeg:
            #ffprobe is deliberately left out. It is another 200 MB and is only consulted
            #for the nightcore pitch shift, which falls back to 44100 Hz without it.
            zf.write(ffmpeg, 'ffmpeg.exe')

    return target


def main():
    test()
    print('building')
    exe = build()

    ffmpeg = None
    if '--with-ffmpeg' in sys.argv:
        ffmpeg = core.findffmpeg()
        if not ffmpeg:
            sys.exit('--with-ffmpeg was asked for, but no ffmpeg could be found')
        print(f'bundling {ffmpeg}')

    zipped = package(exe, ffmpeg)
    shutil.copy(exe, os.path.join(HERE, 'convert.exe'))
    for junk in ('build', 'dist'):
        shutil.rmtree(os.path.join(HERE, junk), ignore_errors=True)

    print(f'\n{zipped}')
    with zipfile.ZipFile(zipped) as zf:
        for item in zf.infolist():
            print(f'  {item.file_size / 1048576:8.1f} MB  {item.filename}')
    print(f'  {os.path.getsize(zipped) / 1048576:8.1f} MB  (zipped)')


if __name__ == '__main__':
    main()
