"""Build convert.exe and wrap it into a zip to hand to someone.

    python release.py             build and zip
    python release.py --notices   only bring THIRD-PARTY-NOTICES.txt up to date

ffmpeg is not included: the usual Windows builds are GPL, which asks more of whoever passes
them on than a link does. The README says where to get it."""

import importlib.metadata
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
NOTICES = os.path.join(HERE, 'THIRD-PARTY-NOTICES.txt')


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
        '--add-data', f'{os.path.join(HERE, "analysis", "bundle.js")};analysis',
        '--add-binary', f'{os.path.join(HERE, "analysis", "quickjs.dll")};analysis',
        '--collect-all', 'tkinterdnd2',
        #Pillow drags these in when they are installed; nothing here uses them, and they
        #more than double the size of the program.
        '--exclude-module', 'numpy',
        '--exclude-module', 'PIL._avif',
        '--exclude-module', 'PIL._imagingft',
        #Nothing here goes online, so OpenSSL would only be 2 MB and a licence to carry.
        '--exclude-module', 'ssl',
        '--exclude-module', '_ssl',
        '--exclude-module', '_hashlib',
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


def notices():
    """Everything the exe holds that is not ours, with the terms it comes under."""
    site = lambda name: str(next(f.locate() for f in importlib.metadata.files(name)
                                 if os.path.basename(str(f)) == 'LICENSE'))
    ours = lambda name: os.path.join(HERE, 'analysis', f'LICENSE-{name}.txt')
    parts = (
        ('malody2osu, the original program', 'https://github.com/Jakads/malody2osu', os.path.join(HERE, 'LICENSE')),
        ("osu! (star rating calculation, colours)", 'https://github.com/ppy/osu', ours('osu')),
        ('ManiaMapAnalyser (pattern analysis)', 'https://github.com/LeoBlackMT/osumania_map_analyser', ours('ManiaMapAnalyser')),
        ('YAVSRG prelude (what that pattern analysis comes from)', 'https://github.com/YAVSRG/YAVSRG', ours('YAVSRG-prelude')),
        ('QuickJS', 'https://bellard.org/quickjs/', ours('QuickJS')),
        ('tkinterdnd2', 'https://github.com/Eliav2/tkinterdnd2', site('tkinterdnd2')),
        ('tkdnd', 'https://github.com/petasis/tkdnd', os.path.join(HERE, 'licenses', 'tkdnd.txt')),
        ('Pillow, and the libraries inside it', 'https://python-pillow.github.io', site('pillow')),
        ('Python, with libffi, bzip2 and the Microsoft runtime', 'https://www.python.org',
         os.path.join(sys.base_prefix, 'LICENSE.txt')),
        ('Tcl/Tk', 'https://www.tcl-lang.org', os.path.join(sys.base_prefix, 'tcl', 'tk8.6', 'license.terms')),
        ("PyInstaller's starter, which its exception lets any program carry", 'https://pyinstaller.org',
         str(next(f.locate() for f in importlib.metadata.files('pyinstaller') if str(f).endswith('COPYING.txt')))),
    )
    out = ['This program contains the following. Each comes under its own terms, given below.', '']
    out += [f'  * {name}\n    {link}' for name, link, _ in parts]
    for name, link, path in parts:
        with open(path, encoding='utf-8-sig', errors='replace') as fp:
            text = fp.read().strip()
        if name.startswith('PyInstaller'):
            #The whole GPL is for PyInstaller itself; what matters here is the exception.
            text = text[:text.index('About the PyInstaller Development Team')].strip()
        out += ['', '=' * 78, name, link, '=' * 78, '', text]
    with open(NOTICES, 'w', encoding='utf-8', newline='\n') as fp:
        fp.write('\n'.join(out) + '\n')


def package(exe):
    os.makedirs(OUT, exist_ok=True)
    target = os.path.join(OUT, f'malody2osu-{core.VERSION}.zip')
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.write(exe, 'convert.exe')
        zf.write(os.path.join(HERE, 'LICENSE'), 'LICENSE')
        zf.write(NOTICES, os.path.basename(NOTICES))
    return target


def main():
    notices()
    if '--notices' in sys.argv:
        return
    test()
    print('building')
    exe = build()

    zipped = package(exe)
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
