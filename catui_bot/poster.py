"""The pictures of the consoles CATui runs, drawn like one of its screens.

The colors, the waves and the glass follow src/ui of catui-plataform/catui.
"""
from functools import lru_cache
import io
import math
from PIL import Image, ImageDraw, ImageFont
from .config import ROOT

# the canvas is pixel art stretched by the scale; the icons go over it at the pixels of the picture
SCALE = 3
WIDTH, MARGIN, PAD, GAP, HEADER = 440, 12, 7, 4, 50
COLUMNS, TILE_HEIGHT = 5, 97
SMALL_COLUMNS, SMALL_HEIGHT = 8, 36
TILE, SMALL = ((WIDTH - 2 * MARGIN - 2 * PAD - (columns - 1) * GAP) // columns for columns in (COLUMNS, SMALL_COLUMNS))
# Discord shrinks a picture taller than wide, so it is cut in strips of two rows
STRIP_ROWS, STRIP_EDGE = 2, 9
# the pile of emulators: each one covers half of the one before
CHIP, STEP, MOST_CHIPS = 20, 10, 4
SYSTEMS = ("windows", "linux", "android")
RADIUS, SOFT = 5, 8

BACK, PATTERN, PANEL, PANEL_LIGHT, EDGE, TEXT, DIM, SHADOW = (
    0x0F1116, 0x161920, 0x1A1D25, 0x434854, 0xA3AABB, 0xF4F3F0, 0x8D93A3, 0x020306)
ACCENT, ACCENT_TO = 0x4FD46E, 0xFFE352
BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))


def _rgb(color):
    return (color >> 16 & 255, color >> 8 & 255, color & 255)


def _mix(a, b, k):
    a, b = (_rgb(c) if isinstance(c, int) else c for c in (a, b))
    k = min(1, max(0, k))
    return tuple(round(x + (y - x) * k) for x, y in zip(a, b))


def _in_round(x, y, w, h, radius):
    if x < 0 or y < 0 or x >= w or y >= h:
        return False
    corner = min(radius, w // 2, h // 2)
    dx, dy = corner - 0.5 - min(x, w - 1 - x), corner - 0.5 - min(y, h - 1 - y)
    return dx <= 0 or dy <= 0 or dx * dx + dy * dy <= (47 if corner == 7 else corner * corner)


def _on_rim(x, y, w, h, radius):
    return _in_round(x, y, w, h, radius) and not all(
        _in_round(x + i, y + j, w, h, radius) for i, j in ((-1, 0), (1, 0), (0, -1), (0, 1)))


def _distance(px, py, w, h, radius):
    x, y = abs(px - w / 2) - w / 2 + radius, abs(py - h / 2) - h / 2 + radius
    return math.hypot(max(x, 0), max(y, 0)) + min(max(x, y), 0) - radius


def _fade(distance, reach):
    k = min(1, max(0, 1 - distance / reach))
    return k * k


def _draw(w, h, color_at):
    """A picture with a soft border around a box of this size."""
    out = Image.new("RGBA", (w + 2 * SOFT, h + 2 * SOFT))
    out.putdata([color_at(x - SOFT, y - SOFT) for y in range(out.height) for x in range(out.width)])
    return out


@lru_cache(maxsize=16)
def _panel(w, h):
    def at(x, y):
        px, py = x + 0.5, y + 0.5
        if not _in_round(x, y, w, h, RADIUS):
            return (*_rgb(SHADOW), round(255 * 0.2 * _fade(max(_distance(px, py - 2, w, h, RADIUS), 0), 5)))
        low = py / h
        body = _mix(PANEL, EDGE, 0.10 * (1 - low))
        body = _mix(body, EDGE, _fade(-_distance(px, py, w, h, RADIUS), min(9, h / 3)) * (0.18 - 0.1 * low))
        if _on_rim(x, y, w, h, RADIUS):
            body = _mix(body, EDGE, 0.55 - 0.25 * low)
        return (*body, 158)
    return _draw(w, h, at)


@lru_cache(maxsize=16)
def _cell(w, h):
    def at(x, y):
        if not _in_round(x, y, w, h, RADIUS):
            return (0, 0, 0, 0)
        if _on_rim(x, y, w, h, RADIUS):
            return (*_rgb(PANEL_LIGHT), 153)
        k = min(1, max(0, 1 + _distance(x + 0.5, y + 0.5, w, h, RADIUS) / 7))
        return (*_mix(BACK, PANEL_LIGHT, k * k * 0.5), round(255 * (0.35 + 0.2 * k * k)))
    return _draw(w, h, at)


@lru_cache(maxsize=4)
def _light(w, h):
    """The light of the focus, that goes from green to yellow around the edge."""
    def at(x, y):
        distance = _distance(x + 0.5, y + 0.5, w, h, RADIUS)
        alpha = max(0, 1 - max(0, distance) / 7) ** 3 * 0.17
        if _in_round(x, y, w, h, RADIUS):
            inner = _in_round(x - 2, y - 2, w - 4, h - 4, RADIUS - 2)
            alpha = _fade(max(0, -distance - 2), 5) * 0.45 if inner else 1
        turn = 0.5 + 0.5 * math.sin((x / w + y / h) * math.pi * 1.5)
        return (*_mix(ACCENT, ACCENT_TO, turn), round(255 * alpha))
    return _draw(w, h, at)


def _wave(turn):
    turn = int((turn - math.floor(turn)) * 1024)
    half = 1023 - turn if turn & 512 else turn
    near = 511 - half if half & 256 else half
    curve = near * near >> 9
    return 255 - curve if half & 256 else curve


@lru_cache(maxsize=4)
def _waves(w, h, light):
    """The waves behind the screens, in dithered dots of 2 pixels, with a light of this color at the top."""
    tones = (_mix(BACK, 0, 0.22), _rgb(BACK), _rgb(PATTERN), _mix(PATTERN, EDGE, 0.12))
    cols, rows = (w + 1) // 2, (h + 1) // 2
    across = [((x := i * 2 + 1) * 0.0030 + 0.09 * math.sin(x * 0.0125), x * 0.0052 + 0.07 * math.sin(x * 0.019)) for i in range(cols)]
    dots = []
    for j in range(rows):
        y = j * 2 + 1
        a, b = y * 0.0042 + 0.10 * math.sin(y * 0.016), y * 0.0046 + 0.06 * math.sin(y * 0.023)
        for i in range(cols):
            order = BAYER[j & 3][i & 3] * 16 + 8
            height = (_wave(across[i][0] + a) * 5 + _wave(across[i][1] + b) * 3) >> 3
            glow = math.exp(-2.5 * (((i * 2 - w * 0.8) / (w * 0.35)) ** 2 + (y / 90) ** 2)) * (128 + height) / 256
            level = min(5, int(glow * 5 + order / 256))
            dots.append(_mix(tones[min(3, (height * 3 + 48 + order * 5 // 8) >> 8)], light, level / 5 * 0.4))
    out = Image.new("RGB", (cols, rows))
    out.putdata(dots)
    return out.resize((cols * 2, rows * 2), Image.NEAREST).crop((0, 0, w, h)).convert("RGBA")


@lru_cache(maxsize=4)
def _font(bold, size):
    return ImageFont.truetype(str(ROOT / "assets/fonts" / f"Silkscreen-{'Bold' if bold else 'Regular'}.ttf"), size)


def _text_width(text, font):
    return int(font.getlength(text.upper()))


def _trimmed(source):
    picture = Image.open(source).convert("RGBA")
    return picture.crop(picture.getbbox())


@lru_cache(maxsize=64)
def _asset(path):
    return _trimmed(ROOT / "assets" / path)


@lru_cache(maxsize=1)
def _chip():
    """A rounded piece of the pile, its dark edge cutting it out of the one under it."""
    size, smooth = CHIP * SCALE, 4
    out = Image.new("RGBA", (size * smooth, size * smooth))
    pen = ImageDraw.Draw(out)
    for inset, radius, color in ((0, 16, 0x14161C), (3, 13, 0x5A6070), (4.5, 12, 0x262A35)):
        pen.rounded_rectangle((inset * smooth, inset * smooth, (size - inset) * smooth - 1, (size - inset) * smooth - 1),
                              radius * smooth, fill=_rgb(color))
    return out.resize((size, size), Image.LANCZOS)


class _Canvas:
    def __init__(self, width, height, light):
        self.image = _waves(width, height, light)
        self.pen = ImageDraw.Draw(self.image)
        self.pen.fontmode = "1"  # the pixels of the font stay whole
        self.fine = []

    def put(self, picture, x, y):
        self.image.alpha_composite(picture, (x - SOFT, y - SOFT))

    def text(self, x, y, text, color, font):
        """y is the top of the capitals."""
        self.pen.text((x, y - font.getbbox("H")[1]), text.upper(), _rgb(color), font)

    def icon(self, picture, x, y, w, h, alpha=1.0, gray=False):
        """In the middle of this box, over the canvas."""
        scale = min(w * SCALE / picture.width, h * SCALE / picture.height)
        picture = picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))), Image.LANCZOS)
        shape = picture.getchannel("A").point(lambda value: round(value * alpha))
        if gray:
            picture = picture.convert("L").convert("RGBA")
        picture.putalpha(shape)
        self.fine.append((picture, round(x * SCALE + (w * SCALE - picture.width) / 2), round(y * SCALE + (h * SCALE - picture.height) / 2)))

    def pile(self, middle, y, pictures):
        """Icons one over the other, centered, the last whole; from the fifth on they are a number."""
        shown = pictures if len(pictures) <= MOST_CHIPS else [*pictures[:MOST_CHIPS - 1], len(pictures) - MOST_CHIPS + 1]
        x = middle - (CHIP + STEP * (len(shown) - 1)) / 2
        for what in shown:
            self.icon(_chip(), x, y, CHIP, CHIP)
            if isinstance(what, int):
                self.icon(self._number(f"+{what}"), x + 2, y + 2, CHIP - 4, 5 if what < 10 else 4)
                self.fine[-1] = (self.fine[-1][0], self.fine[-1][1], round((y + CHIP / 2) * SCALE - self.fine[-1][0].height / 2))
            elif what:
                self.icon(what, x + 2.5, y + 2.5, CHIP - 5, CHIP - 5)
            x += STEP

    @staticmethod
    def _number(text):
        out = Image.new("RGBA", (40, 12))
        pen = ImageDraw.Draw(out)
        pen.fontmode = "1"
        pen.text((0, 0), text, _rgb(TEXT), _font(True, 8))
        out = out.crop(out.getbbox())
        return out.resize((out.width * SCALE, out.height * SCALE), Image.NEAREST)

    def strips(self, cuts):
        """PNGs of the parts of the picture between these heights."""
        out = self.image.resize((self.image.width * SCALE, self.image.height * SCALE), Image.NEAREST)
        for picture, x, y in self.fine:
            out.alpha_composite(picture, (x, y))
        out, files = out.convert("RGB"), []
        for top, bottom in zip(cuts, cuts[1:]):
            data = io.BytesIO()
            out.crop((0, top * SCALE, out.width, bottom * SCALE)).save(data, "PNG", optimize=True)
            files.append(data.getvalue())
        return files


def _draw_console(canvas, x, y, label, art, systems, pictures):
    canvas.put(_cell(TILE, TILE_HEIGHT), x, y)
    if art:
        canvas.icon(_asset(f"consoles/{art}.png"), x + (TILE - 60) / 2, y + 7, 60, 37)
    font = _font(True, 8)
    canvas.text(x + (TILE - _text_width(label, font) + 1) // 2, y + 49, label, TEXT, font)
    canvas.pile(x + TILE / 2, y + 58, pictures)
    canvas.pen.line((x + 8, y + 81, x + TILE - 9, y + 81), _rgb(0x262A34))
    for place, system in enumerate(SYSTEMS):
        canvas.icon(_asset(f"systems/{system}.png"), x + (TILE - 49) / 2 + place * 19, y + 84.5, 11, 9, 0.95 if system in systems else 0.13)


def _draw_missing(canvas, x, y, label, art):
    """A console without emulators: small and faded."""
    glass = _cell(SMALL, SMALL_HEIGHT).copy()
    glass.putalpha(glass.getchannel("A").point(lambda value: value // 3))
    canvas.put(glass, x, y)
    canvas.icon(_asset(f"consoles/{art}.png"), x + (SMALL - 34) / 2, y + 4, 34, 19, 0.32, gray=True)
    font = _font(False, 8)
    canvas.text(x + (SMALL - _text_width(label, font) + 1) // 2, y + 27, label, 0x5A6070, font)


def _draw_header(canvas, version):
    big, small, thin = _font(True, 16), _font(True, 8), _font(False, 8)
    canvas.image.alpha_composite(Image.open(ROOT / "assets/logo.png").convert("RGBA"), (MARGIN - 1, MARGIN - 5))
    box = _text_width(version, big) + 24
    x, y = WIDTH - MARGIN - box, MARGIN + 4
    canvas.put(_panel(box, 30), x, y)
    canvas.put(_light(box, 30), x, y)
    canvas.text(x + 12, y + 10, version, TEXT, big)
    y = MARGIN + HEADER - 4
    canvas.text(MARGIN + 3, y + 5, "Consoles", ACCENT, small)
    x = WIDTH - MARGIN - 3
    for system in reversed(SYSTEMS):
        x -= _text_width(system, thin)
        canvas.text(x, y + 5, system, DIM, thin)
        x -= 12
        canvas.icon(_asset(f"systems/{system}.png"), x, y + 3, 9, 9, 0.75)
        x -= 9


def _grid(count, columns, width, height):
    """The height of the panel for this many tiles, and where each one goes in it."""
    rows = -(-count // columns)
    left = (WIDTH - columns * width - (columns - 1) * GAP) // 2
    places = [(left + index % columns * (width + GAP), PAD + index // columns * (height + GAP)) for index in range(count)]
    return 2 * PAD + rows * height + (rows - 1) * GAP, places


def draw_consoles(version, note, consoles, missing):
    """PNGs to show one under the other, the last one of the missing consoles.

    consoles: [(label, name of its drawing, systems, [picture file of an emulator, or None])]; missing: [(label, name of its drawing)].
    """
    each = STRIP_ROWS * COLUMNS
    strips = [consoles[index:index + each] for index in range(0, len(consoles), each)] or [[]]
    grids = [_grid(len(strip), COLUMNS, TILE, TILE_HEIGHT) for strip in strips]
    below, small_places = _grid(len(missing), SMALL_COLUMNS, SMALL, SMALL_HEIGHT)
    cuts, tops = [0], []
    for height, _ in grids:
        tops.append(cuts[-1] + (STRIP_EDGE if tops else MARGIN + HEADER + 10))
        cuts.append(tops[-1] + height + STRIP_EDGE)
    cuts.append(cuts[-1] + STRIP_EDGE + 12 + below + 24)

    canvas = _Canvas(WIDTH, cuts[-1], ACCENT)
    _draw_header(canvas, version)
    pictures = {data: _trimmed(io.BytesIO(data)) for _, _, _, files in consoles for data in files if data}
    for strip, (height, places), top in zip(strips, grids, tops):
        canvas.put(_panel(WIDTH - 2 * MARGIN, height), MARGIN, top)
        for (label, art, systems, files), (x, y) in zip(strip, places):
            _draw_console(canvas, x, top + y, label, art, systems, [pictures.get(data) for data in files])
    y = cuts[-2] + STRIP_EDGE
    canvas.text(MARGIN + 3, y, "Not yet", DIM, _font(True, 8))
    canvas.put(_panel(WIDTH - 2 * MARGIN, below), MARGIN, y + 12)
    for (label, art), (x, place) in zip(missing, small_places):
        _draw_missing(canvas, x, y + 12 + place, label, art)
    canvas.text(MARGIN + 3, y + below + 21, note, DIM, _font(False, 8))
    return canvas.strips(cuts)


def small_icon(data):
    """The picture of an emulator at the size of an emoji."""
    picture = _trimmed(io.BytesIO(data))
    picture.thumbnail((128, 128), Image.LANCZOS)
    out = io.BytesIO()
    picture.save(out, "PNG", optimize=True)
    return out.getvalue()
