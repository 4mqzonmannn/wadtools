"""Builds ../quickjs.dll with Microsoft's C compiler. Only needed after changing engine.c.

    python analysis/engine/build.py <folder of the unpacked quickjs-1.19.4.tar.gz from PyPI>

QuickJS is written for GCC, so a copy of it is adjusted first; the folder given is left alone."""

import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WHERE = os.path.join(os.environ['ProgramFiles(x86)'], 'Microsoft Visual Studio', 'Installer', 'vswhere.exe')


def adjust(path):
    with open(path, encoding='utf-8') as fp:
        s = fp.read()
    #Neither labels as values nor pthreads exist here.
    s = s.replace('#if defined(EMSCRIPTEN)\n#define DIRECT_DISPATCH  0',
                  '#if 1\n#define DIRECT_DISPATCH  0')
    s = s.replace('#if !defined(EMSCRIPTEN)\n#define CONFIG_ATOMICS', '#if 0\n#define CONFIG_ATOMICS')
    #A struct cannot be cast, not even to its own type.
    s = re.sub(r'(?<!sizeof)(?<!sizeof )\(JSValue\)(?=\s*[A-Za-z_(*])', '', s)
    s = re.sub(r'\(JSValueConst\)(JS_New|str;)', r'\1', s)
    s = re.sub(r'1\.0 */ *0\.0', 'INFINITY', s)
    s = re.sub(r'0\.0 */ *0\.0', 'NAN', s)
    with open(path, 'w', encoding='utf-8', newline='\n') as fp:
        fp.write(s)


def main(source):
    studio = subprocess.run([WHERE, '-products', '*', '-latest', '-property', 'installationPath'],
                            capture_output=True, text=True, check=True).stdout.strip()
    with tempfile.TemporaryDirectory() as work:
        shutil.copytree(os.path.join(source, 'upstream-quickjs'), os.path.join(work, 'quickjs'))
        shutil.copytree(HERE, os.path.join(work, 'engine'))
        for name in ('quickjs.c', 'quickjs.h'):
            adjust(os.path.join(work, 'quickjs', name))
        files = ' '.join(['engine\\engine.c'] + [f'quickjs\\{n}.c' for n in ('quickjs', 'cutils', 'libregexp', 'libunicode')])
        with open(os.path.join(work, 'build.bat'), 'w') as fp:
            fp.write(f'@call "{studio}\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n'
                     f'@cl /nologo /O2 /std:c11 /MT /LD /Iengine /Iquickjs /FImsvc.h '
                     f'/DCONFIG_VERSION=\\"2021-03-27\\" {files} /Fequickjs.dll\n')
        subprocess.run(['cmd', '/c', os.path.join(work, 'build.bat')], cwd=work, check=True)
        shutil.copy(os.path.join(work, 'quickjs.dll'), os.path.dirname(HERE))


if __name__ == '__main__':
    main(os.path.abspath(sys.argv[1]))
