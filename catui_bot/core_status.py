"""The consoles CATui runs and with what, from the catalog of the store."""
from dataclasses import dataclass, field
import difflib
import hashlib
from pathlib import Path
import re
from . import poster
from .config import CATUI_REPO, STORE_REPO

KINDS = {"cores": "Libretro", "seamless": "Seamless"}
NOTE = "No keys or BIOS bundled"

# (label, name, name of the drawing), a family on each row; those not in the store are faded
CONSOLES = (
    ("PS1", "PlayStation", "ps1"), ("PS2", "PlayStation 2", "ps2"), ("PS3", "PlayStation 3", "ps3"), ("PS4", "PlayStation 4", "ps4"),
    ("PS5", "PlayStation 5", "ps5"), ("PSP", "PlayStation Portable", "psp"), ("VITA", "PlayStation Vita", "vita"),
    ("NES", "Nintendo Entertainment System", "nes"), ("SNES", "Super Nintendo", "snes"), ("N64", "Nintendo 64", "n64"),
    ("GC", "Nintendo GameCube", "gc"), ("WII", "Nintendo Wii", "wii"), ("WII U", "Nintendo Wii U", "wiiu"), ("SWITCH", "Nintendo Switch", "switch"),
    ("SWITCH 2", "Nintendo Switch 2", "switch"), ("GB", "Nintendo Game Boy", "gb"), ("GBC", "Nintendo Game Boy Color", "gbc"),
    ("GBA", "Nintendo Game Boy Advance", "gba"), ("NDS", "Nintendo DS", "nds"), ("3DS", "Nintendo 3DS", "3ds"), ("VB", "Virtual Boy", "vb"),
    ("SMS", "Sega Master System", "sms"), ("MD", "Sega Mega Drive", "md"), ("SCD", "Sega CD", "scd"), ("32X", "Sega 32X", "32x"),
    ("SATURN", "Sega Saturn", "saturn"), ("DC", "Sega Dreamcast", "dc"), ("GG", "Sega Game Gear", "gg"),
    ("XBOX", "Xbox", "xbox"), ("XBOX 360", "Xbox 360", "x360"), ("ATARI", "Atari 2600", "atari2600"), ("NEO GEO", "Neo Geo", "neogeo"),
    ("NGPC", "Neo Geo Pocket Color", "ngpc"), ("PCE", "PC Engine", "pce"), ("3DO", "3DO", "3do"),
)
# systems of the store that are not one of the labels
STORE_SYSTEMS = {"GAMECUBE / WII": ("GC", "WII"), "MEGA DRIVE": ("MD",), "DREAMCAST": ("DC",)}
# files that say an emulator also runs a console the store does not list for it
EXTENSIONS = {"gb": "GB", "gbc": "GBC"}
# other names people type
ALIASES = {"psx": "PS1", "ds": "NDS", "famicom": "NES", "superfamicom": "SNES", "genesis": "MD", "ns": "SWITCH", "turbografx": "PCE"}
POSTER_NAME = re.compile(r"catui-[a-z0-9_-]+-[0-9a-f]{12}\.png")


@dataclass
class Emulator:
    id: str
    title: str
    description: str
    icon: tuple  # (repository, path, sha)
    consoles: list = field(default_factory=list)  # labels
    systems: dict = field(default_factory=dict)  # windows -> [Libretro, Seamless]


def _key(text):
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _icon(item, name, files):
    path = f"store/{item['platform']}/{item['architecture']}/{item['category']}/{name}/{item.get('iconFile') or ''}"
    if path.lower().endswith(".png") and path in files:
        return (STORE_REPO, path, files[path])
    # an SVG cannot be drawn here, and CATui has a picture of these
    return (CATUI_REPO, f"assets/cores/big/{name}.png", "")


class Board:
    """What is in the store. files: path in the store -> sha."""

    def __init__(self, catalog, release, files):
        self.version = release["tag"].removeprefix("v") if release else "dev"
        self.emulators = {}
        labels = [label for label, _, _ in CONSOLES]
        for item in catalog["items"]:
            if item["category"] not in KINDS:
                continue
            name = item["id"].removesuffix("_standalone")
            icon = _icon(item, name, files)
            emulator = self.emulators.setdefault(name, Emulator(name, item["title"], item.get("description") or "", icon))
            if not emulator.icon[2]:
                emulator.icon = icon
            system = item["system"].upper()
            extra = [label for extension, label in EXTENSIONS.items() if extension in (item.get("extensions") or ())]
            for label in (*STORE_SYSTEMS.get(system, (system,)), *extra):
                if label not in emulator.consoles:
                    emulator.consoles.append(label)
                if label not in labels:
                    labels.append(label)
            kinds = emulator.systems.setdefault(item["platform"], [])
            if KINDS[item["category"]] not in kinds:
                kinds.append(KINDS[item["category"]])
        known = {label: (name, art) for label, name, art in CONSOLES}
        # a console that is new in the store still shows up, at the end and without a drawing
        self.consoles = [(label, *known.get(label, (label.title(), ""))) for label in labels]
        self.emulators = dict(sorted(self.emulators.items(), key=lambda pair: pair[1].title.lower()))
        assets = release["assets"] if release else []
        # systems of the store that are not in the release yet
        self.unreleased = [system for system in poster.SYSTEMS if any(system in emulator.systems for emulator in self.emulators.values())
                           and not any(system in asset.lower() for asset in assets)]

    def name_of(self, label):
        return next((name for known, name, _ in self.consoles if known == label), label)

    def of_console(self, label):
        return [emulator for emulator in self.emulators.values() if label in emulator.consoles]

    def icons(self):
        return {emulator.icon for emulator in self.emulators.values()}

    @property
    def note(self):
        return " // ".join([NOTE, *(f"{system} in development" for system in self.unreleased)])

    @property
    def filename(self):
        """With what the picture and the menu are made of, so different ones have another name."""
        made_of = repr([self.version, self.note, self.consoles, list(self.emulators.values())]).encode()
        made_of += b"".join(Path(file).read_bytes() for file in (poster.__file__, __file__))
        return f"catui-consoles-{hashlib.sha256(made_of).hexdigest()[:12]}.png"

    @property
    def description(self):
        """The picture in words, for who cannot see it."""
        ready = [name for label, name, _ in self.consoles if self.of_console(label)]
        return f"CATui {self.version} runs {len(ready)} consoles: {', '.join(ready)}."[:1024]

    def draw(self, pictures):
        """pictures: icon -> its file."""
        tiles = []
        for label, _, art in self.consoles:
            emulators = self.of_console(label)
            systems = {system for emulator in emulators for system in emulator.systems}
            tiles.append((label, art, systems, [pictures.get(emulator.icon) for emulator in emulators]))
        return poster.draw_consoles(self.version, self.note, tiles)

    def search(self, text):
        """(labels of the consoles meant, emulators) for something typed."""
        wanted = _key(text)
        titles = {_key(emulator.title): emulator for emulator in self.emulators.values()}
        names = {label: (_key(label), _key(name)) for label, name, _ in self.consoles}
        exact = [label for label, known in names.items() if wanted in known]
        if exact:
            return exact, self.of_console(exact[0])
        if wanted in titles:
            return [], [titles[wanted]]
        if ALIASES.get(wanted) in names:
            return [ALIASES[wanted]], self.of_console(ALIASES[wanted])
        if len(wanted) < 2:
            return [], []
        labels = [label for label, known in names.items() if any(wanted in name for name in known)]
        found = [emulator for title, emulator in titles.items() if wanted in title]
        found += [emulator for label in labels for emulator in self.of_console(label) if emulator not in found]
        if not found and not labels:
            found = [titles[close] for close in difflib.get_close_matches(wanted, titles, 3, 0.6)]
        return labels, list({emulator.id: emulator for emulator in found}.values())


def is_poster(components):
    """The name of the file of a message with a picture of these, of any version, or an empty text."""
    for component in components:
        for item in getattr(component, "items", ()):
            match = POSTER_NAME.search(item.media.url)
            if match:
                return match.group(0)
        found = is_poster(getattr(component, "children", ()))
        if found:
            return found
    return ""
