"""The card of each platform with its cores and emulators, from the catalog of the store."""
from discord import ui
from .config import CATUI_REPO, STORE_REPO
from .release_notes import release_url

PLATFORMS = {"windows": ("Windows", 0x3B9CF0), "linux": ("Linux", 0xF5C542), "android": ("Android", 0x3DDC84)}
SECTIONS = {"cores": "Libretro", "seamless": "Seamless"}
NOTE = "No keys or BIOS bundled"

# system in the store -> name in the list, in the order they are shown
SYSTEMS = {
    "PS1": "PS1", "PS2": "PS2", "PSP": "PSP", "PS3": "PS3", "PS4": "PS4",
    "NES": "NES", "SNES": "SNES", "N64": "N64", "GBA": "GBA", "GameCube / Wii": "GC/Wii", "NDS": "DS", "3DS": "3DS",
    "Wii U": "Wii U", "Switch": "Switch", "Switch 2": "Switch 2",
    "Mega Drive": "MDrive", "Dreamcast": "DreamC",
}
ORDER = {system.upper(): (place, name) for place, (system, name) in enumerate(SYSTEMS.items())}
NAME_WIDTH = max(map(len, SYSTEMS.values()))


def core_name(item):
    """The same for the core and the standalone emulator, which share the icon."""
    return item["id"].removesuffix("_standalone")


def listed(catalog):
    return [item for item in catalog["items"] if item["category"] in SECTIONS]


def _entries(items, icons):
    # a console that is new in the store still shows up, at the end and under its own name
    placed = [(*ORDER.get(item["system"].upper(), (len(ORDER), item["system"])), item) for item in items]
    lines = []
    for _, name, item in sorted(placed, key=lambda entry: entry[:2]):
        icon = icons.get(core_name(item))
        lines.append(f"`{name:<{NAME_WIDTH}}` " + (f"{icon} " if icon else "") + item["title"])
    return "\n".join(lines)


def status_cards(catalog, release, icons):
    """A card for each platform of the store. icons: core name -> emoji."""
    targets = {}
    for item in listed(catalog):
        targets.setdefault((item["platform"], item["architecture"]), []).append(item)
    order = list(PLATFORMS)
    cards = []
    for platform, architecture in sorted(targets, key=lambda key: (order.index(key[0]) if key[0] in order else len(order), key)):
        name, color = PLATFORMS.get(platform, (platform.capitalize(), 0x95A5A6))
        # the release may not have this platform
        released = release and any(platform in asset.lower() for asset in release["assets"])
        build = f"Build {release['tag'].removeprefix('v')}" if released else "In development"
        card = ui.Container(ui.TextDisplay(f"## CATui for {name}\n-# {build} // {architecture}"), accent_color=color)
        for category, title in SECTIONS.items():
            items = [item for item in targets[platform, architecture] if item["category"] == category]
            if items:
                card.add_item(ui.Separator()).add_item(ui.TextDisplay(f"### {title}"))
                card.add_item(ui.Separator(visible=False)).add_item(ui.TextDisplay(_entries(items, icons)))
        buttons = ui.ActionRow()
        if released:
            buttons.add_item(ui.Button(label="Download", url=release_url(release["tag"])))
        buttons.add_item(ui.Button(label="Store", url=f"https://github.com/{STORE_REPO}/tree/main/store/{platform}/{architecture}"))
        card.add_item(ui.Separator()).add_item(ui.TextDisplay(f"-# {NOTE}")).add_item(buttons)
        cards.append(ui.LayoutView(timeout=None).add_item(card))
    return cards


def card_contents(items):
    """The texts and links of a card, the same for one made here and one read from the channel."""
    contents = []
    for item in items:
        contents += [value.strip() for value in (getattr(item, "content", None), getattr(item, "url", None)) if value]
        contents += card_contents(getattr(item, "children", ()))
    return contents


def card_platform(contents):
    """What tells the card of a platform from the others, or None for something else."""
    title, _, details = (contents[0] if contents else "").partition("\n")
    return (title, details.rpartition(" // ")[2]) if title.startswith("## CATui for ") else None


def icon_sources(item):
    """Where the icon of a core can be, as (repository, path); Discord takes no SVG."""
    sources = [(CATUI_REPO, f"assets/cores/big/{core_name(item)}.png")]
    icon = str(item.get("iconFile") or "")
    if icon.lower().endswith(".png") and "/" not in icon:
        folder = f"store/{item['platform']}/{item['architecture']}/{item['category']}/{core_name(item)}"
        sources.insert(0, (STORE_REPO, f"{folder}/{icon}"))
    return sources
