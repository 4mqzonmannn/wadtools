"""Windowed front-end for the converter.

Files can be dropped onto the program's icon or added from here. The point of the
window is the rate difficulties: the rates are one click each and they are remembered
between runs, so a repeat conversion is just "add files, press Convert".

What things look like lives in ui.py; this module is what they do."""

import os
import re
import sys
import json
import queue
import threading
import time
import traceback
import subprocess
import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import Image, ImageOps, ImageTk

import analysis
import core
import ui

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


def plural(n, one, many=None):
    return f'{n} {one if n == 1 else many or one + "s"}'


def mapset_words(folder):
    """(title, artist) out of a mapset folder's name, "123 Artist - Title"."""
    name = re.sub(r'^\d+\s+', '', folder)
    artist, dash, title = name.partition(' - ')
    return (title, artist) if dash and title else (name or folder, '')


def dan_words(label):
    """ManiaMapAnalyser's "Reform 4 high || LN 5 mid" for people."""
    return ' · '.join(part.strip() for part in (label or '').split('||') if part.strip())


class Artwork:
    """Reads background pictures off the disk without holding the window up.

    Newest request first, and only so many waiting: while a list is being scrolled the
    rows that matter are the ones on screen now, not the ones that flew past."""

    WAITING = 40
    THUMB = (560, 70)

    def __init__(self, post):
        self.post = post
        self.jobs, self.asked = [], set()
        self.wake = threading.Condition()
        self.thread = None

    def ask(self, kind, key, path):
        with self.wake:
            if (kind, key) in self.asked:
                return
            self.asked.add((kind, key))
            self.jobs.append((kind, key, path))
            while len(self.jobs) > self.WAITING:
                self.asked.discard(self.jobs.pop(0)[:2])
            self.wake.notify()
        if self.thread is None:
            self.thread = threading.Thread(target=self._work, daemon=True)
            self.thread.start()

    def forget(self):
        with self.wake:
            self.jobs, self.asked = [], set()

    def _work(self):
        while True:
            with self.wake:
                while not self.jobs:
                    self.wake.wait()
                kind, key, path = self.jobs.pop()
            try:
                img = self._load(kind, path)
            except Exception:
                img = None      #a broken picture is only a missing picture
            if kind == 'hero':
                with self.wake:
                    self.asked.discard((kind, key))
            self.post(('art', (kind, key, img)))

    def _load(self, kind, path):
        if kind == 'thumb':
            path = next(iter(core.files_in(path, '*.osu')), '')
        path = core.osu_background(path) if path else ''
        if not path:
            return None
        with Image.open(path) as img:
            if kind == 'thumb':
                img.draft('RGB', self.THUMB)
                return ImageOps.fit(img.convert('RGB'), self.THUMB, Image.BILINEAR)
            img.draft('RGB', (1000, 600))
            img = img.convert('RGB')
            img.thumbnail((1000, 1000))
            return img


class Progress(tk.Canvas):
    """A thin line along the action bar; invisible while there is nothing to show."""

    def __init__(self, master):
        super().__init__(master, height=4, width=100, bg=ui.bg_of(master), highlightthickness=0, bd=0)
        self.part = None
        self.bind('<Configure>', lambda _: self.draw())

    def set(self, part):
        if part is None or self.part is None or part < self.part:
            ui.tween(self, 'part', part, part, self._show)
        else:
            ui.tween(self, 'part', self.part, part, self._show, 200)

    def _show(self, part):
        self.part = part
        self.draw()

    def draw(self):
        self.delete('all')
        if self.part is not None:
            w = self.winfo_width()
            ui.plate(self, 0, 0, w, 4, 2, ui.RAISED)
            ui.plate(self, 0, 0, max(4, w * self.part), 4, 2, ui.PINK)


class App(tk.Frame):
    #Enough for any sensible range; past this a typo (step 1 over 30-999) would queue
    #up hundreds of audio encodes.
    MAX_BPMS = 60

    def __init__(self, master, files=()):
        super().__init__(master, bg=ui.BASE, padx=20, pady=16)
        master.configure(bg=ui.BASE)
        self.grid(sticky='nsew')
        master.columnconfigure(0, weight=1)
        master.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        self.saved = load_settings()
        core.set_ffmpeg(self.saved.get('ffmpeg', ''))
        self.messages = queue.Queue()
        self.worker = None
        self.stop = threading.Event()
        self.warnings = 0
        self.created = []

        self.osu = core.OsuMemory()
        self.osulock = threading.Lock()
        self.following = threading.Event()
        self.watcher = None
        self.lastseen = None

        self.allmapsets, self.shown = [], []
        self.current = None         #folder name of the mapset whose difficulties are listed
        self.diffpaths, self.generated = [], []
        self.infocache, self.thumbs = {}, {}
        self.art = Artwork(self.messages.put)
        self.analyst = analysis.Analyst(lambda news: self.messages.put(('known', news)))
        self.hovered = None         #the rate under the mouse
        self.artpath = None
        self.scanned = False
        self.ready = False          #still building; nothing to summarise yet

        first = 'files' if files else self.saved.get('tab', 'files')
        self.tab = tk.StringVar(self, value=first if first in ('files', 'songs', 'clean') else 'files')
        self.keeppitch = tk.BooleanVar(self, value=self.saved.get('keeppitch', True))
        self.tomp3 = tk.BooleanVar(self, value=self.saved.get('tomp3', True))
        self.compress = tk.BooleanVar(self, value=self.saved.get('compress', True))
        self.follow = tk.BooleanVar(self, value=self.saved.get('follow', False))
        self.dropaudio = tk.BooleanVar(self, value=True)

        self._build_drawers(master)
        self._build_header()
        self.pages = {'files': self._build_files(), 'songs': self._build_songs(),
                      'clean': self._build_clean()}
        self._build_rates()
        self._build_action()

        self.ready = True
        self.load_mapsets()
        for f in files:
            self.add(f)
        self.show_ffmpeg()
        self.show_ratemode()
        self.show_tab()
        self.register_drops(master)
        self.poll()
        self.bind('<Destroy>', lambda e: e.widget is self and self.after_cancel(self.polling), '+')
        self.follow_changed()

        if not core.FFMPEG:
            self.log('[!] ffmpeg was not found. Charts still convert, but the audio cannot be')
            self.log('[!] turned into mp3 or sped up, so rate difficulties would play at the')
            self.log('[!] original speed.')
            self.after(400, self.nag_ffmpeg)

    # ------------------------------------------------------------------ layout

    def _build_header(self):
        top = ui.box(self)
        top.grid(row=0, column=0, sticky='ew', pady=(0, 14))
        top.columnconfigure(1, weight=1)

        try:
            here = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
            with Image.open(os.path.join(here, 'favicon.ico')) as img:
                self.icon = ImageTk.PhotoImage(img.convert('RGBA').resize((28, 28), Image.LANCZOS), master=self._root())
        except OSError:
            self.icon = ''
        name = ui.box(top)
        name.grid(row=0, column=0)
        tk.Label(name, image=self.icon, bg=ui.BASE, bd=0).pack(side='left', padx=(0, 9))
        ui.label(name, 'malody2osu', ui.HEAD).pack(side='left')

        ui.Tabs(top, (('files', 'convert files'), ('songs', 'rate a beatmap'), ('clean', 'clean up')),
                self.tab, self.show_tab, height=40, font=ui.HEAD).grid(row=0, column=1)

        right = tk.Frame(top, bg=ui.BASE, width=150, height=36)
        right.grid(row=0, column=2, sticky='e')
        right.grid_propagate(False)
        right.columnconfigure(0, weight=1)
        self.ffwarn = ui.Button(right, 'No ffmpeg', self.settings.toggle, 'danger')
        self.ffwarn.grid(row=0, column=0, sticky='e', padx=(0, 6))
        ui.Button(right, icon=ui.I_GEAR, kind='quiet', command=self.settings.toggle).grid(row=0, column=1)

    def _build_drawers(self, root):
        self.settings = ui.Drawer(root, 'Settings', 400)
        body = self.settings.body
        head = lambda text, top=18: ui.label(body, text, ui.STRONG).pack(anchor='w', pady=(top, 6))
        note = lambda text: ui.label(body, text, ui.SMALL, ui.MUTED, justify='left',
                                     wraplength=350).pack(anchor='w', pady=(5, 0))

        def folder(value, hint, pick, **kw):
            row = ui.box(body)
            row.pack(fill='x')
            field = ui.Field(row, value, hint=hint, **kw)
            field.pack(side='left', fill='x', expand=True)
            ui.Button(row, icon=ui.I_FOLDER, command=pick).pack(side='left', padx=(6, 0))
            return field

        head('Audio and packing', 0)
        ui.Toggle(body, 'Convert audio to mp3', self.tomp3).pack(anchor='w', pady=(0, 4))
        ui.Toggle(body, 'Pack into .osz', self.compress).pack(anchor='w')

        head('Tags')
        self.tags = ui.Field(body, self.saved.get('tags', ''), hint='space separated')
        self.tags.pack(fill='x')
        note('Leave this empty and rated beatmaps keep the tags they have.')

        head('Output folder')
        self.outdir = folder(self.saved.get('outdir', ''), 'Next to the converted files', self.pick_outdir)

        head('osu! Songs folder')
        self.songsdir = folder(self.saved.get('songsdir') or core.find_songs(), 'Not found', self.pick_songs)
        self.songsdir.entry.bind('<Return>', lambda _: self.load_mapsets())

        head('ffmpeg')
        row = ui.box(body)
        row.pack(fill='x')
        ui.Button(row, 'Locate…', self.pick_ffmpeg).pack(side='right', padx=(10, 0), anchor='n')
        self.ffmpeg = ui.label(row, '', ui.SMALL, ui.MUTED, justify='left', wraplength=250)
        self.ffmpeg.pack(side='left', anchor='w')
        ui.label(body, f'Version {core.VERSION}, {core.DATE}', ui.SMALL, ui.MUTED).pack(side='bottom', anchor='w')

        self.logbook = ui.Drawer(root, 'Log', 620)
        self.output = tk.Text(self.logbook.body, wrap='word', state='disabled', font=('Consolas', -12), bd=0,
                              bg=ui.BASE, fg='#cbd8d5', padx=14, pady=12, highlightthickness=0,
                              selectbackground=ui.ACCENT, selectforeground=ui.INK, width=10, height=5)
        self.output.pack(fill='both', expand=True)
        self.output.tag_configure('bad', foreground=ui.WARN)
        root.bind('<Escape>', lambda _: (self.settings.hide(), self.logbook.hide()), '+')
        root.bind('<Button-1>', self._click_away, '+')

    def _click_away(self, event):
        for drawer in (self.settings, self.logbook):
            #Anything that opens a drawer sits in the header or the action bar, and answers
            #on release, so closing here on press would only open it again.
            if drawer.open and not str(event.widget).startswith(str(drawer)) \
                    and not isinstance(event.widget, ui.Button):
                drawer.hide()

    def _build_files(self):
        page = ui.Panel(self)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        top = ui.box(page)
        top.grid(row=0, column=0, sticky='ew', padx=18, pady=(16, 8))
        top.columnconfigure(0, weight=1)
        self.filecount = ui.label(top, 'Files', ui.HEAD)
        self.filecount.grid(row=0, column=0, sticky='w')
        ui.Button(top, 'Clear', self.clear_files, 'quiet').grid(row=0, column=1)
        ui.Button(top, 'Add folder', self.pick_folder, icon=ui.I_FOLDER).grid(row=0, column=2, padx=6)
        ui.Button(top, 'Add files', self.pick_files, icon=ui.I_ADD).grid(row=0, column=3)
        where = 'anywhere in this window' if DND_FILES else 'onto the program icon'
        self.files = ui.ListView(page, self._paint_file, row=52, on_remove=self.remove_file,
                                 empty=f'Drop .mc, .mcz, .zip or .osz files {where}.\n\n'
                                       'Malody charts become osu!mania mapsets. An .osz gets the rates you pick.')
        self.files.grid(row=1, column=0, sticky='nsew', padx=(12, 8), pady=(0, 12))
        return page

    def _build_songs(self):
        page = ui.box(self)
        page.columnconfigure(0, weight=6, uniform='half')
        page.columnconfigure(1, weight=5, uniform='half')
        page.rowconfigure(0, weight=1)

        #Details on the left and the carousel on the right, as in song select.
        left = ui.Panel(page)
        left.grid(row=0, column=1, sticky='nsew')
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)
        self.filter = ui.Field(left, hint='Search your mapsets', icon=ui.I_SEARCH, on_change=self.show_mapsets)
        self.filter.grid(row=0, column=0, sticky='ew', padx=(14, 6), pady=(14, 8))
        ui.Button(left, icon=ui.I_RELOAD, kind='quiet',
                  command=self.reload_songs).grid(row=0, column=1, padx=(0, 12), pady=(14, 8))
        self.mapsets = ui.ListView(left, self._paint_mapset, row=58, on_select=self.show_difficulties,
                                   backdrop=self._mapset_picture, step_out=True,
                                   empty='No mapsets here. Check the Songs folder in Settings.')
        self.mapsets.grid(row=1, column=0, columnspan=2, sticky='nsew', padx=(10, 8), pady=(0, 10))

        right = ui.Panel(page)
        right.grid(row=0, column=0, sticky='nsew', padx=(0, 12))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)
        self.hero = ui.Hero(right)
        self.hero.grid(row=0, column=0, sticky='ew')
        row = ui.box(right)
        row.grid(row=1, column=0, sticky='ew', padx=14, pady=8)
        row.columnconfigure(2, weight=1)
        ui.Button(row, "Get osu!'s selection", self.grab_selection).grid(row=0, column=0, padx=(0, 12))
        ui.Toggle(row, 'Follow osu!', self.follow, self.follow_changed).grid(row=0, column=1)
        self.nowplaying = ui.label(row, '', ui.SMALL, ui.MUTED)
        self.nowplaying.grid(row=0, column=2, sticky='w', padx=(8, 0))
        self.allbtn = ui.Button(row, 'All', lambda: self.diffs.select_all(), 'quiet')
        self.allbtn.grid(row=0, column=3)
        self.diffs = ui.ListView(right, self._paint_diff, row=42, multi=True, on_select=self.refresh_rates,
                                 empty='Pick a mapset to see its difficulties.')
        self.diffs.grid(row=2, column=0, sticky='nsew', padx=(10, 8), pady=(0, 10))
        return page

    def _build_clean(self):
        page = ui.Panel(self)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        top = ui.box(page)
        top.grid(row=0, column=0, sticky='ew', padx=18, pady=(16, 8))
        top.columnconfigure(0, weight=1)
        self.madetotal = ui.label(top, 'Rate difficulties', ui.HEAD)
        self.madetotal.grid(row=0, column=0, sticky='w')
        ui.label(top, 'Only what this program made is listed, never an original. Check the ones marked '
                      '"by name": they were recognised by name alone.', ui.SMALL, ui.MUTED
                 ).grid(row=1, column=0, columnspan=4, sticky='w', pady=(4, 0))
        ui.Button(top, 'Select all', lambda: self.made.select_all(), 'quiet').grid(row=0, column=1)
        ui.Button(top, 'Select none', lambda: self.made.select_all(False), 'quiet').grid(row=0, column=2, padx=6)
        self.scanbtn = ui.Button(top, 'Scan again', self.scan_generated, icon=ui.I_RELOAD)
        self.scanbtn.grid(row=0, column=3)

        self.made = ui.ListView(page, self._paint_made, row=52, multi=True, on_select=self.made_selected,
                                empty='No rate difficulties from this program in your Songs folder.')
        self.made.grid(row=1, column=0, sticky='nsew', padx=(12, 8))

        foot = ui.box(page)
        foot.grid(row=2, column=0, sticky='ew', padx=18, pady=(10, 16))
        foot.columnconfigure(1, weight=1)
        ui.Toggle(foot, 'Also delete audio nothing else uses', self.dropaudio,
                  self.made_selected).grid(row=0, column=0)
        self.madesize = ui.label(foot, '', ui.BODY, ui.MUTED)
        self.madesize.grid(row=0, column=1, sticky='e', padx=14)
        self.deletebtn = ui.Button(foot, 'Delete', self.delete_generated, 'danger', ui.I_TRASH, height=40)
        self.deletebtn.grid(row=0, column=2)
        self.deletebtn.set(enabled=False)
        return page

    def _build_rates(self):
        panel = self.ratepanel = ui.Panel(self)
        panel.grid(row=2, column=0, sticky='ew', pady=(12, 0))
        panel.columnconfigure(1, weight=1)
        self.ratemode = tk.StringVar(self, value='bpm' if self.saved.get('ratemode') == 'bpm' else 'speed')
        ui.Segmented(panel, (('speed', 'Speed'), ('bpm', 'BPM')), self.ratemode,
                     self.show_ratemode).grid(row=0, column=0, padx=(14, 16), pady=(14, 6))
        ui.Toggle(panel, 'Keep pitch', self.keeppitch).grid(row=0, column=2, padx=14, pady=(14, 6))

        tools = self.speedtools = ui.box(panel)
        for n, (text, low, high) in enumerate((('None', 1, 0), ('0.70–0.95', .70, .95), ('1.05–1.30', 1.05, 1.30))):
            ui.Button(tools, text, lambda a=low, b=high: self.strip.set(self.span(a, b)),
                      'quiet' if not n else 'soft').grid(row=0, column=n, padx=(0, 6))
        self.custom = ui.Field(tools, ', '.join(core.ratetag(r) for r in self.saved.get('custom', [])),
                               width=170, hint='Other rates: 2.5, 1.02', on_change=self.refresh_rates)
        self.custom.grid(row=0, column=3, padx=(8, 0))
        self.strip = ui.RateCells(panel, core.selectable_rates(), self.refresh_rates)
        self.strip.on_hover = self.hover_rate
        self.strip.selected = {r for r in self.saved.get('rates', []) if r in self.strip.rates}

        tools = self.bpmtools = ui.box(panel)
        self.bpm_range = tk.BooleanVar(self, value=self.saved.get('bpm_range', True))
        ui.Toggle(tools, 'Range', self.bpm_range, self.refresh_rates).grid(row=0, column=0, padx=(0, 10))
        for n, (name, word, start, high, step) in enumerate((('bpm_from', '', 160, 999, 5), ('bpm_to', 'to', 240, 999, 5),
                                                             ('bpm_step', 'every', 10, 100, 1))):
            if word:
                ui.label(tools, word, fg=ui.MUTED).grid(row=0, column=n * 2 + 1, padx=8)
            field = ui.Stepper(tools, self.saved.get(name, start), 1, high, step, self.refresh_rates)
            field.grid(row=0, column=n * 2 + 2)
            setattr(self, name, field)
        self.bpm_custom = ui.Field(tools, ', '.join(core.ratetag(b) for b in self.saved.get('bpm_custom', [])),
                                   width=170, hint='Other BPMs: 175, 222', on_change=self.refresh_rates)
        self.bpm_custom.grid(row=0, column=8, padx=(14, 0))
        self.lanes = ui.BpmCells(panel)
        self.lanes.on_hover = self.hover_rate

    def _build_action(self):
        bar = self.actionbar = ui.box(self)
        bar.grid(row=3, column=0, sticky='ew', pady=(14, 0))
        bar.columnconfigure(0, weight=1)
        self.detailtext = ''
        bar.bind('<Configure>', lambda _: self.fit_detail())
        words = ui.box(bar)
        words.grid(row=0, column=0, sticky='ew')
        self.headline = ui.label(words, '', ui.HEAD)
        self.headline.pack(anchor='w')
        self.detail = ui.label(words, '', ui.SMALL, ui.MUTED)
        self.detail.pack(anchor='w', pady=(2, 0))
        self.openbtn = ui.Button(bar, 'Open folder', self.open_created, kind='blue', icon=ui.I_FOLDER, height=50)
        self.openbtn.grid(row=0, column=1, padx=(10, 0))
        ui.Button(bar, 'Log', self.logbook.toggle, 'quiet', ui.I_LOG, height=50).grid(row=0, column=2, padx=8)
        self.button = ui.Button(bar, 'Convert', self.start, 'primary', height=50, width=260, font=ui.HEAD)
        self.button.grid(row=0, column=3)
        self.progress = Progress(bar)
        self.progress.grid(row=1, column=0, columnspan=4, sticky='ew', pady=(10, 0))

    # ------------------------------------------------------------------ what shows

    def show_tab(self):
        tab = self.tab.get()
        for name, page in self.pages.items():
            if name == tab:
                page.grid(row=1, column=0, sticky='nsew')
            else:
                page.grid_remove()
        for part in (self.ratepanel, self.actionbar):
            part.grid_remove() if tab == 'clean' else part.grid()
        if tab == 'clean' and not self.scanned:
            self.scan_generated()
        self.refresh_rates()

    def show_ratemode(self):
        bpm = self.ratemode.get() == 'bpm'
        for tools, bars, on in ((self.speedtools, self.strip, not bpm), (self.bpmtools, self.lanes, bpm)):
            if on:
                tools.grid(row=0, column=1, sticky='w', pady=(14, 6))
                bars.grid(row=1, column=0, columnspan=3, sticky='ew', padx=14, pady=(0, 8))
            else:
                tools.grid_remove()
                bars.grid_remove()
        self.refresh_rates()

    def say(self, headline, detail='', fg=ui.TEXT):
        self.headline.configure(text=headline, fg=fg)
        self.detailtext = detail
        self.fit_detail()

    def fit_detail(self):
        #Whatever the buttons leave free; not known until the window is first laid out.
        room = max(200, self.actionbar.winfo_width() - 480)
        self.detail.configure(text=ui.fit(self, self.detailtext, ui.SMALL, room))

    def notice(self, headline, detail=''):
        self.say(headline, detail, ui.WARN)

    def running(self):
        return bool(self.worker and self.worker.is_alive())

    # ------------------------------------------------------------------ rows

    def _paint_file(self, cv, path, x, y, w, h, on):
        folder, name = os.path.split(path)
        kind = os.path.splitext(name)[1].lower()
        mid = y + h / 2
        ui.plate(cv, x, y + 16, 44, h - 32, 10, ui.DEEP)
        cv.create_text(x + 22, mid, text=kind, font=ui.TINY, fill=ui.PINK if kind == '.osz' else ui.TEXT)
        cv.create_text(x + 56, mid - 8, text=ui.fit(cv, name, ui.STRONG, w - 60), font=ui.STRONG,
                       fill=ui.TEXT, anchor='w')
        cv.create_text(x + 56, mid + 9, text=ui.fit(cv, folder, ui.SMALL, w - 60), font=ui.SMALL,
                       fill=ui.MUTED, anchor='w')

    def _paint_mapset(self, cv, name, x, y, w, h, on):
        title, artist = mapset_words(name)
        mid = y + h / 2
        cv.create_text(x, mid - 9 if artist else mid, text=ui.fit(cv, title, ui.HEAD, w), font=ui.HEAD,
                       fill=ui.TEXT, anchor='w')
        cv.create_text(x - 3, mid + 12, text=ui.fit(cv, artist, ui.SMALL, w), font=ui.SMALL,
                       fill=ui.TEXT, anchor='w')

    def _mapset_picture(self, cv, name, x, y, w, h):
        """The beatmap's own background across its row, darkest under the words."""
        if name not in self.thumbs:
            self.art.ask('thumb', name, os.path.join(self.songsdir.get().strip(), name))
        art = self.thumbs.get(name)
        if not art:
            return False
        img, faces = art
        if (w, h) not in faces:
            if len(faces) > 2:
                faces.clear()
            face = ImageOps.fit(img, (w, h), Image.BILINEAR)
            shade = Image.linear_gradient('L').rotate(90).resize((w, h)).point(lambda v: 70 + v * 160 // 255)
            face.paste(Image.new('RGB', (w, h), ui.LIST), mask=shade)
            face.putalpha(ui.slant_mask(w, h, 6))
            faces[w, h] = ImageTk.PhotoImage(face, master=self._root())
        cv.create_image(x, y, image=faces[w, h], anchor='nw')
        return True

    def _paint_diff(self, cv, path, x, y, w, h, on):
        info = self.info(path)
        mid, right = y + h // 2, x + w
        known = self.analyst.get(path, 'overview')
        if known:
            fill, fg = ui.star_colours(known['stars'])
            right -= ui.badge(cv, right, mid, f'★ {known["stars"]:.2f}', fg, fill) + 6
        for text, fg in (('made here' if info['made'] else '', ui.PINK),
                         (f'{info["bpm"]:.4g} bpm' if info['bpm'] else '', ui.MUTED), (info['kind'], ui.TEXT)):
            if text:
                right -= ui.badge(cv, right, mid, text, fg) + 6
        cv.create_text(x, mid, text=ui.fit(cv, info['version'], ui.BODY, right - x - 8), font=ui.BODY,
                       fill=ui.TEXT, anchor='w')

    def _paint_made(self, cv, g, x, y, w, h, on):
        mid, right = y + h // 2, x + w
        cv.create_text(right, mid, text=core.human(g.size), font=ui.NUM, fill=ui.MUTED, anchor='e')
        right -= 76
        if g.rate:
            right -= ui.badge(cv, right, mid, f'{g.rate:.4g}x', ui.SLOW if g.rate < 1 else ui.FAST) + 6
        if not g.marked:
            right -= ui.badge(cv, right, mid, 'by name', ui.WARN) + 6
        title, artist = mapset_words(g.mapset)
        cv.create_text(x, mid - 9, text=ui.fit(cv, g.version, ui.STRONG, right - x - 8), font=ui.STRONG,
                       fill=ui.TEXT, anchor='w')
        cv.create_text(x, mid + 9, text=ui.fit(cv, f'{artist} - {title}' if artist else title, ui.SMALL, right - x - 8),
                       font=ui.SMALL, fill=ui.MUTED, anchor='w')

    # ------------------------------------------------------ cleaning up

    def scan_generated(self):
        if self.running():
            return
        self.scanned = True
        self.scanbtn.set(enabled=False)
        self.made.set_items([])
        self.made_selected()
        self.madetotal.configure(text='Looking through your Songs folder…')
        songs = self.songsdir.get().strip()

        def work():
            found, waste = [], 0
            try:
                found = core.find_generated(songs, log=self.log)
                waste = sum(core.audio_waste(found).values()) if found else 0
            except Exception as e:
                self.log(f'[X] The Songs folder could not be scanned ({e}).')
            self.messages.put(('scanned', (found, waste)))
        threading.Thread(target=work, daemon=True).start()

    def show_generated(self, found, waste):
        self.generated = found
        self.made.set_items(found)
        self.scanbtn.set(enabled=True)
        total = sum(g.size for g in found) + waste
        self.madetotal.configure(text=f'{plural(len(found), "rate difficulty", "rate difficulties")}, '
                                      f'{core.human(total)} with audio' if found else 'Nothing to clean up')
        self.made_selected()

    def picked_generated(self):
        return [self.generated[n] for n in self.made.curselection()]

    def made_selected(self):
        picked = self.picked_generated()
        waste = core.audio_waste(picked) if picked and self.dropaudio.get() else {}
        size = sum(g.size for g in picked) + sum(waste.values())
        self.madesize.configure(text=f'Frees {core.human(size)}' if picked else '')
        self.deletebtn.set(text=f'Delete {len(picked)}' if picked else 'Delete', enabled=bool(picked))

    def delete_generated(self):
        picked = self.picked_generated()
        if not picked:
            return
        audio = self.dropaudio.get()
        waste = core.audio_waste(picked) if audio else {}
        size = sum(g.size for g in picked) + sum(waste.values())
        unstamped = [g for g in picked if not g.marked]

        text = (f'This permanently removes {plural(len(picked), "difficulty", "difficulties")}'
                + (f' and {plural(len(waste), "audio file")}' if waste else '')
                + f', freeing {core.human(size)}. Original difficulties are not touched.')
        if unstamped:
            text += (f'\n\nRecognised by name alone, so make sure they are not originals:\n  '
                     + '\n  '.join(f'{g.mapset} [{g.version}]' for g in unstamped[:6])
                     + (f'\n  and {len(unstamped) - 6} more' if len(unstamped) > 6 else ''))

        def go():
            core.delete_generated(picked, log=self.log, audio=audio)
            self.refresh_difficulties()
            self.scan_generated()
        ui.Ask(self.winfo_toplevel(), f'Delete {plural(len(picked), "difficulty", "difficulties")}?', text,
               [('Keep them', 'soft', None), (f'Delete {len(picked)}', 'danger', go)])

    # ------------------------------------------------- what osu! has selected

    def grab_selection(self, quiet=False):
        """Select whatever difficulty osu! is sitting on right now."""
        with self.osulock:
            found = self.osu.selection()
        if not found:
            if not quiet:
                self.notice('Could not read a beatmap from osu!', 'Start osu!, open song select and try again.')
            return False
        return self.pick_beatmap(found, quiet)

    def pick_beatmap(self, found, quiet=True):
        folder, wanted = found.get('folder'), found.get('file')
        if folder not in self.allmapsets:
            self.load_mapsets()
        if folder not in self.shown:
            #It is filtered out of the list, so drop the filter rather than fail silently.
            self.filter.set('')
        if folder not in self.shown:
            if not quiet:
                self.notice('That beatmap is not in your Songs folder',
                            f'osu! has "{folder}" selected. Check the Songs folder in Settings.')
            return False

        n = self.shown.index(folder)
        self.mapsets.selection_clear()
        self.mapsets.selection_set(n)
        self.mapsets.see(n)
        self.show_difficulties()

        for i, path in enumerate(self.diffpaths):
            if os.path.basename(path) == wanted:
                self.diffs.selection_clear()
                self.diffs.selection_set(i)
                self.diffs.see(i)
                self.refresh_rates()
                return True
        if not quiet:
            self.notice('Difficulty not found', f'The mapset is here, but "{wanted}" is not in it.')
        return False

    def follow_changed(self):
        self.nowplaying.configure(text='')
        self.lastseen = None
        if not self.follow.get():
            self.following.clear()
            return
        self.following.set()
        if self.watcher is None:
            self.watcher = threading.Thread(target=self._watch, daemon=True)
            self.watcher.start()

    def _watch(self):
        #Finding osu! means asking Windows for its processes and searching its memory,
        #which is far too slow to do where the window is drawn.
        while True:
            self.following.wait()
            try:
                with self.osulock:
                    found = self.osu.selection()
            except Exception:
                found = None
            self.messages.put(('osu', found))
            time.sleep(.7)

    def osu_seen(self, found):
        if not self.follow.get():
            return
        self.nowplaying.configure(text='' if found else 'Waiting for osu!')
        current = (found or {}).get('file')
        if current and current != self.lastseen:
            self.lastseen = current
            self.pick_beatmap(found)

    # ------------------------------------------------------------------- songs

    def info(self, path):
        """What a difficulty holds, remembered so drawing its row stays quick."""
        if path not in self.infocache:
            try:
                self.infocache[path] = core.osu_info(path)
            except OSError:
                self.infocache[path] = {'title': '', 'artist': '', 'creator': '', 'kind': '', 'bpm': None,
                                        'length': None, 'made': False, 'version': os.path.basename(path)}
        return self.infocache[path]

    def pick_songs(self):
        folder = filedialog.askdirectory(title='Where is your osu! Songs folder?')
        if folder:
            self.songsdir.set(folder)
            self.scanned = False
            self.load_mapsets()

    def reload_songs(self):
        """Read the Songs folder again without losing the place in it.

        Follow osu! only acts when osu!'s choice changes, so its difficulty has to be
        picked again here."""
        self.load_mapsets()
        if not (self.follow.get() and self.grab_selection(quiet=True)):
            self.refresh_difficulties()

    def refresh_difficulties(self):
        """List the current mapset's difficulties again, keeping the picked ones picked."""
        picked = {self.diffpaths[n] for n in self.diffs.curselection()}
        self.infocache.clear()      #a difficulty may have been edited since
        self.analyst.forget()
        self.show_difficulties()
        for i, path in enumerate(self.diffpaths):
            if path in picked:
                self.diffs.selection_set(i)
        self.refresh_rates()

    def load_mapsets(self):
        folder = self.songsdir.get().strip()
        self.allmapsets = []
        self.infocache.clear()
        self.analyst.forget()
        self.thumbs.clear()
        self.art.forget()
        if os.path.isdir(folder):
            try:
                self.allmapsets = sorted((e.name for e in os.scandir(folder) if e.is_dir()), key=str.lower)
            except OSError as e:
                self.log(f'[!] Could not read the Songs folder ({e}).')
        elif folder:
            self.log(f'[!] {folder} is not a folder.')
        self.show_mapsets()

    def show_mapsets(self):
        words = self.filter.get().lower().split()
        self.shown = [m for m in self.allmapsets if all(word in m.lower() for word in words)]
        self.mapsets.set_items(self.shown)
        self.mapsets.empty = ('Nothing matches that search.' if words and self.allmapsets else
                              'No mapsets here. Check the Songs folder in Settings.')
        if self.current in self.shown:
            n = self.shown.index(self.current)
            self.mapsets.selection_set(n)
            self.mapsets.see(n)

    def show_difficulties(self):
        picked = self.mapsets.curselection()
        self.current = self.shown[picked[0]] if picked else self.current
        self.diffpaths = []
        if self.current:
            folder = os.path.join(self.songsdir.get().strip(), self.current)
            self.diffpaths = sorted(core.files_in(folder, '*.osu'), key=str.lower)
        self.diffs.set_items(self.diffpaths)
        if len(self.diffpaths) == 1:
            self.diffs.selection_set(0)
        self.refresh_rates()

    def show_hero(self, picked):
        path = picked[0] if picked else self.diffpaths[0] if self.diffpaths else None
        if path is None:
            self.hero.show('No beatmap picked', 'Choose one on the right, or let osu! choose with Follow osu!', [])
            self.artpath = None
            self.hero.picture(None)
            return
        info = self.info(path)
        title, artist = mapset_words(self.current or '')
        by = f', mapped by {info["creator"]}' if info['creator'] else ''
        tags = []
        if len(picked) == 1:
            tags = [info['version'], info['kind'],
                    f'{info["bpm"]:.4g} bpm' if info['bpm'] else '']
            if info['length']:
                seconds = int(info['length'] // 1000)
                tags.append(f'{seconds // 60}:{seconds % 60:02d}')
        elif picked:
            tags = [f'{len(picked)} difficulties']
        self.hero.show(info['title'] or title, (info['artist'] or artist) + by, [t for t in tags if t])
        if path != self.artpath:
            self.artpath = path
            self.art.ask('hero', path, path)

    def show_art(self, kind, key, img):
        if kind == 'hero':
            if key == self.artpath:
                self.hero.picture(img)
            return
        self.thumbs[key] = img and (img, {})      #the picture, and it cut to each row size
        self.mapsets.refresh()

    # ---------------------------------------------------------------- analysis

    def look(self, picked, opts):
        """Have the picked difficulty worked out, and what is known of it shown."""
        if self.tab.get() != 'songs':
            self.strip.stars = {}
            self.strip.draw()
            self.analyst.look(None)
            return
        path = picked[0] if picked else self.diffpaths[0] if self.diffpaths else None
        base = self.info(path)['bpm'] if path else None
        chosen = [b / base for b in opts.bpms if base] if opts.bpms else [r for r in opts.rates if r != 1.0]
        shown = chosen if self.ratemode.get() == 'bpm' else chosen + self.strip.rates
        self.analyst.look(path, dict.fromkeys(shown if picked else ()),
                          [self.hovered] if self.hovered and picked else [], self.diffpaths)
        self.show_known()

    def show_known(self):
        path = self.artpath
        stars = self.analyst.get(path, 'stars') or {} if self.diffs.curselection() else {}
        about = self.analyst.get(path, 'overview')
        if about:
            stars = {**stars, 1.0: about['stars']}
        for cells in (self.strip, self.lanes):
            if cells.stars != stars:
                cells.stars = stars
                cells.draw()
        if not about or len(self.diffs.curselection()) > 1:
            self.hero.analysis()
        else:
            made = self.analyst.get(path, 'patterns') or {'clusters': []}
            words = [f'{c["name"]} {c["bpm"]}' for c in made['clusters'][:2]]
            words += [f'{about["nps"]:.1f} notes/s', f'{about["ln"]:.0%} LN']
            self.hero.analysis(about['stars'], dan_words(self.analyst.get(path, 'dan', 1.0)),
                               ' · '.join(words), about['density'])
        self.show_hover()

    def hover_rate(self, rate):
        self.hovered = rate
        picked = [self.diffpaths[n] for n in self.diffs.curselection()]
        if self.tab.get() == 'songs' and picked:
            self.look(picked, self.options())

    def show_hover(self):
        """The rate under the mouse takes the summary's second line for as long as it is there."""
        stars = self.analyst.get(self.artpath, 'stars', self.hovered) if self.hovered else None
        if stars is None or self.tab.get() != 'songs' or self.running():
            self.fit_detail()
            return
        dan = self.analyst.get(self.artpath, 'dan', self.hovered)
        words = [f'{self.hovered:.4g}x', f'★{stars:.2f}', dan_words(dan)]
        self.detail.configure(text='   '.join(w for w in words if w))

    # ------------------------------------------------------------------- files

    def add(self, path):
        if os.path.splitext(path)[1].lower() not in ('.mc', '.mcz', '.zip', '.osz') or path in self.files.items:
            return False
        self.files.items.append(path)
        self.files_changed()
        return True

    def files_changed(self):
        count = len(self.files.items)
        self.filecount.configure(text=plural(count, 'file') if count else 'Files')
        self.files.refresh()
        self.refresh_rates()

    def remove_file(self, n):
        items = self.files.get_items()
        items.pop(n)
        self.files.set_items(items)
        self.files_changed()

    def clear_files(self):
        self.files.set_items([])
        self.files_changed()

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
            for f in sorted(core.walk(path)) if os.path.isdir(path) else [path]:
                added += self.add(f)
        self.tab.set('files')
        self.show_tab()
        if not added:
            self.notice('Nothing new to convert in that', 'This program takes .mc, .mcz, .zip and .osz files.')

    def pick_files(self):
        for f in filedialog.askopenfilenames(
                title='Add Malody charts or osu! mapsets',
                filetypes=[('Malody charts / osu! mapsets', '*.mc *.mcz *.zip *.osz'),
                           ('All files', '*.*')]):
            self.add(f)

    def pick_folder(self):
        folder = filedialog.askdirectory(title='Add every chart in a folder')
        if folder and not sum([self.add(f) for f in sorted(core.walk(folder))]):
            self.notice('Nothing new to convert in that folder',
                        'This program takes .mc, .mcz, .zip and .osz files.')

    def nag_ffmpeg(self):
        """Say it once, plainly, the first time someone opens this without ffmpeg."""
        import webbrowser
        ui.Ask(self.winfo_toplevel(), 'ffmpeg is missing',
               'Without it the audio cannot be sped up, so every rate difficulty would play against the '
               'original song. Charts still convert.\n\n'
               'Put ffmpeg.exe in the same folder as this program, or point at one you already have.',
               [('Not now', 'quiet', None),
                ('Open download page', 'soft', lambda: webbrowser.open('https://www.gyan.dev/ffmpeg/builds/')),
                ('Locate ffmpeg.exe…', 'primary', self.pick_ffmpeg)])

    def show_ffmpeg(self):
        if core.FFMPEG:
            self.ffmpeg.configure(text=core.FFMPEG, fg=ui.MUTED)
            self.ffwarn.grid_remove()
        else:
            self.ffmpeg.configure(text='Not found. Rate difficulties will play the original, unsped audio.',
                                  fg=ui.WARN)
            self.ffwarn.grid()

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
            self.outdir.set(folder)

    # ------------------------------------------------------------------- rates

    @staticmethod
    def span(low, high):
        return [r for r in core.selectable_rates() if low - 1e-9 <= r <= high + 1e-9]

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

    def refresh_rates(self, *_):
        """Bring the pictures and the summary in line with what is picked."""
        if not self.ready:
            return
        songs = self.tab.get() == 'songs'
        picked = [self.diffpaths[n] for n in self.diffs.curselection()]
        self.show_hero(picked)
        opts = self.options()
        self.look(picked, opts)
        base = self.info(picked[0])['bpm'] if songs and picked else None
        if self.ratemode.get() == 'bpm':
            self.lanes.show(opts.bpms, base)
        if self.running():
            return
        self.openbtn.grid_remove()

        if not opts.wants_more():
            what = 'BPM' if self.ratemode.get() == 'bpm' else 'speed'
            if songs:
                self.say(f'Pick a {what}', 'Every one you pick becomes a new difficulty next to the original.')
            elif self.files.items:
                self.say(plural(len(self.files.items), 'file'), 'Original speed only.')
            else:
                self.say('Add some files', 'Or pick a beatmap you already have under Rate a beatmap.')
            return

        names = [f'{core.ratetag(b)} bpm' for b in opts.bpms] or \
                [f'{core.ratetag(r)}x' for r in opts.rates if r != 1.0]
        detail = ', '.join(names)
        if self.ratemode.get() == 'bpm' and self.chosen_bpms()[1]:
            detail = f'The range stops after {self.MAX_BPMS}; use bigger steps to reach the end. ' + detail
        if not songs:
            if self.files.items:
                self.say(plural(len(self.files.items), 'file'), f'Each chart also at {detail}')
            else:
                self.say('Add some files', f'Each chart will also be made at {detail}')
            return
        if not picked:
            self.say('Pick a difficulty', detail)
            return
        count = sum(t[0] != 1.0 for path in picked for t in opts.targets(self.info(path)['bpm']))
        if len(picked) > 1 and opts.bpms and len({self.info(p)['bpm'] for p in picked}) > 1:
            detail = f'Speeds shown for [{self.info(picked[0])["version"]}]; the others get their own. ' + detail
        self.say(f'{plural(count, "new difficulty", "new difficulties")}', detail)

    # --------------------------------------------------------------------- run

    def log(self, message):
        self.messages.put(message)

    def poll(self):
        news = False
        while True:
            try:
                item = self.messages.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, tuple):
                kind, payload = item
                if kind == 'progress':
                    done, total = payload
                    self.progress.set(done / total if total else 0)
                elif kind == 'done':
                    self.finish(payload)
                elif kind == 'art':
                    self.show_art(*payload)
                elif kind == 'known':
                    news = news or payload[1] == self.artpath or payload[1] in self.diffpaths
                    if payload[0] == 'broken':
                        self.log(f'[!] Difficulty analysis is not available ({payload[2]}).')
                elif kind == 'osu':
                    self.osu_seen(payload)
                elif kind == 'scanned':
                    self.show_generated(*payload)
                continue
            bad = item.lstrip().startswith(('[!]', '[X]'))
            self.warnings += bad
            self.output.configure(state='normal')
            self.output.insert('end', item + '\n', 'bad' if bad else ())
            self.output.see('end')
            self.output.configure(state='disabled')
            if self.running() and item.strip():
                self.say('Converting', re.sub(r'^\[.\] |^\(i\) ', '', item.strip()))
        if news:
            self.show_known()
            self.diffs.refresh()
        self.polling = self.after(50, self.poll)

    def remember(self):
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
                       'follow': self.follow.get(),
                       'tab': self.tab.get()})

    def start(self):
        if self.running():
            self.stop.set()
            self.button.set(text='Stopping…', enabled=False)
            return

        ratemode = self.tab.get() == 'songs'
        opts = self.options()
        if ratemode:
            inputs = [self.diffpaths[n] for n in self.diffs.curselection()]
            if not inputs:
                self.notice('Pick a difficulty first', 'Tick the ones you want in the list on the left.')
                return
            if not opts.wants_more():
                self.notice(f'Pick a {"BPM" if self.ratemode.get() == "bpm" else "speed"} first',
                            'The original is already in your Songs folder, so there is nothing to make yet.')
                return
        else:
            inputs = self.files.get_items()
            if not inputs:
                self.notice('Add some files first', 'Drop .mc, .mcz, .zip or .osz files here.')
                return

        opts.keeppitch = self.keeppitch.get()
        opts.tomp3 = self.tomp3.get()
        opts.compress = self.compress.get()
        opts.tags = self.tags.get().strip()
        outdir = self.outdir.get().strip() or None
        self.remember()

        self.output.configure(state='normal')
        self.output.delete('1.0', 'end')
        self.output.configure(state='disabled')
        self.warnings = 0
        self.progress.set(0)
        self.stop.clear()
        self.openbtn.grid_remove()
        self.button.set(text='Stop', kind='soft')
        self.say('Converting')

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
        self.worker = None
        self.button.set(text='Convert', kind='primary', enabled=True)
        self.progress.set(None)
        self.created = created
        if self.tab.get() == 'songs':
            self.refresh_difficulties()
        for f in created:
            self.log(f'  * {f}')
        warned = f'{plural(self.warnings, "warning")} in the log. ' if self.warnings else ''
        if not created:
            self.notice('Stopped' if self.stop.is_set() else 'Nothing was created',
                        warned or 'The log says why.')
            return
        songs = all(f.lower().endswith('.osu') for f in created) and \
            os.path.dirname(created[0]).startswith(self.songsdir.get().strip() or '?')
        self.say(('Stopped. ' if self.stop.is_set() else '') + f'Created {plural(len(created), "file")}',
                 warned + ('Press F5 in osu! song select to see the new difficulties.' if songs else
                           ', '.join(os.path.basename(f) for f in created)),
                 ui.WARN if warned else ui.SLOW)
        self.openbtn.grid()

    def open_created(self):
        if self.created:
            try:
                subprocess.Popen(['explorer', os.path.dirname(self.created[0])])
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
    root.withdraw()
    root.title(f'malody2osu {core.VERSION}')
    tall = min(820, root.winfo_screenheight() - 90)
    root.geometry(f'1120x{tall}+{(root.winfo_screenwidth() - 1120) // 2}+{(root.winfo_screenheight() - tall) // 3}')
    root.minsize(1000, 690)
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
    app = App(root, files=sys.argv[1:])

    def close():
        app.remember()
        root.destroy()
    root.protocol('WM_DELETE_WINDOW', close)
    ui.dark_title_bar(root)
    root.deiconify()
    root.mainloop()


if __name__ == '__main__':
    main()
