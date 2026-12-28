"""What runs on each platform, from the catalog of the store, as a poster."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from . import poster
from .config import CATUI_REPO, STORE_REPO

PLATFORMS = {"windows": ("Windows", 0x3B9CF0), "linux": ("Linux", 0xF5C542), "android": ("Android", 0x3DDC84)}
SECTIONS = {"cores": "Libretro", "seamless": "Seamless"}

# system in the store -> its tags, with the names and colors of CATui, in the order they are shown
SYSTEMS = {
    "PS1": [("PS1", 0x8A8F9C)], "PS2": [("PS2", 0x3F51B5)], "PSP": [("PSP", 0x4A4F63)],
    "PS3": [("PS3", 0x5D6B82)], "PS4": [("PS4", 0x2F6FD9)],
    "NES": [("NES", 0xD8433B)], "SNES": [("SNES", 0x8F7AD6)], "N64": [("N64", 0x3F9B4B)], "GBA": [("GBA", 0x5C6BD0)],
    "GAMECUBE / WII": [("GC", 0x6A55C9), ("WII", 0x4FA9C9)], "NDS": [("NDS", 0x8C8F98)], "3DS": [("3DS", 0xCE3B3B)],
    "WII U": [("WII U", 0x1FA2D9)], "SWITCH": [("SWITCH", 0xE4002B)], "SWITCH 2": [("SWITCH 2", 0xC8143C)],
    "MEGA DRIVE": [("MD", 0x2F7FD6)], "DREAMCAST": [("DC", 0xE8892A)],
}
ORDER = list(SYSTEMS)
POSTER_NAME = re.compile(r"catui-([a-z]+)-([a-z0-9_]+)-([0-9a-f]{12})\.png")


@dataclass(frozen=True)
class Status:
    platform: str
    architecture: str
    build: str
    sections: list  # [(title, rows, [(emulator, icon, tags)])], icon as (repository, path, sha)

    @property
    def name(self):
        return PLATFORMS.get(self.platform, (self.platform.capitalize(), 0))[0]

    @property
    def filename(self):
        """With what the poster is made of, so a different one has another name."""
        made_of = json.dumps([self.build, self.sections]).encode() + Path(poster.__file__).read_bytes()
        return f"catui-{self.platform}-{self.architecture}-{hashlib.sha256(made_of).hexdigest()[:12]}.png"

    @property
    def description(self):
        """The poster in words, for who cannot see it."""
        lists = [f"{title}: " + ", ".join(f"{emulator} ({'/'.join(tag for tag, _ in tags)})" for emulator, _, tags in entries)
                 for title, _, entries in self.sections if entries]
        return ". ".join([f"CATui for {self.name}, {self.build}, {self.architecture}", *lists])[:1024]

    def icons(self):
        return {icon for _, _, entries in self.sections for _, icon, _ in entries}

    def draw(self, pictures):
        """pictures: icon -> its file."""
        color = PLATFORMS.get(self.platform, ("", 0x8D93A3))[1]
        return poster.draw_poster(self.name, f"{self.build} // {self.architecture}", color, self.sections, pictures)


def _icon(item, files):
    name = item["id"].removesuffix("_standalone")
    path = f"store/{item['platform']}/{item['architecture']}/{item['category']}/{name}/{item.get('iconFile') or ''}"
    if path.lower().endswith(".png") and path in files:
        return (STORE_REPO, path, files[path])
    # an SVG cannot be drawn here, and CATui has a picture of these
    return (CATUI_REPO, f"assets/cores/big/{name}.png", "")


def _place(item):
    system = item["system"].upper()
    return (ORDER.index(system) if system in SYSTEMS else len(ORDER), system)


def platform_statuses(catalog, release, files):
    """One for each platform of the store. files: path in the store -> sha."""
    targets = {}
    for item in catalog["items"]:
        if item["category"] in SECTIONS:
            targets.setdefault((item["platform"], item["architecture"]), []).append(item)
    # the same rows on every platform, so all the posters have the same size
    rows = {category: max((poster.rows_for(sum(item["category"] == category for item in items)) for items in targets.values()), default=0)
            for category in SECTIONS}
    order = list(PLATFORMS)
    statuses = []
    for platform, architecture in sorted(targets, key=lambda key: (order.index(key[0]) if key[0] in order else len(order), key)):
        sections = []
        for category, title in SECTIONS.items():
            items = sorted((item for item in targets[platform, architecture] if item["category"] == category), key=_place)
            # a console that is new in the store still shows up, at the end and in gray
            entries = [(item["title"], _icon(item, files), SYSTEMS.get(item["system"].upper(), [(item["system"].upper(), 0x5D6B82)]))
                       for item in items]
            if rows[category]:
                sections.append((title, rows[category], entries))
        # the release may not have this platform
        released = release and any(platform in asset.lower() for asset in release["assets"])
        build = f"Build {release['tag'].removeprefix('v')}" if released else "In development"
        statuses.append(Status(platform, architecture, build, sections))
    return statuses


def posted_status(components):
    """(platform, architecture, file name) of a message with a poster, or None."""
    for component in components:
        for item in getattr(component, "items", ()):
            match = POSTER_NAME.search(item.media.url)
            if match:
                return match.group(1), match.group(2), match.group(0)
        # the cards of text that were here before the posters are edited into them
        match = re.match(r"## CATui for (\w+)\n.* // (\w+)$", getattr(component, "content", None) or "")
        if match:
            return match.group(1).lower(), match.group(2), ""
        found = posted_status(getattr(component, "children", ()))
        if found:
            return found
    return None
