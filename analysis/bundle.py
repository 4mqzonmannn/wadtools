"""Joins the .js files here with the parts of ManiaMapAnalyser they reach.

    python analysis/bundle.py <folder of ManiaMapAnalyser, the one holding config.js>

makes bundle.js. Only needed after changing the .js files or to move to a newer ManiaMapAnalyser.

    python analysis/bundle.py <the same folder> --dan

adds dan estimates to the program on this computer, by making dan.js beside its settings.
That file must not be passed on: part of what goes into it has no licence."""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DAN = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'malody2osu', 'dan.js')
#Star-Rating-Rebirth, which has no licence, and what rests on it.
UNLICENSED = re.compile(r'[\\/]js[\\/](rework[\\/]|estimator[\\/]|parser[\\/]osuFileParser)')
IMPORT = re.compile(r'^import\s*\{([^}]*)\}\s*from\s*["\']([^"\']+)["\'];?', re.M)
EXPORT = re.compile(r'^export\s+(async\s+function|function|const|let|class)\s+(\w+)', re.M)
EXPORT_LIST = re.compile(r'^export\s*\{([^}]*)\}\s*;?', re.M)


def names(text):
    text = re.sub(r'//.*', '', text)
    return [n.split(' as ') for n in (p.strip() for p in text.split(',')) if n]


def main(upstream, dan=False):
    done = []

    def add(path):
        path = os.path.normpath(path)
        if path in done:
            return done.index(path)
        if not dan and UNLICENSED.search(path):
            sys.exit(f'{path} may not go into bundle.js')
        with open(path, encoding='utf-8-sig') as fp:
            text = fp.read()
        exported = []

        def bring(match):
            source = match[2]
            target = (os.path.join(upstream, source[4:]) if source.startswith('mma/')
                      else os.path.join(os.path.dirname(path), source))
            fields = ', '.join(': '.join(n.strip() for n in pair) for pair in names(match[1]))
            return f'const {{ {fields} }} = module_{add(target)};'

        def listed(match):
            exported.extend((p[-1].strip(), p[0].strip()) for p in names(match[1]))
            return ''

        text = IMPORT.sub(bring, text)
        text = EXPORT_LIST.sub(listed, text)
        exported.extend((m[2], m[2]) for m in EXPORT.finditer(text))
        text = EXPORT.sub(r'\1 \2', text)
        left = re.search(r'^(import|export)\b.*', text, re.M)
        if left:
            sys.exit(f'{path}: cannot join "{left[0]}"')
        done.append(path)
        number = len(done) - 1
        gives = ', '.join(f'{a}: {b}' if a != b else a for a, b in exported)
        parts.append(f'const module_{number} = (() => {{ // {os.path.basename(path)}\n'
                     f'{text.strip()}\nreturn {{ {gives} }};\n}})();\n')
        return number

    parts = []
    add(os.path.join(HERE, 'dan_entry.js' if dan else 'entry.js'))
    try:
        commit = subprocess.run(['git', '-C', upstream, 'rev-parse', 'HEAD'],
                                capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ''
    target = DAN if dan else os.path.join(HERE, 'bundle.js')
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'w', encoding='utf-8', newline='\n') as fp:
        if dan:
            fp.write('// For this computer only: contains Star-Rating-Rebirth, which has no licence.\n')
        fp.write(f'''// Made by bundle.py; do not edit. Contains:
// ManiaMapAnalyser {commit}
//   https://github.com/LeoBlackMT/osumania_map_analyser
//   Copyright (c) 2026 Leo_Black. MIT licence: see LICENSE-ManiaMapAnalyser.txt
// whose pattern analysis comes from https://github.com/YAVSRG/YAVSRG (prelude)
//   Copyright (c) 2024 percyqaz. MIT licence: see LICENSE-YAVSRG-prelude.txt
// osu!'s star rating, ported from https://github.com/ppy/osu
//   Copyright (c) 2025 ppy Pty Ltd. MIT licence: see LICENSE-osu.txt
''')
        fp.write('(() => {\n"use strict";\n')
        fp.write('\n'.join(parts))
        fp.write('})();\n')
    print(f'{len(done)} files, {os.path.getsize(target)} bytes in {target}')


if __name__ == '__main__':
    main(os.path.abspath(sys.argv[1]), '--dan' in sys.argv)
