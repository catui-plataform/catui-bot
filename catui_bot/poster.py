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
COLUMNS, TILE_HEIGHT = 7, 70
TILE = (WIDTH - 2 * MARGIN - 2 * PAD - (COLUMNS - 1) * GAP) // COLUMNS
# Discord fits a picture in a box of 12 by 7, so they all have that shape to be shown as large as they can and the same size
PICTURE_HEIGHT = 256
FIRST_ROWS, OTHER_ROWS = 2, 3
# the pile of emulators: each one covers half of the one before
CHIP, STEP, MOST_CHIPS = 16, 8, 4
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

    def pictures(self):
        """PNGs of the canvas, cut in pictures."""
        out = self.image.resize((self.image.width * SCALE, self.image.height * SCALE), Image.NEAREST)
        for picture, x, y in self.fine:
            out.alpha_composite(picture, (x, y))
        out, files = out.convert("RGB"), []
        for top in range(0, out.height, PICTURE_HEIGHT * SCALE):
            data = io.BytesIO()
            out.crop((0, top, out.width, top + PICTURE_HEIGHT * SCALE)).save(data, "PNG", optimize=True)
            files.append(data.getvalue())
        return files


def _draw_tile(canvas, x, y, label, art, systems, pictures):
    """A console; one without emulators is faded, only its drawing and its name."""
    ready = bool(pictures)
    glass = _cell(TILE, TILE_HEIGHT)
    if not ready:
        glass = glass.copy()
        glass.putalpha(glass.getchannel("A").point(lambda value: value // 3))
    canvas.put(glass, x, y)
    top = y if ready else y + 14
    if art:
        canvas.icon(_asset(f"consoles/{art}.png"), x + (TILE - 42) / 2, top + 4, 42, 24, 1 if ready else 0.28, gray=not ready)
    font = _font(_text_width(label, _font(True, 8)) <= TILE - 3, 8)
    canvas.text(x + (TILE - _text_width(label, font) + 1) // 2, top + 31, label, TEXT if ready else PANEL_LIGHT, font)
    if not ready:
        return
    canvas.pile(x + TILE / 2, y + 39, pictures)
    canvas.pen.line((x + 6, y + 57, x + TILE - 7, y + 57), _rgb(0x262A34))
    for place, system in enumerate(SYSTEMS):
        canvas.icon(_asset(f"systems/{system}.png"), x + (TILE - 39) / 2 + place * 15, y + 59.5, 9, 8, 0.95 if system in systems else 0.13)


def _draw_header(canvas, version):
    big, small, thin = _font(True, 16), _font(True, 8), _font(False, 8)
    canvas.image.alpha_composite(Image.open(ROOT / "assets/logo.png").convert("RGBA"), (MARGIN - 1, MARGIN))
    box = _text_width(version, big) + 24
    x, y = WIDTH - MARGIN - box, MARGIN + 9
    canvas.put(_panel(box, 30), x, y)
    canvas.put(_light(box, 30), x, y)
    canvas.text(x + 12, y + 10, version, TEXT, big)
    y = MARGIN + HEADER + 8
    canvas.text(MARGIN + 3, y, "Consoles", ACCENT, small)
    x = WIDTH - MARGIN - 3
    for system in reversed(SYSTEMS):
        x -= _text_width(system, thin)
        canvas.text(x, y, system, DIM, thin)
        x -= 12
        canvas.icon(_asset(f"systems/{system}.png"), x, y - 2, 9, 9, 0.75)
        x -= 9


def split(consoles):
    """The consoles of each picture. The first one has fewer, for its header."""
    first, each = FIRST_ROWS * COLUMNS, OTHER_ROWS * COLUMNS
    return [consoles[:first], *(consoles[index:index + each] for index in range(first, len(consoles), each))]


def draw_consoles(version, note, consoles):
    """PNGs of the same size to show one under the other.

    consoles: [(label, name of its drawing, systems, [picture file of an emulator, or None])]; without emulators it is faded.
    """
    pages = split(consoles)
    canvas = _Canvas(WIDTH, PICTURE_HEIGHT * len(pages), ACCENT)
    _draw_header(canvas, version)
    pictures = {data: _trimmed(io.BytesIO(data)) for _, _, _, files in consoles for data in files if data}
    left = (WIDTH - COLUMNS * TILE - (COLUMNS - 1) * GAP) // 2
    for page, tiles in enumerate(pages):
        top = page * PICTURE_HEIGHT + (MARGIN + HEADER + 18 if page == 0 else 8)
        rows = -(-len(tiles) // COLUMNS)
        canvas.put(_panel(WIDTH - 2 * MARGIN, 2 * PAD + rows * TILE_HEIGHT + (rows - 1) * GAP), MARGIN, top)
        for index, (label, art, systems, files) in enumerate(tiles):
            _draw_tile(canvas, left + index % COLUMNS * (TILE + GAP), top + PAD + index // COLUMNS * (TILE_HEIGHT + GAP),
                       label, art, systems, [pictures.get(data) for data in files])
    canvas.text(MARGIN + 3, canvas.image.height - 11, note, DIM, _font(False, 8))
    return canvas.pictures()


def small_icon(data):
    """The picture of an emulator at the size of an emoji."""
    picture = _trimmed(io.BytesIO(data))
    picture.thumbnail((128, 128), Image.LANCZOS)
    out = io.BytesIO()
    picture.save(out, "PNG", optimize=True)
    return out.getvalue()
