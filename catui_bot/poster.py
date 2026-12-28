"""The picture of what runs on a platform, drawn like a screen of CATui.

The colors, the waves, the glass and the tags follow src/ui of catui-plataform/catui.
"""
from functools import lru_cache
import io
import math
from PIL import Image, ImageDraw, ImageFont
from .config import ROOT

SCALE = 3
WIDTH, MARGIN, PAD, GAP = 440, 12, 7, 4
COLUMNS, CELL_HEIGHT, ICON = 3, 27, 20
RADIUS, SOFT = 5, 8

BACK, PATTERN, PANEL, PANEL_LIGHT, EDGE, TEXT, DIM, SHADOW = (
    0x0F1116, 0x161920, 0x1A1D25, 0x434854, 0xA3AABB, 0xF4F3F0, 0x8D93A3, 0x020306)
CREAM, INK = 0xFFFAF0, 0x2B1608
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


class _Canvas:
    def __init__(self, width, height, light):
        self.image = _waves(width, height, light)
        self.pen = ImageDraw.Draw(self.image)
        self.pen.fontmode = "1"  # the pixels of the font stay whole

    def put(self, picture, x, y):
        self.image.alpha_composite(picture, (x - SOFT, y - SOFT))

    def text(self, x, y, text, color, font):
        """y is the top of the capitals."""
        self.pen.text((x, y - font.getbbox("H")[1]), text.upper(), _rgb(color) if isinstance(color, int) else color, font)

    def fitted(self, x, y, room, text, color):
        """In the bold cut if it fits, else in the thin one, cut short as a last resort."""
        font = _font(True, 8)
        if _text_width(text, font) > room:
            font = _font(False, 8)
        while _text_width(text, font) > room:
            text = text.rstrip(".")[:-1].rstrip() + "..."
        self.text(x, y, text, color, font)

    def tag(self, x, y, text, color):
        width = _text_width(text, _font(True, 8)) + 9
        for inset, radius, fill in ((0, 4, _mix(color, CREAM, 0.35)), (1, 3, _rgb(color))):
            w, h = width - 2 * inset, 9 - 2 * inset
            for j in range(h):
                for i in range(w):
                    if _in_round(i, j, w, h, radius):
                        self.image.putpixel((x + inset + i, y + inset + j), (*fill, 255))
        self.pen.line((x + 3, y + 1, x + width - 4, y + 1), _mix(color, CREAM, 0.25))
        self.text(x + 5, y + 3, text, _mix(color, INK, 0.55), _font(True, 8))
        self.text(x + 5, y + 2, text, CREAM, _font(True, 8))
        return width


def _icon(data):
    """Any picture as a small one in whole pixels."""
    picture = Image.open(io.BytesIO(data)).convert("RGBA")
    picture = picture.crop(picture.getbbox())
    scale = ICON / max(picture.size)
    return picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))), Image.LANCZOS)


def _section_height(entries):
    rows = -(-len(entries) // COLUMNS)
    return 2 * PAD + rows * CELL_HEIGHT + (rows - 1) * GAP


def draw_poster(name, details, color, sections, icons):
    """A PNG. sections: [(title, [(emulator, key of the icon, [(tag, color)])])]; icons: key -> picture file."""
    header = 50
    height = MARGIN + header + sum(18 + _section_height(entries) for _, entries in sections) + MARGIN + 11
    canvas = _Canvas(WIDTH, height, color)

    canvas.image.alpha_composite(Image.open(ROOT / "assets/logo.png").convert("RGBA"), (MARGIN - 1, MARGIN - 5))
    big, small, thin = _font(True, 16), _font(True, 8), _font(False, 8)
    box = max(_text_width(name, big), _text_width(details, thin)) + 24
    x, y = WIDTH - MARGIN - box, MARGIN
    canvas.put(_panel(box, 38), x, y)
    canvas.put(_light(box, 38), x, y)
    canvas.text(x + 12, y + 9, name, TEXT, big)
    canvas.text(x + 12, y + 25, details, DIM, thin)

    y = MARGIN + header - 4
    cell = (WIDTH - 2 * MARGIN - 2 * PAD - (COLUMNS - 1) * GAP) // COLUMNS
    for title, entries in sections:
        canvas.text(MARGIN + 3, y + 5, title, ACCENT, small)
        y += 14
        tall = _section_height(entries)
        canvas.put(_panel(WIDTH - 2 * MARGIN, tall), MARGIN, y)
        for index in range(-(-len(entries) // COLUMNS) * COLUMNS):
            cx = MARGIN + PAD + index % COLUMNS * (cell + GAP)
            cy = y + PAD + index // COLUMNS * (CELL_HEIGHT + GAP)
            canvas.put(_cell(cell, CELL_HEIGHT), cx, cy)
            if index >= len(entries):
                middle = cx + cell // 2, cy + CELL_HEIGHT // 2
                for i, j in ((3, 0), (0, 3)):
                    canvas.pen.line((middle[0] - i, middle[1] - j, middle[0] + i, middle[1] + j), _rgb(PANEL_LIGHT))
                continue
            emulator, key, tags = entries[index]
            if key in icons:
                icon = _icon(icons[key])
                canvas.image.alpha_composite(icon, (cx + 5 + (ICON - icon.width) // 2, cy + (CELL_HEIGHT - icon.height) // 2))
            left = cx + ICON + 11
            canvas.fitted(left, cy + 6, cell - ICON - 14, emulator, TEXT)
            for tag, tag_color in tags:
                left += canvas.tag(left, cy + 14, tag, tag_color) + 2
        y += tall + 4
    canvas.text(MARGIN + 3, y + 5, "No keys or BIOS bundled", DIM, thin)

    out = io.BytesIO()
    canvas.image.convert("RGB").resize((WIDTH * SCALE, height * SCALE), Image.NEAREST).save(out, "PNG", optimize=True)
    return out.getvalue()
