"""The consoles CATui runs and with what, from the catalog of the store."""
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import re
from . import poster
from .config import CATUI_REPO, STORE_REPO

KINDS = {"cores": "Libretro", "seamless": "Seamless"}
NOTE = "No keys or BIOS bundled"
NOTICE = f"-# Updated automatically from the [CATui store](https://github.com/{STORE_REPO})"

# family -> (label, name, name of the drawing), in rows of seven; those not in the store are faded
FAMILIES = {
    "PlayStation": (
        ("PS1", "PlayStation", "ps1"), ("PS2", "PlayStation 2", "ps2"), ("PS3", "PlayStation 3", "ps3"), ("PS4", "PlayStation 4", "ps4"),
        ("PS5", "PlayStation 5", "ps5"), ("PSP", "PlayStation Portable", "psp"), ("VITA", "PlayStation Vita", "vita"),
    ),
    "Nintendo": (
        ("NES", "Nintendo Entertainment System", "nes"), ("SNES", "Super Nintendo", "snes"), ("N64", "Nintendo 64", "n64"),
        ("GC", "Nintendo GameCube", "gc"), ("WII", "Nintendo Wii", "wii"), ("WII U", "Nintendo Wii U", "wiiu"),
        ("SWITCH", "Nintendo Switch", "switch"), ("SWITCH 2", "Nintendo Switch 2", "switch"), ("GB", "Nintendo Game Boy", "gb"),
        ("GBC", "Nintendo Game Boy Color", "gbc"), ("GBA", "Nintendo Game Boy Advance", "gba"), ("NDS", "Nintendo DS", "nds"),
        ("3DS", "Nintendo 3DS", "3ds"), ("VB", "Virtual Boy", "vb"),
    ),
    "Sega": (
        ("SMS", "Sega Master System", "sms"), ("MD", "Sega Mega Drive", "md"), ("SCD", "Sega CD", "scd"), ("32X", "Sega 32X", "32x"),
        ("SATURN", "Sega Saturn", "saturn"), ("DC", "Sega Dreamcast", "dc"), ("GG", "Sega Game Gear", "gg"),
    ),
    "Others": (
        ("XBOX", "Xbox", "xbox"), ("XBOX 360", "Xbox 360", "x360"), ("ATARI", "Atari 2600", "atari2600"), ("NEO GEO", "Neo Geo", "neogeo"),
        ("NGPC", "Neo Geo Pocket Color", "ngpc"), ("PCE", "PC Engine", "pce"), ("3DO", "3DO", "3do"),
    ),
}
CONSOLES = [(label, name, art, family) for family, consoles in FAMILIES.items() for label, name, art in consoles]
# systems of the store that are not one of the labels
STORE_SYSTEMS = {"GAMECUBE / WII": ("GC", "WII"), "MEGA DRIVE": ("MD",), "DREAMCAST": ("DC",)}
# files that say an emulator also runs a console the store does not list for it
EXTENSIONS = {"gb": "GB", "gbc": "GBC"}
POSTER_NAME = re.compile(r"catui-[a-z0-9_-]+-[0-9a-f]{12}\.png")


@dataclass
class Emulator:
    id: str
    title: str
    description: str
    icon: tuple  # (repository, path, sha)
    consoles: list = field(default_factory=list)  # labels
    systems: dict = field(default_factory=dict)  # windows -> [Libretro, Seamless]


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
        labels = [label for label, _, _, _ in CONSOLES]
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
        known = {label: details for label, *details in CONSOLES}
        # a console that is new in the store still shows up, at the end and without a drawing
        self.consoles = [(label, *known.get(label, (label.title(), "", "Others"))) for label in labels]
        self.emulators = dict(sorted(self.emulators.items(), key=lambda pair: pair[1].title.lower()))
        assets = release["assets"] if release else []
        # systems of the store that are not in the release yet
        self.unreleased = [system for system in poster.SYSTEMS if any(system in emulator.systems for emulator in self.emulators.values())
                           and not any(system in asset.lower() for asset in assets)]

    def name_of(self, label):
        return next((name for known, name, _, _ in self.consoles if known == label), label)

    def of_console(self, label):
        return [emulator for emulator in self.emulators.values() if label in emulator.consoles]

    def icons(self):
        return {emulator.icon for emulator in self.emulators.values()}

    @property
    def note(self):
        return " // ".join([NOTE, *(f"{system} in development" for system in self.unreleased)])

    def by_family(self):
        """[(family, emulators)] in alphabetical order, each emulator once, in the family of its first console."""
        family_of = {label: family for label, _, _, family in self.consoles}
        families = {}
        for emulator in self.emulators.values():
            families.setdefault(family_of[emulator.consoles[0]], []).append(emulator)
        return sorted(families.items(), key=lambda pair: (pair[0] == "Others", pair[0]))

    @property
    def filename(self):
        """Of the first picture, with what they are made of, so different ones have another name."""
        made_of = repr([self.version, self.note, self.consoles, list(self.emulators.values())]).encode()
        made_of += b"".join(Path(file).read_bytes() for file in (poster.__file__, __file__))
        return f"catui-consoles-{hashlib.sha256(made_of).hexdigest()[:12]}.png"

    def draw(self, pictures):
        """[(file name, PNG, the picture in words)]. pictures: icon -> its file."""
        consoles = []
        for label, _, art, _ in self.consoles:
            emulators = self.of_console(label)
            systems = {system for emulator in emulators for system in emulator.systems}
            consoles.append((label, art, systems, [pictures.get(emulator.icon) for emulator in emulators]))
        pages = []
        for index, (png, shown) in enumerate(zip(poster.draw_consoles(self.version, self.note, consoles), poster.split(consoles))):
            filename = self.filename if index == 0 else self.filename.replace(".png", f"-{index + 1}.png")
            ready = [self.name_of(label) for label, _, _, files in shown if files]
            missing = [self.name_of(label) for label, _, _, files in shown if not files]
            words = f"CATui {self.version} runs: {', '.join(ready)}." + (f" Not yet: {', '.join(missing)}." if missing else "")
            pages.append((filename, png, words[:1024]))
        return pages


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
