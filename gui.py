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

try:
    #Optional: without it the window simply cannot be dropped onto, and files still
    #arrive by dropping them on the program icon or through Add files.
    from tkinterdnd2 import TkinterDnD, DND_FILES
except Exception:
    TkinterDnD = DND_FILES = None


def dropped_paths(data):
    """Split the path list a drop hands over.

    Paths with spaces arrive wrapped in braces, the rest are separated by spaces."""
    found, buf, brace = [], '', False
    for ch in data:
        if ch == '{' and not buf:
            brace = True
        elif ch == '}' and brace:
            found.append(buf)
            buf, brace = '', False
        elif ch == ' ' and not brace:
            if buf:
                found.append(buf)
            buf = ''
        else:
            buf += ch
    if buf:
        found.append(buf)
    return found

#Saved options used to live next to the program. The program usually lives on the
#Desktop, so that dropped a settings.json there on every run. Keep them where Windows
#keeps per-user state instead, and move an old file over the first time it is seen.
SETTINGS = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'),
                        'malody2osu', 'settings.json')

LEGACY_SETTINGS = os.path.join(
    os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else os.path.abspath(__file__)),
    'settings.json')


def load_settings():
    for path in (SETTINGS, LEGACY_SETTINGS):
        try:
            with open(path, encoding='utf-8') as fp:
                saved = json.load(fp)
        except Exception:
            continue
        if path is LEGACY_SETTINGS:
            #Carry the old file over, then take it off the Desktop.
            save_settings(saved)
            try:
                os.remove(LEGACY_SETTINGS)
            except OSError:
                pass
        return saved
    return {}


def save_settings(data):
    try:
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        with open(SETTINGS, 'w', encoding='utf-8') as fp:
            json.dump(data, fp, indent=2)
    except OSError:
        pass  #A read-only folder is no reason to lose the conversion.


class RateStrip(ttk.Frame):
    """A strip of every selectable rate, laid out in order and painted by dragging.

    Rates come in ranges far more often than one at a time ("everything from 1.1 to
    1.3"), so a press sets the mode and the drag paints every cell it passes over.
    Slower and faster than the original are coloured apart so the 1.0x line is visible
    at a glance."""

    COLS = 10
    CELL_W = 62
    CELL_H = 30
    GAP = 3

    IDLE_SLOW = '#f2ece4'
    IDLE_FAST = '#e8edf5'
    PICKED_SLOW = '#c8791f'
    PICKED_FAST = '#2f6fd0'
    EDGE = '#c9c9c9'

    def __init__(self, master, on_change=None):
        super().__init__(master)
        self.rates = core.selectable_rates()
        self.selected = set()
        self.on_change = on_change or (lambda: None)
        self.cells = {}
        self._anchor = None
        self._mode = True
        self._before = set()

        rows = -(-len(self.rates) // self.COLS)
        try:
            bg = ttk.Style().lookup('TFrame', 'background') or '#f0f0f0'
        except tk.TclError:
            bg = '#f0f0f0'

        self.canvas = tk.Canvas(self,
                                width=self.COLS * (self.CELL_W + self.GAP) + self.GAP,
                                height=rows * (self.CELL_H + self.GAP) + self.GAP,
                                highlightthickness=0, background=bg)
        self.canvas.grid(row=0, column=0, sticky='w')

        for n, rate in enumerate(self.rates):
            col, row = n % self.COLS, n // self.COLS
            x = self.GAP + col * (self.CELL_W + self.GAP)
            y = self.GAP + row * (self.CELL_H + self.GAP)
            rect = self.canvas.create_rectangle(x, y, x + self.CELL_W, y + self.CELL_H,
                                                outline=self.EDGE, width=1)
            text = self.canvas.create_text(x + self.CELL_W / 2, y + self.CELL_H / 2,
                                           text=f'{rate:.2f}', font=('Segoe UI', 9))
            self.cells[rate] = (rect, text)

        self.canvas.bind('<Button-1>', self._press)
        self.canvas.bind('<B1-Motion>', self._drag)
        self.canvas.bind('<ButtonRelease-1>', self._release)
        self.paint()

    def _index_at(self, event):
        col = int((self.canvas.canvasx(event.x) - self.GAP) // (self.CELL_W + self.GAP))
        row = int((self.canvas.canvasy(event.y) - self.GAP) // (self.CELL_H + self.GAP))
        if not 0 <= col < self.COLS or row < 0:
            return None
        n = row * self.COLS + col
        return n if 0 <= n < len(self.rates) else None

    def _press(self, event):
        n = self._index_at(event)
        if n is None:
            return
        #Pressing an unselected cell paints, pressing a selected one erases, and the
        #drag carries that decision across the whole range it covers.
        self._mode = self.rates[n] not in self.selected
        self._anchor = n
        self._before = set(self.selected)
        self._sweep(n)

    def _drag(self, event):
        n = self._index_at(event)
        if n is not None and self._anchor is not None:
            self._sweep(n)

    def _release(self, _):
        self._anchor = None

    def _sweep(self, n):
        #Cells outside the swept range keep whatever state they had before the press.
        self.selected = set(self._before)
        lo, hi = sorted((self._anchor, n))
        for rate in self.rates[lo:hi + 1]:
            if self._mode:
                self.selected.add(rate)
            else:
                self.selected.discard(rate)
        self.paint()
        self.on_change()

    def paint(self):
        for rate, (rect, text) in self.cells.items():
            picked = rate in self.selected
            slow = rate < 1.0
            if picked:
                fill = self.PICKED_SLOW if slow else self.PICKED_FAST
            else:
                fill = self.IDLE_SLOW if slow else self.IDLE_FAST
            self.canvas.itemconfigure(rect, fill=fill)
            self.canvas.itemconfigure(text, fill='#ffffff' if picked else '#444444')

    def get(self):
        return sorted(self.selected)

    def set(self, rates):
        self.selected = {r for r in rates if r in self.cells}
        self.paint()
        self.on_change()


class App(ttk.Frame):
    def __init__(self, master, files=()):
        super().__init__(master, padding=10)
        self.grid(sticky='nsew')
        master.columnconfigure(0, weight=1)
        master.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        self.saved = load_settings()
        core.set_ffmpeg(self.saved.get('ffmpeg', ''))
        self.messages = queue.Queue()
        self.worker = None
        self.stop = threading.Event()

        self._build_sources()
        self._build_rates()
        self._build_options()
        self._build_run()

        for f in files:
            self.add(f)
        self.refresh_rates()
        self.register_drops(master)
        self.poll()

        self.show_ffmpeg()
        if not core.FFMPEG:
            self.log('[!] ffmpeg was not found. Charts still convert, but the audio cannot be')
            self.log('[!] turned into mp3 or sped up, so rate difficulties would play at the')
            self.log('[!] original speed.')
            self.log('[!] Put ffmpeg.exe next to this program, or press Locate… under Options.')
            self.after(400, self.nag_ffmpeg)

    # ------------------------------------------------------------------ layout

    def _build_sources(self):
        self.tabs = ttk.Notebook(self)
        self.tabs.grid(row=0, column=0, sticky='nsew', pady=(0, 8))
        self.rowconfigure(0, weight=1)
        #The event fires before the notebook reports the new tab, so ask again once idle.
        self.tabs.bind('<<NotebookTabChanged>>', lambda _: self.after_idle(self.refresh_rates))
        self._build_files()
        self._build_songs()
        self._build_manage()

    def _build_files(self):
        box = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(box, text='  Convert Malody charts  ')
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)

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

        hint = ('.mc, .mcz, .zip and .osz. Drop them anywhere in this window, or onto the program icon.'
                if DND_FILES else
                '.mc, .mcz, .zip and .osz. You can also drop files onto the program icon.')
        ttk.Label(box, text=hint, foreground='#666').grid(row=1, column=0, columnspan=3,
                                                          sticky='w', pady=(6, 0))

    def _build_songs(self):
        box = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(box, text='  Rate an existing beatmap  ')
        box.columnconfigure(0, weight=2)
        box.columnconfigure(1, weight=3)
        box.rowconfigure(2, weight=1)

        top = ttk.Frame(box)
        top.grid(row=0, column=0, columnspan=2, sticky='ew')
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text='Songs:').grid(row=0, column=0)
        self.songsdir = ttk.Entry(top)
        self.songsdir.grid(row=0, column=1, sticky='ew', padx=(6, 6))
        self.songsdir.insert(0, self.saved.get('songsdir') or core.find_songs())
        ttk.Button(top, text='Browse…', command=self.pick_songs).grid(row=0, column=2)
        ttk.Button(top, text='Reload', command=self.reload_songs).grid(row=0, column=3, padx=(4, 0))

        find = ttk.Frame(box)
        find.grid(row=1, column=0, columnspan=2, sticky='ew', pady=(6, 4))
        find.columnconfigure(1, weight=1)
        ttk.Label(find, text='Find:').grid(row=0, column=0)
        self.filter = ttk.Entry(find)
        self.filter.grid(row=0, column=1, sticky='ew', padx=(6, 0))
        self.filter.bind('<KeyRelease>', lambda _: self.show_mapsets())

        left = ttk.Frame(box)
        left.grid(row=2, column=0, sticky='nsew', padx=(0, 6))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)
        self.mapsets = tk.Listbox(left, height=7, activestyle='none', exportselection=False)
        self.mapsets.grid(row=0, column=0, sticky='nsew')
        bar = ttk.Scrollbar(left, orient='vertical', command=self.mapsets.yview)
        bar.grid(row=0, column=1, sticky='ns')
        self.mapsets.configure(yscrollcommand=bar.set)
        self.mapsets.bind('<<ListboxSelect>>', lambda _: self.show_difficulties())

        right = ttk.Frame(box)
        right.grid(row=2, column=1, sticky='nsew')
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=1)
        self.diffs = tk.Listbox(right, height=7, selectmode='extended',
                                activestyle='none', exportselection=False)
        self.diffs.grid(row=0, column=0, sticky='nsew')
        bar = ttk.Scrollbar(right, orient='vertical', command=self.diffs.yview)
        bar.grid(row=0, column=1, sticky='ns')
        self.diffs.configure(yscrollcommand=bar.set)
        #In BPM mode the summary shows what each picked difficulty will be sped up by.
        self.diffs.bind('<<ListboxSelect>>', lambda _: self.refresh_rates())

        live = ttk.Frame(box)
        live.grid(row=3, column=0, columnspan=2, sticky='ew', pady=(6, 0))
        ttk.Button(live, text="Use osu!'s selection",
                   command=self.grab_selection).grid(row=0, column=0)
        self.follow = tk.BooleanVar(value=self.saved.get('follow', False))
        ttk.Checkbutton(live, text='Follow osu!', variable=self.follow,
                        command=self.follow_changed).grid(row=0, column=1, padx=(8, 0))
        self.nowplaying = ttk.Label(live, text='', foreground='#0a6')
        self.nowplaying.grid(row=0, column=2, padx=(12, 0), sticky='w')

        ttk.Label(box, text='Pick a mapset, then the difficulties to rate. The new difficulties '
                            'are written straight into the Songs folder.',
                  foreground='#666').grid(row=4, column=0, columnspan=2, sticky='w', pady=(6, 0))

        self.allmapsets = []
        self.diffpaths = []
        self.osu = core.OsuMemory()
        self.lastseen = None
        self.load_mapsets()
        if self.follow.get():
            self.follow_changed()

    def _build_manage(self):
        box = ttk.Frame(self.tabs, padding=8)
        self.tabs.add(box, text='  Clean up rate difficulties  ')
        box.columnconfigure(0, weight=1)
        box.rowconfigure(1, weight=1)

        top = ttk.Frame(box)
        top.grid(row=0, column=0, sticky='ew')
        ttk.Button(top, text='Scan Songs folder', command=self.scan_generated).grid(row=0, column=0)
        ttk.Button(top, text='Select all', command=lambda: self.made.selection_set(0, 'end')).grid(row=0, column=1, padx=4)
        ttk.Button(top, text='Select none', command=lambda: self.made.selection_clear(0, 'end')).grid(row=0, column=2)
        self.madetotal = ttk.Label(top, text='', foreground='#0a6')
        self.madetotal.grid(row=0, column=3, padx=(12, 0))

        wrap = ttk.Frame(box)
        wrap.grid(row=1, column=0, sticky='nsew', pady=(6, 0))
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)
        self.made = tk.Listbox(wrap, height=9, selectmode='extended', activestyle='none',
                               exportselection=False)
        self.made.grid(row=0, column=0, sticky='nsew')
        bar = ttk.Scrollbar(wrap, orient='vertical', command=self.made.yview)
        bar.grid(row=0, column=1, sticky='ns')
        self.made.configure(yscrollcommand=bar.set)
        self.made.bind('<<ListboxSelect>>', lambda _: self.made_selected())

        bottom = ttk.Frame(box)
        bottom.grid(row=2, column=0, sticky='ew', pady=(6, 0))
        self.deletebtn = ttk.Button(bottom, text='Delete selected…', command=self.delete_generated)
        self.deletebtn.grid(row=0, column=0)
        self.dropaudio = tk.BooleanVar(value=True)
        ttk.Checkbutton(bottom, text='Also delete audio nothing else uses',
                        variable=self.dropaudio).grid(row=0, column=1, padx=(8, 0))

        ttk.Label(box, text='Only difficulties this program created. Originals are never listed. '
                            'Ones it did not stamp are marked, so check those before deleting.',
                  foreground='#666').grid(row=3, column=0, sticky='w', pady=(6, 0))

        self.generated = []

    # ------------------------------------------------------ cleaning up

    def scan_generated(self):
        songs = self.songsdir.get().strip()
        self.made.delete(0, 'end')
        self.generated = core.find_generated(songs, log=self.log)
        for g in self.generated:
            self.made.insert('end', f'{core.human(g.size):>9s}   {g.label}')
        total = sum(g.size for g in self.generated)
        waste = sum(core.audio_waste(self.generated).values()) if self.generated else 0
        self.madetotal.configure(
            text=f'{len(self.generated)} found, {core.human(total + waste)} with their audio')
        self.made_selected()
        if not self.generated:
            self.log('(i) No rate difficulties of this program found in the Songs folder.')

    def made_selected(self):
        picked = [self.generated[n] for n in self.made.curselection()]
        if not picked:
            self.deletebtn.configure(text='Delete selected…')
            return
        size = sum(g.size for g in picked) + sum(core.audio_waste(picked).values())
        self.deletebtn.configure(text=f'Delete {len(picked)} ({core.human(size)})…')

    def delete_generated(self):
        picked = [self.generated[n] for n in self.made.curselection()]
        if not picked:
            messagebox.showinfo('Nothing selected', 'Pick the difficulties you want removed.')
            return

        waste = core.audio_waste(picked) if self.dropaudio.get() else {}
        size = sum(g.size for g in picked) + sum(waste.values())
        unstamped = [g for g in picked if not g.marked]

        warning = ''
        if unstamped:
            warning = (f'\n\n{len(unstamped)} of these were not stamped by this program and '
                       f'were identified only by their name. Check them first:\n  '
                       + '\n  '.join(g.label.split('|')[-1].strip() for g in unstamped[:6]))

        if not messagebox.askyesno(
                'Delete rate difficulties',
                f'Permanently delete {len(picked)} difficulties'
                + (f' and {len(waste)} audio files' if waste else '')
                + f', freeing {core.human(size)}?\n\n'
                  'Original difficulties are not touched.' + warning):
            return

        self.output.configure(state='normal')
        self.output.delete('1.0', 'end')
        self.output.configure(state='disabled')
        core.delete_generated(picked, log=self.log, audio=self.dropaudio.get())
        self.scan_generated()

    # ------------------------------------------------- what osu! has selected

    def grab_selection(self, quiet=False):
        """Select whatever difficulty osu! is sitting on right now."""
        found = self.osu.selection()
        if not found:
            self.nowplaying.configure(text='')
            if not quiet:
                messagebox.showinfo('osu! not readable',
                                    'Could not read a selected beatmap from osu!.\n\n'
                                    'Start osu! and open song select, then try again.')
            return False

        folder, wanted = found.get('folder'), found.get('file')
        self.nowplaying.configure(
            text=f"osu!: {found.get('artist')} - {found.get('title')} [{found.get('difficulty')}]")

        if folder not in self.allmapsets:
            self.load_mapsets()
        if folder not in self.shown:
            #It is filtered out of the list, so drop the filter rather than fail silently.
            self.filter.delete(0, 'end')
            self.show_mapsets()
        if folder not in self.shown:
            if not quiet:
                messagebox.showinfo('Not in this folder',
                                    f'osu! has "{folder}" selected, but it is not in\n'
                                    f'{self.songsdir.get().strip()}.\n\n'
                                    'Check the Songs folder above.')
            return False

        n = self.shown.index(folder)
        self.mapsets.selection_clear(0, 'end')
        self.mapsets.selection_set(n)
        self.mapsets.see(n)
        self.show_difficulties()

        for i, path in enumerate(self.diffpaths):
            if os.path.basename(path) == wanted:
                self.diffs.selection_clear(0, 'end')
                self.diffs.selection_set(i)
                self.diffs.see(i)
                self.refresh_rates()
                return True

        if not quiet:
            messagebox.showinfo('Difficulty not found',
                                f'The mapset is selected, but "{wanted}" is not in it.')
        return False

    def follow_changed(self):
        if self.follow.get():
            self.grab_selection(quiet=True)
            self.poll_osu()

    def poll_osu(self):
        if not self.follow.get():
            return
        found = self.osu.selection()
        current = (found or {}).get('file')
        if current and current != self.lastseen:
            self.lastseen = current
            self.grab_selection(quiet=True)
        elif not found:
            self.nowplaying.configure(text='')
        self.after(700, self.poll_osu)

    # ------------------------------------------------------------------- songs

    def pick_songs(self):
        folder = filedialog.askdirectory(title='Where is your osu! Songs folder?')
        if folder:
            self.songsdir.delete(0, 'end')
            self.songsdir.insert(0, folder)
            self.load_mapsets()

    def reload_songs(self):
        """Read the Songs folder again without losing the place in it.

        Rebuilding the list drops the selection, and Follow osu! only acts when osu!'s
        choice changes, so it has to be put back here."""
        picked = self.mapsets.curselection()
        mapset = self.shown[picked[0]] if picked else None
        diffs = {self.diffpaths[n] for n in self.diffs.curselection()}

        self.load_mapsets()
        if self.follow.get() and self.grab_selection(quiet=True):
            return
        if mapset not in self.shown:
            return
        n = self.shown.index(mapset)
        self.mapsets.selection_clear(0, 'end')
        self.mapsets.selection_set(n)
        self.mapsets.see(n)
        self.show_difficulties()
        for i, path in enumerate(self.diffpaths):
            if path in diffs:
                self.diffs.selection_set(i)
                self.diffs.see(i)
        self.refresh_rates()

    def load_mapsets(self):
        folder = self.songsdir.get().strip()
        self.allmapsets = []
        if hasattr(self, 'bpmcache'):
            self.bpmcache.clear()      #a difficulty may have been edited since
        if os.path.isdir(folder):
            try:
                self.allmapsets = sorted((e.name for e in os.scandir(folder) if e.is_dir()),
                                         key=str.lower)
            except OSError as e:
                self.log(f'[!] Could not read the Songs folder ({e}).')
        elif folder:
            self.log(f'[!] {folder} is not a folder.')
        self.show_mapsets()

    def show_mapsets(self):
        needle = self.filter.get().strip().lower()
        self.shown = [m for m in self.allmapsets if needle in m.lower()] if needle else self.allmapsets
        self.mapsets.delete(0, 'end')
        for name in self.shown[:2000]:
            self.mapsets.insert('end', name)
        self.diffs.delete(0, 'end')
        self.diffpaths = []

    def show_difficulties(self):
        picked = self.mapsets.curselection()
        self.diffs.delete(0, 'end')
        self.diffpaths = []
        if not picked:
            return
        folder = os.path.join(self.songsdir.get().strip(), self.shown[picked[0]])
        for path in sorted(core.files_in(folder, '*.osu'), key=str.lower):
            version, _ = core.osu_summary(path)
            self.diffs.insert('end', version)
            self.diffpaths.append(path)
        self.refresh_rates()

    def _build_rates(self):
        box = ttk.LabelFrame(self, text='Rate difficulties', padding=8)
        box.grid(row=1, column=0, sticky='ew', pady=(0, 8))
        box.columnconfigure(0, weight=1)

        modes = ttk.Frame(box)
        modes.grid(row=0, column=0, sticky='w', pady=(0, 6))
        self.ratemode = tk.StringVar(value=self.saved.get('ratemode', 'speed'))
        ttk.Label(modes, text='Make them by:').grid(row=0, column=0, padx=(0, 8))
        ttk.Radiobutton(modes, text='Speed (1.1x, 1.2x…)', value='speed', variable=self.ratemode,
                        command=self.show_ratemode).grid(row=0, column=1, padx=(0, 12))
        ttk.Radiobutton(modes, text='BPM (180, 190, 200…)', value='bpm', variable=self.ratemode,
                        command=self.show_ratemode).grid(row=0, column=2)

        #Speed and BPM share the spot below the switch; only one is shown at a time.
        self.speedbox = ttk.Frame(box)
        self.speedbox.grid(row=1, column=0, sticky='ew')
        self.bpmbox = ttk.Frame(box)
        self.bpmbox.grid(row=1, column=0, sticky='ew')
        self._build_bpms(self.bpmbox)
        box = self.speedbox

        ttk.Label(box, text='Drag across the rates you want. 1.00x is always converted, '
                            'so it is not in the list.',
                  foreground='#666').grid(row=0, column=0, sticky='w', pady=(0, 6))

        self.strip = RateStrip(box, on_change=self.refresh_rates)
        self.strip.grid(row=1, column=0, sticky='w')
        self.strip.selected = {r for r in self.saved.get('rates', []) if r in self.strip.cells}
        self.strip.paint()

        row = ttk.Frame(box)
        row.grid(row=2, column=0, sticky='w', pady=(8, 0))
        ttk.Button(row, text='None', width=7, command=lambda: self.strip.set([])).grid(row=0, column=0)
        ttk.Button(row, text='1.05–1.30', width=11,
                   command=lambda: self.strip.set(self.span(1.05, 1.30))).grid(row=0, column=1, padx=4)
        ttk.Button(row, text='0.70–0.95', width=11,
                   command=lambda: self.strip.set(self.span(0.70, 0.95))).grid(row=0, column=2)
        ttk.Label(row, text='Also:').grid(row=0, column=3, padx=(16, 4))
        self.custom = ttk.Entry(row, width=12)
        self.custom.grid(row=0, column=4)
        self.custom.insert(0, ', '.join(core.ratetag(r) for r in self.saved.get('custom', [])))
        self.custom.bind('<KeyRelease>', lambda _: self.refresh_rates())
        ttk.Label(row, text='rates outside 0.5–2.0, e.g. 2.5', foreground='#666').grid(row=0, column=5, padx=(6, 0))

        self.summary = ttk.Label(box.master, text='', foreground='#0a6', wraplength=700, justify='left')
        self.summary.grid(row=2, column=0, sticky='w', pady=(8, 0))
        self.show_ratemode()

    #Enough for any sensible range; past this a typo (step 1 over 30-999) would queue
    #up hundreds of audio encodes.
    MAX_BPMS = 60

    def _build_bpms(self, box):
        ttk.Label(box, text='Each difficulty is sped up or slowed down to land on these BPMs, '
                            'measured from the BPM it spends the longest at.',
                  foreground='#666').grid(row=0, column=0, sticky='w', pady=(0, 6))

        row = ttk.Frame(box)
        row.grid(row=1, column=0, sticky='w')
        self.bpm_from = tk.StringVar(value=str(self.saved.get('bpm_from', 160)))
        self.bpm_to = tk.StringVar(value=str(self.saved.get('bpm_to', 240)))
        self.bpm_step = tk.StringVar(value=str(self.saved.get('bpm_step', 10)))
        self.bpm_range = tk.BooleanVar(value=self.saved.get('bpm_range', True))
        ttk.Checkbutton(row, text='From', variable=self.bpm_range,
                        command=self.refresh_rates).grid(row=0, column=0, padx=(0, 4))
        for col, (label, var, low, high, inc) in enumerate((
                (None, self.bpm_from, 1, 999, 5),
                ('to', self.bpm_to, 1, 999, 5),
                ('every', self.bpm_step, 1, 100, 1))):
            if label:
                ttk.Label(row, text=label).grid(row=0, column=col * 2, padx=(10, 4))
            ttk.Spinbox(row, from_=low, to=high, increment=inc, width=6,
                        textvariable=var).grid(row=0, column=col * 2 + 1)
            var.trace_add('write', lambda *_: self.refresh_rates())
        ttk.Label(row, text='bpm').grid(row=0, column=6, padx=(4, 0))

        row = ttk.Frame(box)
        row.grid(row=2, column=0, sticky='w', pady=(8, 0))
        ttk.Label(row, text='Also:').grid(row=0, column=1, padx=(0, 4))
        self.bpm_custom = ttk.Entry(row, width=18)
        self.bpm_custom.grid(row=0, column=2)
        self.bpm_custom.insert(0, ', '.join(core.ratetag(b) for b in self.saved.get('bpm_custom', [])))
        self.bpm_custom.bind('<KeyRelease>', lambda _: self.refresh_rates())
        ttk.Label(row, text='single BPMs, e.g. 175, 222', foreground='#666').grid(row=0, column=3, padx=(6, 0))

        self.bpmcache = {}

    def show_ratemode(self):
        if self.ratemode.get() == 'bpm':
            self.speedbox.grid_remove()
            self.bpmbox.grid()
        else:
            self.bpmbox.grid_remove()
            self.speedbox.grid()
        self.refresh_rates()

    @staticmethod
    def span(low, high):
        return [r for r in core.selectable_rates() if low - 1e-9 <= r <= high + 1e-9]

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

        ttk.Label(box, text='ffmpeg:').grid(row=4, column=0, sticky='w', pady=(8, 0))
        self.ffmpeg = ttk.Label(box, text='', foreground='#666')
        self.ffmpeg.grid(row=4, column=1, sticky='w', padx=(6, 6), pady=(8, 0))
        ttk.Button(box, text='Locate…', command=self.pick_ffmpeg).grid(row=4, column=2, pady=(8, 0))

        ttk.Label(box, text='Tags:').grid(row=1, column=0, sticky='w', pady=(8, 0))
        self.tags = ttk.Entry(box)
        self.tags.grid(row=1, column=1, sticky='ew', padx=(6, 6), pady=(8, 0))
        self.tags.insert(0, self.saved.get('tags', ''))
        ttk.Label(box, text='space separated', foreground='#666').grid(row=1, column=2, pady=(8, 0))

        ttk.Label(box, text='Output:').grid(row=2, column=0, sticky='w', pady=(8, 0))
        self.outdir = ttk.Entry(box)
        self.outdir.grid(row=2, column=1, sticky='ew', padx=(6, 6), pady=(8, 0))
        self.outdir.insert(0, self.saved.get('outdir', ''))
        ttk.Button(box, text='Browse…', command=self.pick_outdir).grid(row=2, column=2, pady=(8, 0))
        ttk.Label(box, text='Leave the output empty to write next to the files you converted.',
                  foreground='#666').grid(row=3, column=0, columnspan=3, sticky='w', pady=(4, 0))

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
        if os.path.splitext(path)[1].lower() not in ('.mc', '.mcz', '.zip', '.osz'):
            return
        if path not in self.files.get(0, 'end'):
            self.files.insert('end', path)

    def register_drops(self, widget):
        """Make every widget in the window a drop target.

        tkdnd registers a target per widget and does not let a drop fall through to the
        parent, so registering the window alone leaves every button, label and list in
        it inert - which reads as drag and drop simply not working."""
        if not DND_FILES:
            return
        try:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind('<<Drop>>', self.on_drop)
        except Exception:
            pass  #Some widgets refuse; the rest of the window still accepts drops.
        for child in widget.winfo_children():
            self.register_drops(child)

    def on_drop(self, event):
        added = 0
        for path in dropped_paths(event.data):
            path = path.strip()
            if os.path.isdir(path):
                for f in sorted(core.walk(path)):
                    before = self.files.size()
                    self.add(f)
                    added += self.files.size() - before
            else:
                before = self.files.size()
                self.add(path)
                added += self.files.size() - before
        self.tabs.select(0)
        if added:
            self.log(f'(i) Added {added} file(s).')
        else:
            self.log('[!] Nothing dropped that this program converts (.mc, .mcz, .zip, .osz).')

    def pick_files(self):
        for f in filedialog.askopenfilenames(
                title='Add Malody charts or osu! mapsets',
                filetypes=[('Malody charts / osu! mapsets', '*.mc *.mcz *.zip *.osz'),
                           ('All files', '*.*')]):
            self.add(f)

    def pick_folder(self):
        folder = filedialog.askdirectory(title='Add every chart in a folder')
        if not folder:
            return
        for f in sorted(core.walk(folder)):
            self.add(f)

    def nag_ffmpeg(self):
        """Say it once, plainly, the first time someone opens this without ffmpeg."""
        if messagebox.askyesno(
                'ffmpeg not found',
                'ffmpeg is missing, so this program cannot convert the audio to mp3 or '
                'speed it up.\n\n'
                'Charts still convert, but every rate difficulty would play against the '
                'original, unsped audio.\n\n'
                'Two ways to fix it:\n'
                '  • put ffmpeg.exe in the same folder as this program\n'
                '  • or press Locate… and point at an ffmpeg.exe you already have\n\n'
                'Open the ffmpeg download page now?'):
            import webbrowser
            webbrowser.open('https://www.gyan.dev/ffmpeg/builds/')

    def show_ffmpeg(self):
        if core.FFMPEG:
            where = core.FFMPEG
            if len(where) > 58:
                where = '…' + where[-57:]
            self.ffmpeg.configure(text=where, foreground='#0a6')
        else:
            self.ffmpeg.configure(
                text='not found — rate difficulties will use the original, unsped audio',
                foreground='#b00')

    def pick_ffmpeg(self):
        picked = filedialog.askopenfilename(title='Where is ffmpeg.exe?',
                                            filetypes=[('ffmpeg', 'ffmpeg.exe'),
                                                       ('Programs', '*.exe')])
        if not picked:
            return
        core.set_ffmpeg(picked)
        self.show_ffmpeg()
        if core.FFMPEG:
            self.log(f'(i) Using {core.FFMPEG}')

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
        return sorted(set(self.strip.get()) | set(self.custom_rates()))

    def bpm_custom_values(self):
        found = []
        for token in self.bpm_custom.get().replace(',', ' ').split():
            try:
                b = round(float(token.lower().removesuffix('bpm')), 3)
            except ValueError:
                continue
            if 1 <= b <= 999:
                found.append(b)
        return found

    def chosen_bpms(self):
        """The target BPMs picked, and whether the range had to be cut short."""
        found, cut = set(), False
        if self.bpm_range.get():
            try:
                low, high, step = (float(v.get()) for v in (self.bpm_from, self.bpm_to, self.bpm_step))
            except ValueError:
                low = high = step = 0
            if low > 0 and high > 0 and step > 0:
                low, high = sorted((low, high))
                count = int((high - low) / step + 1e-9) + 1
                cut = count > self.MAX_BPMS
                found |= {round(low + n * step, 3) for n in range(min(count, self.MAX_BPMS))}
        found |= set(self.bpm_custom_values())
        return sorted(found), cut

    def options(self):
        """Options for the rates or BPMs picked, without the per-run settings."""
        if self.ratemode.get() == 'bpm':
            return core.Options(bpms=self.chosen_bpms()[0])
        return core.Options(rates=self.chosen_rates())

    def base_bpm(self, path):
        """Main BPM of a difficulty in the Songs list, remembered so a click stays quick."""
        if path not in self.bpmcache:
            try:
                self.bpmcache[path] = core.osu_bpm(core.read_osu(path))
            except OSError:
                self.bpmcache[path] = None
        return self.bpmcache[path]

    def refresh_bpms(self):
        bpms, cut = self.chosen_bpms()
        if not bpms:
            self.summary.configure(text='No BPMs picked yet.')
            return
        text = f'{len(bpms)} BPMs: ' + ', '.join(core.ratetag(b) for b in bpms)
        if cut:
            text += f'  (the range stops after {self.MAX_BPMS}; widen the step)'

        picked = [self.diffpaths[n] for n in self.diffs.curselection()] \
            if self.tabs.index('current') == 1 else []
        if not picked:
            text += '\nEach chart gets its own rates, worked out from its BPM when it is converted.'
        opts = core.Options(bpms=bpms)
        for path in picked[:3]:
            base = self.base_bpm(path)
            name = core.osu_summary(path)[0]
            if not base:
                text += f'\n[{name}] has no BPM to measure from.'
                continue
            made = [t for t in opts.targets(base) if t[0] != 1.0]
            text += (f'\n[{name}] {core.ratetag(round(base, 2))}bpm → '
                     + ', '.join(f'{core.ratetag(b)} ({r:.2f}x)' for r, _, b in made))
            if len(made) < len(bpms):
                text += f'  ({len(bpms) - len(made)} skipped)'
        if len(picked) > 3:
            text += f'\n…and {len(picked) - 3} more difficulties.'
        self.summary.configure(text=text)

    def refresh_rates(self, *_):
        if getattr(self, 'summary', None) is None:
            return      #still building the window
        if self.ratemode.get() == 'bpm':
            self.refresh_bpms()
            return
        rates = core.Options(rates=self.chosen_rates()).rates
        #Rating a beatmap that is already in the Songs folder never re-creates the
        #original, so counting 1x there would promise a difficulty that is not made.
        if getattr(self, 'tabs', None) is not None and self.tabs.index('current') == 1:
            rates = [r for r in rates if r != 1.0]
        if not rates:
            self.summary.configure(text='No rates picked yet.')
            return
        self.summary.configure(text=f'{len(rates)} difficulties: '
                                    + ', '.join(f'{core.ratetag(r)}x' for r in rates))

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

        tab = self.tabs.index('current')
        if tab == 2:
            messagebox.showinfo('Nothing to convert',
                                'This tab removes rate difficulties. Use "Delete selected" '
                                'below the list.')
            return

        ratemode = tab == 1
        if ratemode:
            inputs = [self.diffpaths[n] for n in self.diffs.curselection()]
            if not inputs:
                messagebox.showinfo('Nothing to rate',
                                    'Pick a mapset and then the difficulties you want rate '
                                    'versions of.')
                return
            if not self.options().wants_more():
                what = 'BPM' if self.ratemode.get() == 'bpm' else 'rate'
                messagebox.showinfo(f'No {what}s', f'Pick at least one {what}.\n\nThe original '
                                                   'speed is already in your Songs folder, so '
                                                   'there is nothing to make without one.')
                return
        else:
            inputs = list(self.files.get(0, 'end'))
            if not inputs:
                messagebox.showinfo('Nothing to convert', 'Add some .mc, .mcz, .zip or .osz files first.')
                return

        opts = self.options()
        opts.keeppitch = self.keeppitch.get()
        opts.tomp3 = self.tomp3.get()
        opts.compress = self.compress.get()
        opts.tags = self.tags.get().strip()
        outdir = self.outdir.get().strip() or None

        save_settings({'rates': self.strip.get(),
                       'custom': self.custom_rates(),
                       'ratemode': self.ratemode.get(),
                       'bpm_range': self.bpm_range.get(),
                       'bpm_from': self.bpm_from.get().strip(),
                       'bpm_to': self.bpm_to.get().strip(),
                       'bpm_step': self.bpm_step.get().strip(),
                       'bpm_custom': self.bpm_custom_values(),
                       'keeppitch': self.keeppitch.get(),
                       'tomp3': self.tomp3.get(),
                       'compress': self.compress.get(),
                       'tags': self.tags.get().strip(),
                       'ffmpeg': core.FFMPEG or '',
                       'outdir': self.outdir.get().strip(),
                       'songsdir': self.songsdir.get().strip(),
                       'follow': self.follow.get()})

        self.output.configure(state='normal')
        self.output.delete('1.0', 'end')
        self.output.configure(state='disabled')
        self.progress.configure(value=0)
        self.stop.clear()
        self.button.configure(text='Stop')

        if opts.wants_more() and not core.FFMPEG:
            self.log('[!] Without ffmpeg the rate difficulties will run against the original, '
                     'unsped audio.')

        def work():
            report = lambda d, t: self.messages.put(('progress', (d, t)))
            try:
                if ratemode:
                    created = core.run_rates(inputs, opts, log=self.log,
                                             progress=report, cancelled=self.stop.is_set)
                else:
                    created = core.run(inputs, opts, outdir, log=self.log,
                                       progress=report, cancelled=self.stop.is_set)
            except Exception:
                report = traceback.format_exc()
                self.log('[X] FATAL ERROR')
                for chunk in report.splitlines():
                    self.log('    ' + chunk)
                saved = crash_log(report)
                if saved:
                    self.log(f'[X] Saved a crash log to {saved}')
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


def crash_log(text):
    """Leave a crash where whoever is running this can find and send it."""
    from datetime import datetime
    folder = os.path.dirname(SETTINGS)
    try:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f'CrashLog_{datetime.now():%Y%m%d%H%M%S}.log')
        with open(path, 'w', encoding='utf-8') as fp:
            fp.write(f'malody2osu v{core.VERSION}\n')
            fp.write(f'python {sys.version}\n')
            fp.write(f'ffmpeg {core.FFMPEG}\n\n')
            fp.write(text)
        return path
    except OSError:
        return None


def main():
    root = TkinterDnD.Tk() if TkinterDnD else tk.Tk()
    root.title(f'Malody to osu!mania Converter v{core.VERSION}')
    root.minsize(760, 720)
    try:
        #A onefile build unpacks its data to _MEIPASS, not to the folder holding the .exe.
        here = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
        root.iconbitmap(os.path.join(here, 'favicon.ico'))
    except tk.TclError:
        pass  #The icon is decoration, not a reason to refuse to start.

    def failed(kind, value, tb):
        report = ''.join(traceback.format_exception(kind, value, tb))
        saved = crash_log(report)
        where = f'A crash log was saved to:\n{saved}' if saved else 'No crash log could be written.'
        messagebox.showerror('Something went wrong', f'{value}\n\n{where}')

    root.report_callback_exception = failed
    App(root, files=sys.argv[1:])
    root.mainloop()


if __name__ == '__main__':
    main()
