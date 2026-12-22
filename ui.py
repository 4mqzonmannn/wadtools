"""The look of the window, after osu!lazer and osu-trainer.

Colours are lazer's own purple overlay scheme (OverlayColourProvider, hue 255) and its
mod colours: green for slowing down as Half Time has it, red for speeding up as Double
Time does. The slant on panels is lazer's too, the triangles on buttons and the pink
outlined switches are what osu-trainer uses. ppy/osu's code is MIT licensed; neither its
logo nor its typeface, which are not, are used here.

Tk can do none of this itself, so everything is painted on canvases, with Pillow drawing
the slanted, rounded and triangled parts large and shrinking them to keep them smooth."""

import colorsys
import ctypes
import random
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageTk


def scheme(saturation, lightness, hue=255):
    """lazer's OverlayColourProvider.getColour."""
    return '#%02x%02x%02x' % tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue / 360, lightness, saturation))


BASE = scheme(.1, .1)           #Background6
SURFACE = scheme(.2, .15)       #Dark5
DEEP = scheme(.2, .1)           #Dark6, for boxes to type in
RAISED = scheme(.2, .25)        #Dark3
HOVER = scheme(.2, .35)         #Dark1
LIST = scheme(.2, .2)           #Dark4
LINE = scheme(.2, .3)           #Dark2
TEXT = '#ffffff'
MUTED = scheme(.4, .75)         #Light2
INK = scheme(.2, .1)
PURPLE = scheme(.6, .5)         #Colour3, what lazer's buttons are
ACCENT = scheme(1, .7)          #Highlight1
PINK = '#ff66ab'
PINK_BUTTON = '#c72f7c'
BLUE_BUTTON = '#3d7aa8'
SLOW = '#b3ff66'                #difficulty reduction
FAST = '#ff6666'                #difficulty increase
WARN = '#ffcc22'
DANGER = '#c9303f'
BAND = DEEP
SHEAR = .2

DISPLAY = ('Segoe UI', -22, 'bold')
HEAD = ('Segoe UI Semibold', -16)
STRONG = ('Segoe UI Semibold', -13)
BODY = ('Segoe UI', -13)
SMALL = ('Segoe UI', -12)
NUM = ('Segoe UI Semibold', -13)
TINY = ('Segoe UI Semibold', -11)
ICON = ('Segoe MDL2 Assets', -14)

I_ADD, I_CLOSE, I_SEARCH, I_RELOAD = '\ue710', '\ue711', '\ue721', '\ue72c'
I_GEAR, I_CHECK, I_FOLDER, I_LOG = '\ue713', '\ue73e', '\ue838', '\ue8fd'
I_TRASH, I_FILES = '\ue74d', '\ue8a5'


def _motion_allowed():
    """Windows' own "show animations" setting."""
    try:
        on = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
        return bool(on.value)
    except Exception:
        return True


MOTION = _motion_allowed()


# ------------------------------------------------------------------ drawing

def mix(a, b, t):
    pair = [[int(c[n:n + 2], 16) for n in (1, 3, 5)] for c in (a, b)]
    return '#%02x%02x%02x' % tuple(round(x + (y - x) * t) for x, y in zip(*pair))


def _store(widget, name):
    """A cache on the root window: pictures and fonts belong to one Tk and die with it."""
    return widget._root().__dict__.setdefault(name, {})


def _corners(widget, r, fill, outline):
    cache = _store(widget, '_ui_corners')
    key = (r, fill, outline)
    if key not in cache:
        scale = 8
        size = 2 * r * scale
        img = Image.new('RGBA', (size, size), (outline or fill) + '00')
        pen = ImageDraw.Draw(img)
        pen.ellipse((0, 0, size - 1, size - 1), fill=outline or fill)
        if outline:
            pen.ellipse((scale, scale, size - 1 - scale, size - 1 - scale), fill=fill)
        img = img.reduce(scale)
        cache[key] = [ImageTk.PhotoImage(img.crop(box), master=widget._root()) for box in
                      ((0, 0, r, r), (r, 0, 2 * r, r), (0, r, r, 2 * r), (r, r, 2 * r, 2 * r))]
    return cache[key]


def plate(cv, x, y, w, h, r, fill, outline=None, tag='plate'):
    """A rounded rectangle on a canvas."""
    x, y, w, h = int(x), int(y), int(w), int(h)
    if w <= 0 or h <= 0:
        return
    r = max(0, min(int(r), w // 2, h // 2))
    box = lambda x1, y1, x2, y2, c: cv.create_rectangle(x1, y1, x2, y2, fill=c, width=0, tags=tag)
    box(x + r, y, x + w - r, y + h, fill)
    if r:
        box(x, y + r, x + r, y + h - r, fill)
        box(x + w - r, y + r, x + w, y + h - r, fill)
    if outline:
        box(x + r, y, x + w - r, y + 1, outline)
        box(x + r, y + h - 1, x + w - r, y + h, outline)
        box(x, y + r, x + 1, y + h - r, outline)
        box(x + w - 1, y + r, x + w, y + h - r, outline)
    if r:
        a, b, c, d = _corners(cv, r, fill, outline)
        for img, cx, cy in ((a, x, y), (b, x + w - r, y), (c, x, y + h - r), (d, x + w - r, y + h - r)):
            cv.create_image(cx, cy, image=img, anchor='nw', tags=tag)


def _remember(widget, name, key, make, most=500):
    """`make()` as a Tk picture, kept for next time. Resizing asks for endless new sizes,
    so the shelf is emptied when it fills up."""
    cache = _store(widget, name)
    if key not in cache:
        if len(cache) >= most:
            cache.clear()
        cache[key] = ImageTk.PhotoImage(make(), master=widget._root())
    return cache[key]


def slant_mask(w, h, r, inset=0):
    """A rounded box leaning the way lazer's panels do."""
    scale = 4
    lean = round(h * SHEAR)
    mask = Image.new('L', (w * scale, h * scale), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (inset * scale, inset * scale, (w - lean - inset) * scale - 1, (h - inset) * scale - 1),
        max(1, r - inset) * scale, fill=255)
    mask = mask.transform(mask.size, Image.AFFINE, (1, SHEAR, -lean * scale, 0, 1, 0), Image.BILINEAR)
    return mask.reduce(scale)


def slant(cv, x, y, w, h, fill=None, outline=None, r=6, thick=2, tag='plate'):
    """A leaning panel: filled, outlined, or both."""
    w, h = int(w), int(h)
    if w < 12 or h < 6:
        return

    def make():
        whole = slant_mask(w, h, r)
        if not outline:
            img = Image.new('RGBA', (w, h), fill)
            img.putalpha(whole)
            return img
        inner = slant_mask(w, h, r, thick)
        img = Image.new('RGBA', (w, h), outline)
        if fill:
            img.paste(Image.new('RGBA', (w, h), fill), mask=inner)
            img.putalpha(whole)
        else:
            img.putalpha(ImageChops.subtract(whole, inner))
        return img
    key = (w, h, fill, outline, r, thick)
    #The canvas only borrows a picture, so it has to be held on to as long as it shows.
    img = _remember(cv, '_ui_slants', key, make)
    cv.__dict__.setdefault('_held', {})[key] = img
    if len(cv._held) > 400:
        cv._held = {key: img}
    cv.create_image(int(x), int(y), image=img, anchor='nw', tags=tag)


def triangles(w, h, colour, r=5):
    """A button face covered in osu!'s drifting triangles."""
    scale = 2
    img = Image.new('RGB', (w * scale, h * scale), colour)
    pen = ImageDraw.Draw(img)
    dice = random.Random(w * 31 + h)
    for _ in range(max(8, w * h // 420)):
        side = dice.uniform(.45, 1.25) * min(h, 64) * scale
        x, y = dice.uniform(-side / 2, w * scale), dice.uniform(-side * .3, h * scale)
        shade = dice.uniform(-.24, .2)
        pen.polygon(((x, y + side * .866), (x + side, y + side * .866), (x + side / 2, y)),
                    fill=mix(colour, '#ffffff' if shade > 0 else '#000000', abs(shade)))
    return rounded(img.reduce(scale), r)


def rounded(img, r):
    """The picture with its corners cut round."""
    scale = 4
    mask = Image.new('L', (img.width * scale, img.height * scale), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), r * scale, fill=255)
    img = img.convert('RGB')
    img.putalpha(mask.reduce(scale))
    return img


def measure(widget, text, font):
    cache = _store(widget, '_ui_fonts')
    if font not in cache:
        cache[font] = tkfont.Font(root=widget._root(), font=font)
    return cache[font].measure(text)


def fit(widget, text, font, width):
    """`text`, ending in an ellipsis if it is wider than `width`."""
    if width <= 0:
        return ''
    if measure(widget, text, font) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if measure(widget, text[:mid].rstrip() + '…', font) <= width:
            low = mid
        else:
            high = mid - 1
    return text[:low].rstrip() + '…'


def bg_of(master):
    return getattr(master, 'fill', None) or master.cget('bg')


def tween(widget, key, start, end, step, ms=130):
    """Run `step(value)` from start to end, replacing whatever `key` was still doing."""
    running = widget.__dict__.get('_tweens')
    if running is None:
        running = widget._tweens = {}
        #A widget can go away halfway through, and Tk would still ring its timers.
        widget.bind('<Destroy>', lambda _: [widget.after_cancel(t) for t in running.values() if t], '+')
    if running.get(key):
        widget.after_cancel(running.pop(key))
    if not MOTION or start == end or not widget.winfo_viewable():
        step(end)
        return
    frames = max(1, ms // 15)

    def frame(n):
        t = 1 - (1 - n / frames) ** 3
        running[key] = widget.after(15, frame, n + 1) if n < frames else None
        step(start + (end - start) * t)
    frame(1)


def dark_title_bar(root):
    try:
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        colour = lambda c: int(c[5:7] + c[3:5] + c[1:3], 16)
        for what, value in ((20, 1), (35, colour(BASE)), (36, colour(TEXT))):
            value = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, what, ctypes.byref(value), 4)
    except Exception:
        pass    #older Windows: an ordinary title bar


# ------------------------------------------------------------------ containers and text

class Panel(tk.Canvas):
    """A rounded surface. Grid children straight into it."""

    def __init__(self, master, fill=SURFACE, radius=7):
        super().__init__(master, bg=bg_of(master), highlightthickness=0, bd=0)
        self.fill, self.radius = fill, radius
        self.bind('<Configure>', self._paint)

    def _paint(self, event):
        self.delete('plate')
        plate(self, 0, 0, event.width, event.height, self.radius, self.fill)


def box(master):
    return tk.Frame(master, bg=bg_of(master))


def label(master, text='', font=BODY, fg=TEXT, **kw):
    return tk.Label(master, text=text, font=font, fg=fg, bg=bg_of(master), bd=0, padx=0, pady=0, **kw)


# ------------------------------------------------------------------ controls

class Control(tk.Canvas):
    """Hover, press and keyboard focus, shared by everything that can be clicked."""

    def __init__(self, master, width, height, command=None):
        super().__init__(master, width=width, height=height, bg=bg_of(master),
                         highlightthickness=0, bd=0, takefocus=1, cursor='hand2')
        self.command = command
        self.enabled = True
        self.glow = 0.0
        self.focused = False
        self.bind('<Configure>', lambda _: self.draw())
        self.bind('<Enter>', lambda _: self._light(1.0))
        self.bind('<Leave>', lambda _: self._light(0.0))
        self.bind('<ButtonRelease-1>', self._release)
        self.bind('<space>', lambda _: self.press())
        self.bind('<Return>', lambda _: self.press())
        self.bind('<FocusIn>', lambda _: self._focus(True))
        self.bind('<FocusOut>', lambda _: self._focus(False))

    def _light(self, to):
        def step(v):
            self.glow = v
            self.draw()
        tween(self, 'glow', self.glow, to if self.enabled else 0.0, step)

    def _focus(self, on):
        self.focused = on
        self.draw()

    def _release(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.press()

    def press(self):
        if self.enabled and self.command:
            self.command()

    def ring(self):
        return TEXT if self.focused else None

    def draw(self):
        raise NotImplementedError


class Button(Control):
    #Triangles are for things that act; plain ones only move around in the window.
    KINDS = {'primary': PINK_BUTTON, 'soft': PURPLE, 'blue': BLUE_BUTTON, 'danger': DANGER, 'quiet': None}

    def __init__(self, master, text='', command=None, kind='soft', icon='', height=34,
                 width=None, font=STRONG):
        self.text, self.icon, self.kind, self.font, self.fixed = text, icon, kind, font, width
        self.face = None
        super().__init__(master, 10, height, command)
        self._resize()

    def _resize(self):
        wide = self.fixed or (measure(self, self.text, self.font) + 30 if self.text else 34) \
            + (22 if self.icon and self.text else 0)
        self.configure(width=wide)

    def set(self, text=None, kind=None, enabled=None, icon=None):
        self.text = self.text if text is None else text
        self.kind = kind or self.kind
        self.icon = self.icon if icon is None else icon
        if enabled is not None:
            self.enabled = enabled
            self['cursor'] = 'hand2' if enabled else 'arrow'
            self.glow = self.glow if enabled else 0.0
        self._resize()
        self.draw()

    def draw(self):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        colour, fg = self.KINDS[self.kind], TEXT
        if not self.enabled:
            plate(self, 0, 0, w, h, 5, RAISED)
            fg = mix(RAISED, MUTED, .5)
        elif colour is None:
            plate(self, 0, 0, w, h, 5, mix(bg_of(self.master), HOVER, self.glow))
            fg = mix(MUTED, TEXT, self.glow)
        else:
            lit = mix(colour, '#ffffff', round(self.glow * 4) / 4 * .16)
            self.face = _remember(self, '_ui_faces', (w, h, lit), lambda: triangles(w, h, lit), 200)
            self.create_image(0, 0, image=self.face, anchor='nw')
        if self.focused:
            self.create_rectangle(1, 1, w - 2, h - 2, outline=TEXT)
        if self.icon and self.text:
            left = (w - measure(self, self.text, self.font) - 22) / 2
            self.create_text(left, h / 2, text=self.icon, font=ICON, fill=fg, anchor='w')
            self.create_text(left + 22, h / 2, text=self.text, font=self.font, fill=fg, anchor='w')
        else:
            self.create_text(w / 2, h / 2, text=self.icon or self.text,
                             font=ICON if self.icon else self.font, fill=fg)


class Toggle(Control):
    def __init__(self, master, text, variable, command=None):
        self.text, self.variable = text, variable
        self.at = float(variable.get())
        super().__init__(master, 42 + measure(master, text, BODY) + 4, 26, command)
        variable.trace_add('write', lambda *_: self._slide())

    def press(self):
        self.variable.set(not self.variable.get())
        super().press()

    def _slide(self):
        def step(v):
            self.at = v
            self.draw()
        tween(self, 'slide', self.at, float(self.variable.get()), step)

    def draw(self):
        self.delete('all')
        mid = self.winfo_height() // 2
        #osu!'s nub: a pink outline that fills up, and grows a little, when it is on.
        edge = mix(PINK, '#ffffff', .35 * self.glow)
        grow = round(3 * self.at)
        plate(self, 3 - grow, mid - 7, 28 + 2 * grow, 14, 7, edge)
        plate(self, 6 - grow, mid - 4, 22 + 2 * grow, 8, 4, mix(bg_of(self.master), edge, self.at))
        if self.focused:
            self.create_line(42, mid + 10, self.winfo_width() - 4, mid + 10, fill=PINK)
        self.create_text(42, mid, text=self.text, font=BODY, anchor='w',
                         fill=mix(MUTED, TEXT, max(self.at, self.glow)))


class Segmented(Control):
    """One choice out of a few, with a thumb that slides to it."""

    def __init__(self, master, options, variable, command=None, height=34, font=STRONG):
        self.options, self.variable, self.font = options, variable, font
        self.widths = [measure(master, text, font) + 30 for _, text in options]
        self.over = None
        super().__init__(master, sum(self.widths) + 12, height, command)
        self.x, self.w = self._spot()
        variable.trace_add('write', lambda *_: self._slide())
        self.bind('<Motion>', self._motion)
        self.bind('<Left>', lambda _: self._step(-1))
        self.bind('<Right>', lambda _: self._step(1))

    def _index(self):
        return [v for v, _ in self.options].index(self.variable.get())

    def _spot(self):
        n = self._index()
        return 3 + sum(self.widths[:n]), self.widths[n]

    def _at(self, x):
        left = 3
        for n, w in enumerate(self.widths):
            if left <= x < left + w:
                return n
            left += w
        return None

    def _motion(self, event):
        if self._at(event.x) != self.over:
            self.over = self._at(event.x)
            self.draw()

    def _release(self, event):
        n = self._at(event.x)
        if n is not None and 0 <= event.y < self.winfo_height():
            self._pick(n)

    def _step(self, by):
        self._pick(max(0, min(len(self.options) - 1, self._index() + by)))

    def _pick(self, n):
        if n != self._index():
            self.variable.set(self.options[n][0])
            if self.command:
                self.command()

    def press(self):
        pass        #arrows choose; there is nothing for Enter to do

    def _slide(self):
        x0, w0 = self.x, self.w
        x1, w1 = self._spot()

        def step(t):
            self.x, self.w = x0 + (x1 - x0) * t, w0 + (w1 - w0) * t
            self.draw()
        tween(self, 'slide', 0.0, 1.0, step, 170)

    def draw(self):
        self.delete('all')
        h = self.winfo_height()
        left, chosen = 3, self._index()
        for n, ((_, text), w) in enumerate(zip(self.options, self.widths)):
            slant(self, left, 1, w + round(h * SHEAR) - 5, h - 2,
                  HOVER if n == self.over and self.glow > .3 else RAISED)
            left += w
        slant(self, round(self.x), 1, round(self.w) + round(h * SHEAR) - 5, h - 2, ACCENT, r=6)
        left = 3
        for n, ((_, text), w) in enumerate(zip(self.options, self.widths)):
            self.create_text(left + w / 2, h / 2, text=text, font=self.font, fill=INK if n == chosen else TEXT)
            left += w
        if self.focused:
            self.create_line(8, h - 1, self.winfo_width() - 8, h - 1, fill=TEXT)


class Tabs(Segmented):
    """The same choice drawn as lazer's overlay tabs: words over a sliding line."""

    def draw(self):
        self.delete('all')
        h = self.winfo_height()
        left, chosen = 3, self._index()
        for n, ((_, text), w) in enumerate(zip(self.options, self.widths)):
            lit = n == chosen or n == self.over and self.glow > .3
            self.create_text(left + w / 2, h / 2 - 1, text=text, font=self.font, fill=TEXT if lit else MUTED)
            left += w
        plate(self, self.x + 13, h - 4, self.w - 26, 4, 2, TEXT if self.focused else ACCENT)


class Field(tk.Canvas):
    """A text box. `variable` holds what is in it."""

    def __init__(self, master, value='', width=160, hint='', icon='', on_change=None, justify='left',
                 pad=11, height=34):
        super().__init__(master, width=width, height=height, bg=bg_of(master), highlightthickness=0, bd=0)
        self.variable = tk.StringVar(self, value=value)
        self.hint, self.icon, self.pad = hint, icon, pad
        self.left = pad + (22 if icon else 0)
        self.entry = tk.Entry(self, textvariable=self.variable, font=BODY, fg=TEXT, bg=DEEP, bd=0,
                              highlightthickness=0, insertbackground=ACCENT, justify=justify,
                              selectbackground=ACCENT, selectforeground=INK)
        self.window = self.create_window(self.left, height // 2, window=self.entry, anchor='w')
        #Beside the entry, not in it: an entry does not repaint where a child of it was.
        self.ghost = tk.Label(self, text=hint, font=BODY, fg=MUTED, bg=DEEP, bd=0, cursor='xterm')
        self.ghost.bind('<Button-1>', lambda _: self.entry.focus_set())
        self.on = False
        self.entry.bind('<FocusIn>', lambda _: self._focus(True))
        self.entry.bind('<FocusOut>', lambda _: self._focus(False))
        self.bind('<Button-1>', lambda _: self.entry.focus_set())
        self.bind('<Configure>', lambda _: self.draw())
        self.variable.trace_add('write', lambda *_: self._ghost())
        if on_change:
            self.variable.trace_add('write', lambda *_: on_change())
        self._ghost()

    def get(self):
        return self.variable.get()

    def set(self, value):
        self.variable.set(value)

    def _ghost(self):
        if self.hint and not self.get():
            self.ghost.place(x=self.left + 1, rely=.5, anchor='w')
            self.ghost.lift()
        else:
            self.ghost.place_forget()

    def _focus(self, on):
        self.on = on
        self.draw()

    def draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        self.delete('plate')
        plate(self, 0, 0, w, h, 5, DEEP, ACCENT if self.on else None)
        if self.icon:
            self.create_text(self.pad, h / 2, text=self.icon, font=ICON, fill=MUTED, anchor='w', tags='plate')
        self.itemconfigure(self.window, width=max(10, w - self.left - self.pad), height=h - 10)


class Stepper(Field):
    """A number with a minus and a plus. Also follows the mouse wheel and the arrow keys."""

    def __init__(self, master, value, low, high, step, on_change=None, width=92):
        super().__init__(master, str(value), width, on_change=on_change, justify='center', pad=26)
        self.low, self.high, self.step = low, high, step
        self.repeat = None
        self.bind('<Button-1>', self._down)
        self.bind('<ButtonRelease-1>', self._up)
        for w in (self, self.entry):
            w.bind('<MouseWheel>', lambda e: self._bump(1 if e.delta > 0 else -1))
        self.entry.bind('<Up>', lambda _: self._bump(1))
        self.entry.bind('<Down>', lambda _: self._bump(-1))

    def _bump(self, way):
        try:
            value = float(self.get())
        except ValueError:
            value = self.low
        self.set(f'{max(self.low, min(self.high, value + way * self.step)):g}')
        return 'break'

    def _down(self, event):
        way = -1 if event.x < 26 else 1 if event.x > self.winfo_width() - 26 else 0

        def again():
            self._bump(way)
            self.repeat = self.after(70, again)
        if way:
            self._bump(way)
            self.repeat = self.after(380, again)

    def _up(self, _):
        if self.repeat:
            self.after_cancel(self.repeat)
            self.repeat = None

    def draw(self):
        super().draw()
        for x, text in ((14, '−'), (self.winfo_width() - 14, '+')):
            self.create_text(x, self.winfo_height() / 2 - 1, text=text, font=HEAD, fill=MUTED, tags='plate')


# ------------------------------------------------------------------ lists

class ListView(tk.Frame):
    """A scrolling list that only ever draws the rows in view.

    Its selection calls are named after Tk's Listbox. `paint(view, item, x, y, w, h, on)`
    draws one row, `backdrop` a picture behind it if there is one. With `multi`, clicking the tick box adds a row, clicking the row picks
    just that one, and Shift, Ctrl and dragging do what they do everywhere else."""

    BAR = 12

    def __init__(self, master, paint, row=44, multi=False, on_select=None, empty='', on_remove=None,
                 height=120, backdrop=None, step_out=False):
        super().__init__(master, bg=bg_of(master))
        self.paint, self.row, self.multi = paint, row, multi
        self.on_select, self.on_remove, self.empty = on_select, on_remove, empty
        self.backdrop, self.step_out = backdrop, step_out
        self.items, self.chosen = [], set()
        self.anchor, self.over, self.offset, self.goal = None, None, 0.0, 0.0
        self.grip, self.pending, self.before = None, None, set()
        self.focused = False
        self.cv = tk.Canvas(self, bg=bg_of(master), highlightthickness=0, bd=0, takefocus=1,
                            height=height, width=200)
        self.cv.pack(fill='both', expand=True)
        self.cv.bind('<Destroy>', lambda _: self.pending and self.after_cancel(self.pending))
        for event, call in (('<Configure>', lambda _: self._scroll_to(self.goal, False)),
                            ('<Motion>', self._motion), ('<Leave>', lambda _: self._hover(None)),
                            ('<Button-1>', self._press), ('<B1-Motion>', self._drag),
                            ('<ButtonRelease-1>', self._release),
                            ('<MouseWheel>', lambda e: self._scroll_to(self.goal - e.delta / 120 * self.row * 1.6)),
                            ('<Up>', lambda e: self._key(-1, e)), ('<Down>', lambda e: self._key(1, e)),
                            ('<Prior>', lambda e: self._key(-8, e)), ('<Next>', lambda e: self._key(8, e)),
                            ('<Control-a>', lambda _: self.select_all()),
                            ('<Delete>', lambda _: self._remove(self.anchor)),
                            ('<space>', lambda _: self._space()),
                            ('<FocusIn>', lambda _: self._focus(True)), ('<FocusOut>', lambda _: self._focus(False))):
            self.cv.bind(event, call)

    # -- contents and selection, as a Listbox would have them

    def set_items(self, items):
        self.items, self.chosen, self.anchor, self.over = list(items), set(), None, None
        self._scroll_to(0, False)

    def get_items(self):
        return list(self.items)

    def curselection(self):
        return tuple(sorted(self.chosen))

    def selection_set(self, first, last=None):
        if last is None:
            last = first
        elif last == 'end':
            last = len(self.items) - 1
        self.chosen |= {n for n in range(first, last + 1) if n < len(self.items)}
        self.anchor = first
        self.refresh()

    def selection_clear(self, *_):
        self.chosen = set()
        self.refresh()

    def select_all(self, on=True):
        if self.multi:
            self.chosen = set(range(len(self.items))) if on else set()
            self._tell()

    def see(self, n):
        top, view = n * self.row, self.cv.winfo_height()
        if top < self.goal or top + self.row > self.goal + view:
            self._scroll_to(top - (view - self.row) / 2)

    def _tell(self):
        self.refresh()
        if self.on_select:
            self.on_select()

    # -- mouse and keys

    def _row_at(self, y):
        n = int((y + self.offset) // self.row)
        return n if 0 <= n < len(self.items) else None

    def _limit(self):
        return max(0, len(self.items) * self.row - self.cv.winfo_height())

    def _scroll_to(self, where, smooth=True):
        self.goal = max(0.0, min(float(where), float(self._limit())))

        def step(v):
            self.offset = v
            self.refresh()
        tween(self.cv, 'scroll', self.offset, self.goal, step, 150 if smooth else 0) if smooth else step(self.goal)

    def _focus(self, on):
        self.focused = on
        self.refresh()

    def _hover(self, n):
        if n != self.over:
            self.over = n
            self.refresh()

    def _motion(self, event):
        self._hover(self._row_at(event.y))

    def _press(self, event):
        self.cv.focus_set()
        w = self.cv.winfo_width()
        if self._limit() and event.x >= w - self.BAR:
            self.grip = (event.y, self.offset)
            return
        n = self._row_at(event.y)
        if n is None:
            return
        if self.on_remove and event.x >= w - self.BAR - 34:
            self._remove(n)
            return
        shift, ctrl = event.state & 1, event.state & 4
        if not self.multi:
            self.chosen = {n}
        elif shift and self.anchor is not None:
            low, high = sorted((self.anchor, n))
            self.chosen = set(range(low, high + 1))
            self._tell()
            return
        elif ctrl or event.x < 44:
            self.chosen ^= {n}
        else:
            self.chosen = {n}
        self.anchor, self.before = n, set(self.chosen)
        self._tell()

    def _drag(self, event):
        if self.grip:
            view = self.cv.winfo_height()
            y, start = self.grip
            tall = max(30, view * view / (len(self.items) * self.row))
            self._scroll_to(start + (event.y - y) * self._limit() / max(1, view - tall), False)
        elif self.multi and self.anchor in self.before:
            n = self._row_at(event.y)
            if n is not None:
                low, high = sorted((self.anchor, n))
                wanted = self.before | set(range(low, high + 1))
                if wanted != self.chosen:
                    self.chosen = wanted
                    self._tell()

    def _release(self, _):
        self.grip, self.before = None, set()

    def _key(self, by, event):
        if self.items:
            n = max(0, min(len(self.items) - 1, (self.anchor if self.anchor is not None else -1) + by))
            self.chosen = (self.chosen | {n}) if self.multi and event.state & 1 else {n}
            self.anchor = n
            self.see(n)
            self._tell()

    def _space(self):
        if self.multi and self.anchor is not None:
            self.chosen ^= {self.anchor}
            self._tell()

    def _remove(self, n):
        if self.on_remove and n is not None and n < len(self.items):
            keep = self.goal
            self.on_remove(n)
            self._scroll_to(keep, False)

    # -- drawing

    def refresh(self):
        """Draw again once things settle; many changes in a row cost one repaint."""
        if self.pending is None:
            self.pending = self.after_idle(self._draw)

    def _draw(self):
        self.pending = None
        cv = self.cv
        cv.delete('all')
        w, h = cv.winfo_width(), cv.winfo_height()
        if h < 4:
            return
        if not self.items:
            cv.create_text(w / 2, h / 2, text=self.empty, font=BODY, fill=MUTED, justify='center', width=w - 40)
            return
        wide = w - (self.BAR if self._limit() else 0)
        lean = round((self.row - 6) * SHEAR)
        for n in range(int(self.offset // self.row), min(len(self.items), int((self.offset + h) // self.row) + 1)):
            y = round(n * self.row - self.offset)
            on, over = n in self.chosen, n == self.over
            #As in song select, what is picked steps out of the line.
            left = 0 if on or not self.step_out else 14
            tall = self.row - 6
            if not (self.backdrop and self.backdrop(cv, self.items[n], left, y + 3, wide - left, tall)):
                slant(cv, left, y + 3, wide - left, tall, RAISED if over or on else LIST)
            if on or over or (self.focused and n == self.anchor):
                slant(cv, left, y + 3, wide - left, tall, None, ACCENT if on else HOVER)
            x = left + lean + 10
            if self.multi:
                mid = y + self.row // 2
                plate(cv, x, mid - 8, 16, 16, 8, PINK)
                if on:
                    cv.create_text(x + 8, mid, text=I_CHECK, font=('Segoe MDL2 Assets', -10), fill=INK)
                else:
                    plate(cv, x + 2, mid - 6, 12, 12, 6, RAISED if over else LIST)
                x += 28
            right = wide - lean - 10
            if self.on_remove:
                cv.create_text(wide - 24, y + self.row / 2, text=I_CLOSE, font=('Segoe MDL2 Assets', -11),
                               fill=TEXT if over else MUTED)
                right -= 26
            self.paint(cv, self.items[n], x, y, right - x, self.row, on)
        if self._limit():
            tall = max(30, h * h / (len(self.items) * self.row))
            top = self.offset / self._limit() * (h - tall)
            plate(cv, w - 7, top + 2, 5, tall - 4, 2, HOVER)


#lazer's OsuColour.ForStarDifficulty
STARS = ((.1, '#4290fb'), (1.25, '#4fc0ff'), (2, '#4fffd5'), (2.5, '#7cff4f'), (3.3, '#f6f05c'), (4.2, '#ff8068'),
         (4.9, '#ff4e6f'), (5.8, '#c645b8'), (6.7, '#6563de'), (7.7, '#18158e'), (9, '#000000'))


def star_colours(stars):
    """(fill, text) for a star rating."""
    fill = STARS[-1][1] if stars >= 9 else STARS[0][1]
    for (low, a), (high, b) in zip(STARS, STARS[1:]):
        if low <= stars < high:
            fill = mix(a, b, (stars - low) / (high - low))
    return fill, '#ffd966' if stars >= 6.5 else INK


def badge(cv, x, y, text, fg=MUTED, fill=DEEP, anchor='e', font=TINY):
    """A small label centred on `y`; returns its width so more can sit beside it."""
    tall = 18 if font is TINY else 26
    w = measure(cv, text, font) + tall
    left = x - w if anchor == 'e' else x
    plate(cv, left, y - tall // 2, w, tall, tall // 2, fill)
    cv.create_text(left + w / 2, y, text=text, font=font, fill=fg)
    return w


# ------------------------------------------------------------------ speeds

class Cells(tk.Canvas):
    """Leaning buttons in a grid, coloured like the mods they amount to."""

    ROWS = 3

    def __init__(self, master, height=114):
        super().__init__(master, height=height, width=300, bg=bg_of(master), highlightthickness=0, bd=0)
        self.across, self.stepx, self.stepy = 10, 60, 38
        self.over, self.count = None, 0
        self.stars = {}             #rate: star rating, as far as it is known
        self.on_hover = None        #told the rate under the mouse, or None
        self.levels = {}            #(what, label): how far lit it is, 0 to 1
        self.bind('<Configure>', lambda _: self.draw())
        self.bind('<Motion>', lambda e: self._hover(self._at(e)))
        self.bind('<Leave>', lambda _: self._hover(None))

    def rate_at(self, n):
        raise NotImplementedError

    def star_note(self, rate):
        stars = self.stars.get(rate)
        return '' if stars is None else f'★{stars:.2f}'

    def _at(self, event):
        #The cells lean, so where one starts depends on how far down it the mouse is.
        row, down = divmod(event.y, self.stepy)
        col = int((event.x - (self.stepy - down) * SHEAR) // self.stepx)
        n = int(row) * self.across + col
        return n if 0 <= col < self.across and 0 <= n < self.count else None

    def _hover(self, n):
        if n != self.over:
            self.over = n
            self.draw()
            if self.on_hover:
                self.on_hover(None if n is None else self.rate_at(n))

    def cells(self):
        """[(label, second label, colour, state)], state being on, off or origin."""
        raise NotImplementedError

    def hover(self):
        return self.over

    def draw(self):
        """Show the cells as they are now, fading whatever changed since the last time."""
        cells = self.cells()
        self.count = len(cells)
        goal = {}
        for text, note, _, state in cells:
            goal['on', text] = float(state != 'off')
            goal['note', text] = float(bool(note))
        begin = {key: self.levels.get(key, 0.0) for key in goal}

        def step(t):
            self.levels = {key: begin[key] + (goal[key] - begin[key]) * t for key in goal}
            self._render(cells)
        tween(self, 'cells', float(begin == goal), 1.0, step, 120)

    def _render(self, cells):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60 or h < 30:
            return
        self.across = max(10, -(-len(cells) // self.ROWS))
        self.stepy = h // self.ROWS
        tall = self.stepy - 6
        lean = round(tall * SHEAR)
        self.stepx = (w - lean) / self.across
        for n, (text, note, colour, state) in enumerate(cells):
            row, col = divmod(n, self.across)
            x, y = round(col * self.stepx), row * self.stepy + 3
            wide = round(self.stepx) + lean - 5
            lit = self.hover() == n
            #In sixths, so that a fade only needs a handful of pictures.
            level = round(self.levels['on', text] * 6) / 6
            rest, full = HOVER if lit else RAISED, mix(colour, '#ffffff', .3 if lit else 0)
            edge = mix(RAISED, colour, .8) if lit and state == 'off' and level == 0 else None
            if state == 'origin':
                full, edge = SURFACE, mix(RAISED, TEXT, level)
            fill = mix(rest, full, level)
            slant(self, x, y, wide, tall, fill, edge)
            fg = mix(TEXT if lit else MUTED, TEXT if state == 'origin' else INK, level)
            faint = mix(fill, fg, self.levels['note', text])
            mid = x + wide / 2
            if note and self.stepx > 88 and len(note) < 8:
                self.create_text(mid - 1, y + tall / 2, text=text, font=NUM, fill=fg, anchor='e')
                self.create_text(mid + 5, y + tall / 2, text=note, font=TINY, fill=faint, anchor='w')
            elif note and self.stepx > 40:
                self.create_text(mid, y + tall / 2 - 7, text=text, font=NUM, fill=fg)
                self.create_text(mid, y + tall / 2 + 7, text=note, font=TINY, fill=faint)
            else:
                self.create_text(mid, y + tall / 2, text=text, font=NUM, fill=fg)


class RateCells(Cells):
    """Every selectable rate. Press one to take it, drag to take or clear a whole run."""

    def __init__(self, master, rates, on_change):
        self.rates, self.on_change = rates, on_change
        self.selected, self.anchor = set(), None
        self.taking, self.before, self.focused = True, set(), False
        self.cursor = next(n for n, r in enumerate(rates) if r > 1)
        super().__init__(master)
        self.configure(takefocus=1, cursor='hand2')
        for event, call in (('<Button-1>', self._press), ('<B1-Motion>', self._drag),
                            ('<Left>', lambda _: self._move(-1)), ('<Right>', lambda _: self._move(1)),
                            ('<Up>', lambda _: self._move(-self.across)), ('<Down>', lambda _: self._move(self.across)),
                            ('<space>', lambda _: self._flip()),
                            ('<FocusIn>', lambda _: self._focus(True)), ('<FocusOut>', lambda _: self._focus(False))):
            self.bind(event, call)

    def cells(self):
        return [(f'{r:.2f}x', self.star_note(r), SLOW if r < 1 else FAST, 'on' if r in self.selected else 'off')
                for r in self.rates]

    def hover(self):
        return self.over if self.over is not None else self.cursor if self.focused else None

    def rate_at(self, n):
        return self.rates[n]

    def _focus(self, on):
        self.focused = on
        self.draw()

    def _move(self, by):
        self.cursor = max(0, min(len(self.rates) - 1, self.cursor + by))
        self.draw()

    def _flip(self):
        self.selected ^= {self.rates[self.cursor]}
        self._changed()

    def _press(self, event):
        n = self._at(event)
        self.anchor = n
        if n is not None:
            #The first cell decides whether the drag takes or clears.
            self.taking, self.before = self.rates[n] not in self.selected, set(self.selected)
            self._sweep(n)

    def _drag(self, event):
        n = self._at(event)
        if n is not None and self.anchor is not None:
            self.over = n
            self._sweep(n)

    def _sweep(self, n):
        low, high = sorted((self.anchor, n))
        run = set(self.rates[low:high + 1])
        self.selected = self.before | run if self.taking else self.before - run
        self._changed()

    def _changed(self):
        self.draw()
        self.on_change()

    def get(self):
        return sorted(self.selected)

    def set(self, rates):
        self.selected = {r for r in rates if r in self.rates}
        self._changed()


class BpmCells(Cells):
    """The BPMs being aimed for, around the one the picked difficulty already has."""

    def __init__(self, master):
        self.bpms, self.base, self.order = [], None, []
        super().__init__(master)

    def show(self, bpms, base):
        if (bpms, base) != (self.bpms, self.base):
            self.bpms, self.base = bpms, base
            self.draw()

    def rate_at(self, n):
        return self.order[n] / self.base if self.base and n < len(self.order) else None

    def cells(self):
        found = []
        dense = max(10, -(-(len(self.bpms) + 1) // self.ROWS)) * 78 > self.winfo_width()
        for bpm in self.bpms:
            if self.base and abs(bpm / self.base - 1) < 1e-6:
                continue
            colour = ACCENT if not self.base else SLOW if bpm < self.base else FAST
            note = f'{bpm / self.base:.2f}x' if self.base else ''
            stars = self.star_note(bpm / self.base) if self.base else ''
            if stars:
                note = stars if dense else f'{note} {stars}'
            found.append((bpm, f'{bpm:g}', note, colour, 'on'))
        if self.base and found:
            found.append((self.base, f'{self.base:.4g}', self.star_note(1.0) or 'now', TEXT, 'origin'))
        found.sort(key=lambda c: c[0])
        self.order = [c[0] for c in found]
        return [c[1:] for c in found]


# ------------------------------------------------------------------ the picked beatmap

class Hero(tk.Canvas):
    """The picked beatmap over its own background picture."""

    def __init__(self, master, height=172):
        super().__init__(master, height=height, width=300, bg=bg_of(master), highlightthickness=0, bd=0)
        self.art = self.shown = self.scene = None
        self.rolling, self.grown = 0.0, 1.0     #the stars on show, and how tall the graph is
        self.words = ('', '', [])
        self.facts = (None, '', '', [])
        self.bind('<Configure>', lambda _: self._compose())

    def show(self, title, line, tags):
        self.words = (title, line, tags)
        self._write()

    def analysis(self, stars=None, dan='', made_of='', density=()):
        facts = (stars, dan, made_of, density)
        if facts == self.facts:
            return
        before, self.facts = self.facts, facts
        if stars is None or (stars, density) == (before[0], before[3]):
            self._write()
            return
        begin = self.rolling

        def step(t):
            self.rolling, self.grown = begin + (stars - begin) * t, t
            self._write()
        tween(self, 'facts', 0.0, 1.0, step, 300)

    def picture(self, art):
        if art is not self.art:
            self.art = art
            self._compose(fade=True)

    def _compose(self, fade=False):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 40 or h < 40:
            return
        if self.art:
            img = ImageOps.fit(self.art, (w, h), Image.BILINEAR, centering=(.5, .4))
            shade = Image.linear_gradient('L').resize((w, h)).point(lambda v: 110 + v * 100 // 255)
            img.paste(Image.new('RGB', (w, h), BASE), mask=shade)
        else:
            img = triangles(w, h, SURFACE).convert('RGB')
        img = rounded(img, 7)
        before, self.scene = self.scene, img

        def step(t):
            both = Image.blend(before, img, t) if t < 1 else img
            self.shown = ImageTk.PhotoImage(both, master=self._root())
            self._write()
        tween(self, 'scene', 0.0 if fade and before and before.size == img.size else 1.0, 1.0, step, 180)

    def _write(self):
        self.delete('all')
        w, h = self.winfo_width(), self.winfo_height()
        if self.shown:
            self.create_image(0, 0, image=self.shown, anchor='nw')
        #Laid out as in osu-trainer: the difficulty top right, the song at the foot.
        title, line, tags = self.words
        self.create_text(16, h - 48, text=fit(self, title, DISPLAY, w - 32), font=DISPLAY, fill=TEXT, anchor='w')
        room = w - 32
        x = w - 12
        for tag in reversed(tags[1:]):
            x -= badge(self, x, h - 21, tag, TEXT, DEEP) + 5
        self.create_text(16, h - 22, text=fit(self, line, STRONG, x - 26), font=STRONG, fill=TEXT, anchor='w')
        stars, dan, made_of, density = self.facts
        if stars is not None:
            fill, fg = star_colours(self.rolling)
            room -= badge(self, 12, 24, f'★ {self.rolling:.2f}', fg, fill, 'w', STRONG) + 8
        if tags:
            badge(self, w - 12, 24, fit(self, tags[0], STRONG, room - 40), TEXT, DEEP, font=STRONG)
        across = w * 2 // 5
        if density and max(density):
            left, foot, tall = w - 12 - across, 98, 50
            step, top = across / len(density), max(density)
            line = [(left + (n + .5) * step, foot - tall * self.grown * v / top)
                    for n, v in enumerate(density)]
            self.create_polygon((left, foot), *line, (left + across, foot), fill=PURPLE)
            self.create_line(*line, fill=ACCENT, width=1)
        else:
            across = 0
        for y, text, fg in ((56, dan, TEXT), (78, made_of, MUTED)):
            if text:
                font = STRONG if y == 56 else SMALL
                self.create_text(16, y, text=fit(self, text, font, w - across - 40), font=font, fill=fg, anchor='w')


# ------------------------------------------------------------------ things that come and go

class Drawer(tk.Frame):
    """A sheet that slides in over the right edge."""

    def __init__(self, root, title, width):
        super().__init__(root, bg=SURFACE)
        self.width, self.open, self.shift = width, False, width
        tk.Frame(self, bg=LINE, width=1).pack(side='left', fill='y')
        self.body = tk.Frame(self, bg=SURFACE, padx=22, pady=18)
        self.body.pack(side='left', fill='both', expand=True)
        top = box(self.body)
        top.pack(fill='x', pady=(0, 14))
        label(top, title, DISPLAY).pack(side='left')
        Button(top, icon=I_CLOSE, kind='quiet', command=self.hide).pack(side='right')

    def _put(self, shift):
        self.shift = shift
        self.place(relx=1, x=round(shift), y=0, anchor='ne', width=self.width, relheight=1)
        if not self.open and shift >= self.width:
            self.place_forget()

    def show(self):
        if not self.open:
            self.open = True
            self._put(self.width)
            self.lift()
            self.update_idletasks()
            tween(self, 'slide', self.width, 0, self._put, 190)

    def hide(self):
        if self.open:
            self.open = False
            tween(self, 'slide', self.shift, self.width, self._put, 150)

    def toggle(self):
        self.hide() if self.open else self.show()


class Ask(tk.Frame):
    """A question as a band across the window. `answers` is [(text, kind, what to do)]."""

    def __init__(self, root, title, text, answers):
        super().__init__(root, bg=BAND)
        tk.Frame(self, bg=PINK, height=3).pack(fill='x')
        inner = tk.Frame(self, bg=BAND, padx=40, pady=26)
        inner.pack()
        label(inner, title, DISPLAY).pack(anchor='w')
        label(inner, text, fg='#d3dedb', justify='left', wraplength=620).pack(anchor='w', pady=(8, 20))
        row = box(inner)
        row.pack(anchor='e', fill='x')
        for text, kind, call in reversed(answers):
            b = Button(row, text, lambda c=call: self._answer(c), kind, height=38)
            b.pack(side='right', padx=(8, 0))
        self.place(relx=0, rely=.5, anchor='w', relwidth=1)
        self.lift()
        self.update_idletasks()
        self.bind('<Escape>', lambda _: self._answer(None))
        self.focus_set()
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def _answer(self, call):
        self.grab_release()
        self.destroy()
        if call:
            call()
