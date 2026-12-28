"""The picture of what runs on a platform, drawn like a screen of CATui.

The colors, the waves, the glass and the tags follow src/ui of catui-plataform/catui.
"""
from functools import lru_cache
import io
import math
import re
from PIL import Image, ImageDraw, ImageFont
from .config import ROOT

SCALE = 3
WIDTH, MARGIN, PAD, GAP = 440, 12, 7, 4
COLUMNS, CELL_HEIGHT, LARGEST_ICON, HEADER = 3, 27, 42, 50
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


def _lines(text, room, two):
    """The name in the bold cut, in two lines if there is room for them; else in the thin one, cut short as a last resort."""
    bold, thin = _font(True, 8), _font(False, 8)
    if _text_width(text, bold) <= room:
        return [text], bold
    if two:
        # split where the two lines are the most alike
        splits = [[text[:match.end()].rstrip(), text[match.end():]] for match in re.finditer(r"[ -]", text)]
        widest = [max(_text_width(line, bold) for line in lines) for lines in splits]
        if splits and min(widest) <= room:
            return splits[widest.index(min(widest))], bold
    while _text_width(text, thin) > room:
        text = text.rstrip(".")[:-1].rstrip() + "..."
    return [text], thin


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

    def entry(self, x, y, width, height, emulator, icon, size, tags):
        """An emulator in its cell: the icon, and beside it the name over the tags."""
        if icon:
            self.image.alpha_composite(icon, (x + 5 + (size - icon.width) // 2, y + (height - icon.height) // 2))
        x += size + 11
        lines, font = _lines(emulator, width - size - 14, two=height >= 36)
        y += (height - 8 * len(lines) - 8) // 2
        for line in lines:
            self.text(x, y, line, TEXT, font)
            y += 8
        for tag, color in tags:
            x += self.tag(x, y, tag, color) + 2

    def plus(self, x, y):
        for i, j in ((3, 0), (0, 3)):
            self.pen.line((x - i, y - j, x + i, y + j), _rgb(PANEL_LIGHT))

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


def _icon(data, size):
    """Any picture as a small one in whole pixels, never made larger."""
    picture = Image.open(io.BytesIO(data)).convert("RGBA")
    picture = picture.crop(picture.getbbox())
    scale = min(1, size / max(picture.size))
    return picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))), Image.LANCZOS)


def _rows(entries):
    return -(-len(entries) // COLUMNS)


def _around_cells(sections):
    """The height of everything but the cells."""
    return MARGIN + HEADER + sum(18 + 2 * PAD + (_rows(entries) - 1) * GAP for _, entries in sections) + MARGIN + 11


def natural_height(sections):
    """With the smallest cells. A poster can be drawn taller, never shorter."""
    return _around_cells(sections) + CELL_HEIGHT * sum(_rows(entries) for _, entries in sections)


def draw_poster(name, details, color, sections, icons, height):
    """A PNG. sections: [(title, [(emulator, key of the icon, [(tag, color)])])]; icons: key -> picture file."""
    # the cells grow to fill the height, the first rows taking the pixels that are left
    total = sum(_rows(entries) for _, entries in sections)
    tall, spare = divmod(height - _around_cells(sections), total)
    heights = [tall + (row < spare) for row in range(total)]
    size = min(tall - 7, LARGEST_ICON)
    canvas = _Canvas(WIDTH, height, color)

    canvas.image.alpha_composite(Image.open(ROOT / "assets/logo.png").convert("RGBA"), (MARGIN - 1, MARGIN - 5))
    big, small, thin = _font(True, 16), _font(True, 8), _font(False, 8)
    box = max(_text_width(name, big), _text_width(details, thin)) + 24
    x, y = WIDTH - MARGIN - box, MARGIN
    canvas.put(_panel(box, 38), x, y)
    canvas.put(_light(box, 38), x, y)
    canvas.text(x + 12, y + 9, name, TEXT, big)
    canvas.text(x + 12, y + 25, details, DIM, thin)

    y = MARGIN + HEADER - 4
    cell = (WIDTH - 2 * MARGIN - 2 * PAD - (COLUMNS - 1) * GAP) // COLUMNS
    for title, entries in sections:
        canvas.text(MARGIN + 3, y + 5, title, ACCENT, small)
        y += 14
        rows, heights = heights[:_rows(entries)], heights[_rows(entries):]
        canvas.put(_panel(WIDTH - 2 * MARGIN, 2 * PAD + sum(rows) + (len(rows) - 1) * GAP), MARGIN, y)
        y += PAD
        for row, tall in enumerate(rows):
            for column in range(COLUMNS):
                x = MARGIN + PAD + column * (cell + GAP)
                canvas.put(_cell(cell, tall), x, y)
                index = row * COLUMNS + column
                if index < len(entries):
                    emulator, key, tags = entries[index]
                    canvas.entry(x, y, cell, tall, emulator, _icon(icons[key], size) if key in icons else None, size, tags)
                else:
                    canvas.plus(x + cell // 2, y + tall // 2)
            y += tall + GAP
        y += PAD - GAP + 4
    canvas.text(MARGIN + 3, y + 5, "No keys or BIOS bundled", DIM, thin)

    out = io.BytesIO()
    canvas.image.convert("RGB").resize((WIDTH * SCALE, height * SCALE), Image.NEAREST).save(out, "PNG", optimize=True)
    return out.getvalue()
