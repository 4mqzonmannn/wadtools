"""Windowed front-end for the converter.

Files can be dropped onto the program's icon or added from here. The point of the
window is the rate difficulties: the rates are one click each and they are remembered
between runs, so a repeat conversion is just "add files, press Convert"."""

import os
import sys
import json
import queue
import threading
import traceback
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import core

SETTINGS = os.path.join(
    os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__)),
    'settings.json')


def load_settings():
    try:
        with open(SETTINGS, encoding='utf-8') as fp:
            return json.load(fp)
    except Exception:
        return {}


def save_settings(data):
    try:
        with open(SETTINGS, 'w', encoding='utf-8') as fp:
            json.dump(data, fp, indent=2)
    except OSError:
        pass  #A read-only folder is no reason to lose the conversion.


class App(ttk.Frame):
    def __init__(self, master, files=()):
        super().__init__(master, padding=10)
        self.grid(sticky='nsew')
        master.columnconfigure(0, weight=1)
        master.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        self.saved = load_settings()
        self.messages = queue.Queue()
        self.worker = None
        self.stop = threading.Event()

        self._build_files()
        self._build_rates()
        self._build_options()
        self._build_run()

        for f in files:
            self.add(f)
        self.refresh_rates()
        self.poll()

        if not core.FFMPEG:
            self.log('[!] ffmpeg was not found on your PATH and there is no ffmpeg.exe next '
                     'to this program.')
            self.log('[!] Charts still convert, but the audio cannot be converted to mp3 or '
                     'sped up for rate difficulties.')

    # ------------------------------------------------------------------ layout

    def _build_files(self):
        box = ttk.LabelFrame(self, text='Files', padding=8)
        box.grid(row=0, column=0, sticky='nsew', pady=(0, 8))
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        self.files = tk.Listbox(box, height=6, selectmode='extended', activestyle='none')
        self.files.grid(row=0, column=0, sticky='nsew')
        bar = ttk.Scrollbar(box, orient='vertical', command=self.files.yview)
        bar.grid(row=0, column=1, sticky='ns')
        self.files.configure(yscrollcommand=bar.set)

        side = ttk.Frame(box)
        side.grid(row=0, column=2, sticky='n', padx=(8, 0))
        ttk.Button(side, text='Add files…', command=self.pick_files).grid(sticky='ew')
        ttk.Button(side, text='Add folder…', command=self.pick_folder).grid(sticky='ew', pady=(4, 0))
        ttk.Button(side, text='Remove', command=self.remove_selected).grid(sticky='ew', pady=(4, 0))
        ttk.Button(side, text='Clear', command=lambda: self.files.delete(0, 'end')).grid(sticky='ew', pady=(4, 0))

        ttk.Label(box, text='.mc, .mcz and .zip. You can also drop files onto the program icon.',
                  foreground='#666').grid(row=1, column=0, columnspan=3, sticky='w', pady=(6, 0))

    def _build_rates(self):
        box = ttk.LabelFrame(self, text='Rate difficulties', padding=8)
        box.grid(row=1, column=0, sticky='ew', pady=(0, 8))
        box.columnconfigure(0, weight=1)

        chosen = set(self.saved.get('rates', []))
        grid = ttk.Frame(box)
        grid.grid(row=0, column=0, sticky='w')
        self.rate_vars = {}
        for n, rate in enumerate(core.COMMON_RATES):
            var = tk.BooleanVar(value=rate in chosen)
            var.trace_add('write', lambda *_: self.refresh_rates())
            ttk.Checkbutton(grid, text=f'{core.ratetag(rate)}x', variable=var).grid(
                row=n // 7, column=n % 7, sticky='w', padx=(0, 10))
            self.rate_vars[rate] = var

        row = ttk.Frame(box)
        row.grid(row=1, column=0, sticky='w', pady=(8, 0))
        ttk.Label(row, text='Custom:').grid(row=0, column=0)
        self.custom = ttk.Entry(row, width=10)
        self.custom.grid(row=0, column=1, padx=(4, 4))
        self.custom.insert(0, ', '.join(core.ratetag(r) for r in self.saved.get('custom', [])))
        self.custom.bind('<KeyRelease>', lambda _: self.refresh_rates())
        ttk.Label(row, text='(e.g. 1.35, 1.45)', foreground='#666').grid(row=0, column=2, padx=(0, 16))
        ttk.Button(row, text='None', width=6, command=self.clear_rates).grid(row=0, column=3)
        ttk.Button(row, text='1.1–1.3', width=8,
                   command=lambda: self.preset([1.1, 1.2, 1.3])).grid(row=0, column=4, padx=4)
        ttk.Button(row, text='Slower', width=8,
                   command=lambda: self.preset([0.85, 0.9, 0.95])).grid(row=0, column=5)

        self.summary = ttk.Label(box, text='', foreground='#0a6')
        self.summary.grid(row=2, column=0, sticky='w', pady=(8, 0))

    def _build_options(self):
        box = ttk.LabelFrame(self, text='Options', padding=8)
        box.grid(row=2, column=0, sticky='ew', pady=(0, 8))
        box.columnconfigure(1, weight=1)

        self.keeppitch = tk.BooleanVar(value=self.saved.get('keeppitch', True))
        self.tomp3 = tk.BooleanVar(value=self.saved.get('tomp3', True))
        self.compress = tk.BooleanVar(value=self.saved.get('compress', True))

        row = ttk.Frame(box)
        row.grid(row=0, column=0, columnspan=3, sticky='w')
        ttk.Checkbutton(row, text='Keep pitch when changing speed', variable=self.keeppitch).grid(row=0, column=0, padx=(0, 16))
        ttk.Checkbutton(row, text='Convert audio to mp3', variable=self.tomp3).grid(row=0, column=1, padx=(0, 16))
        ttk.Checkbutton(row, text='Pack into .osz', variable=self.compress).grid(row=0, column=2)

        ttk.Label(box, text='Output:').grid(row=1, column=0, sticky='w', pady=(8, 0))
        self.outdir = ttk.Entry(box)
        self.outdir.grid(row=1, column=1, sticky='ew', padx=(6, 6), pady=(8, 0))
        self.outdir.insert(0, self.saved.get('outdir', ''))
        ttk.Button(box, text='Browse…', command=self.pick_outdir).grid(row=1, column=2, pady=(8, 0))
        ttk.Label(box, text='Leave the output empty to write next to the files you converted.',
                  foreground='#666').grid(row=2, column=0, columnspan=3, sticky='w', pady=(4, 0))

    def _build_run(self):
        row = ttk.Frame(self)
        row.grid(row=3, column=0, sticky='ew', pady=(0, 8))
        row.columnconfigure(1, weight=1)
        self.button = ttk.Button(row, text='Convert', command=self.start)
        self.button.grid(row=0, column=0, padx=(0, 8))
        self.progress = ttk.Progressbar(row, mode='determinate')
        self.progress.grid(row=0, column=1, sticky='ew')

        box = ttk.LabelFrame(self, text='Log', padding=4)
        box.grid(row=4, column=0, sticky='nsew')
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)
        self.output = tk.Text(box, height=9, wrap='none', state='disabled')
        self.output.grid(row=0, column=0, sticky='nsew')
        bar = ttk.Scrollbar(box, orient='vertical', command=self.output.yview)
        bar.grid(row=0, column=1, sticky='ns')
        self.output.configure(yscrollcommand=bar.set)

    # ------------------------------------------------------------------- files

    def add(self, path):
        if os.path.splitext(path)[1].lower() not in ('.mc', '.mcz', '.zip'):
            return
        if path not in self.files.get(0, 'end'):
            self.files.insert('end', path)

    def pick_files(self):
        for f in filedialog.askopenfilenames(
                title='Add Malody charts',
                filetypes=[('Malody charts', '*.mc *.mcz *.zip'), ('All files', '*.*')]):
            self.add(f)

    def pick_folder(self):
        folder = filedialog.askdirectory(title='Add every chart in a folder')
        if not folder:
            return
        for f in sorted(core.walk(folder)):
            self.add(f)

    def pick_outdir(self):
        folder = filedialog.askdirectory(title='Where should the .osz files go?')
        if folder:
            self.outdir.delete(0, 'end')
            self.outdir.insert(0, folder)

    def remove_selected(self):
        for n in reversed(self.files.curselection()):
            self.files.delete(n)

    # ------------------------------------------------------------------- rates

    def custom_rates(self):
        found = []
        for token in self.custom.get().replace(',', ' ').split():
            try:
                r = round(float(token.lower().rstrip('x')), 4)
            except ValueError:
                continue
            if 0.1 <= r <= 5:
                found.append(r)
        return found

    def chosen_rates(self):
        return sorted({r for r, v in self.rate_vars.items() if v.get()} | set(self.custom_rates()))

    def refresh_rates(self, *_):
        rates = core.Options(rates=self.chosen_rates()).rates
        self.summary.configure(text='Difficulties: ' + ', '.join(f'{core.ratetag(r)}x' for r in rates))

    def clear_rates(self):
        for var in self.rate_vars.values():
            var.set(False)
        self.custom.delete(0, 'end')
        self.refresh_rates()

    def preset(self, rates):
        for rate, var in self.rate_vars.items():
            var.set(rate in rates)
        self.custom.delete(0, 'end')
        self.refresh_rates()

    # --------------------------------------------------------------------- run

    def log(self, message):
        self.messages.put(message)

    def poll(self):
        drained = False
        while True:
            try:
                item = self.messages.get_nowait()
            except queue.Empty:
                break
            drained = True
            if isinstance(item, tuple):
                kind, payload = item
                if kind == 'progress':
                    done, total = payload
                    self.progress.configure(maximum=total, value=done)
                elif kind == 'done':
                    self.finish(payload)
                continue
            self.output.configure(state='normal')
            self.output.insert('end', item + '\n')
            self.output.see('end')
            self.output.configure(state='disabled')
        if drained:
            self.update_idletasks()
        self.after(80, self.poll)

    def start(self):
        if self.worker and self.worker.is_alive():
            self.stop.set()
            self.button.configure(text='Stopping…', state='disabled')
            return

        inputs = list(self.files.get(0, 'end'))
        if not inputs:
            messagebox.showinfo('Nothing to convert', 'Add some .mc, .mcz or .zip files first.')
            return

        opts = core.Options(rates=self.chosen_rates(),
                            keeppitch=self.keeppitch.get(),
                            tomp3=self.tomp3.get(),
                            compress=self.compress.get())
        outdir = self.outdir.get().strip() or None

        save_settings({'rates': [r for r, v in self.rate_vars.items() if v.get()],
                       'custom': self.custom_rates(),
                       'keeppitch': self.keeppitch.get(),
                       'tomp3': self.tomp3.get(),
                       'compress': self.compress.get(),
                       'outdir': self.outdir.get().strip()})

        self.output.configure(state='normal')
        self.output.delete('1.0', 'end')
        self.output.configure(state='disabled')
        self.progress.configure(value=0)
        self.stop.clear()
        self.button.configure(text='Stop')

        if len(opts.rates) > 1 and not core.FFMPEG:
            self.log('[!] Without ffmpeg the rate difficulties will run against the original, '
                     'unsped audio.')

        def work():
            try:
                created = core.run(inputs, opts, outdir,
                                   log=self.log,
                                   progress=lambda d, t: self.messages.put(('progress', (d, t))),
                                   cancelled=self.stop.is_set)
            except Exception:
                self.log('[X] FATAL ERROR')
                for chunk in traceback.format_exc().splitlines():
                    self.log('    ' + chunk)
                created = []
            self.messages.put(('done', created))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def finish(self, created):
        self.button.configure(text='Convert', state='normal')
        if not created:
            self.log('\n[X] Nothing was created.')
            return
        self.log(f'\n(i) Created {len(created)} file(s):')
        for f in created:
            self.log(f'  * {f}')
        folder = os.path.dirname(created[0])
        if messagebox.askyesno('Done', f'Created {len(created)} file(s).\n\nOpen the output folder?'):
            try:
                subprocess.Popen(['explorer', folder])
            except OSError:
                pass


def main():
    root = tk.Tk()
    root.title(f'Malody to osu!mania Converter v{core.VERSION}')
    root.minsize(720, 620)
    try:
        #A onefile build unpacks its data to _MEIPASS, not to the folder holding the .exe.
        here = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
        root.iconbitmap(os.path.join(here, 'favicon.ico'))
    except tk.TclError:
        pass  #The icon is decoration, not a reason to refuse to start.
    App(root, files=sys.argv[1:])
    root.mainloop()


if __name__ == '__main__':
    main()
