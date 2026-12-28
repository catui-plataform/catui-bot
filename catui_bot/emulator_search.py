"""The menu and the search under the picture of the consoles. Anyone in the server can use them."""
import logging
import discord
from discord import ui
from .poster import SYSTEMS

log = logging.getLogger("catui")

COLOR = 0x4FD46E
MOST_OPTIONS, MOST_RESULTS = 25, 10
MENU, SEARCH = "catui:emulator", "catui:search"


def _consoles(board, emulator):
    return ", ".join(board.name_of(label) for label in emulator.consoles)


def _systems(board, emulator):
    return [(system, emulator.systems[system], system in board.unreleased) for system in SYSTEMS if system in emulator.systems]


def _emulator_card(board, emulator, emoji):
    lines = [f"## {emulator.title}", f"-# {_consoles(board, emulator)}"]
    if emulator.description:
        lines.append(emulator.description)
    text = ui.TextDisplay("\n".join(lines))
    card = ui.Container(accent_color=COLOR)
    card.add_item(ui.Section(text, accessory=ui.Thumbnail(emoji.url)) if emoji else text)
    card.add_item(ui.Separator())
    card.add_item(ui.TextDisplay("\n".join(
        f"**{system.capitalize()}**  {', '.join(kinds)}" + (" - in development" if unreleased else "")
        for system, kinds, unreleased in _systems(board, emulator))))
    return card


def answer(board, labels, emulators, emojis, typed=""):
    """What to answer to a choice or a search. emojis: icon -> emoji."""
    if len(emulators) == 1:
        card = _emulator_card(board, emulators[0], emojis.get(emulators[0].icon))
    else:
        if len(labels) == 1:
            title = board.name_of(labels[0])
        else:
            typed = discord.utils.escape_markdown(" ".join(typed.split())[:50])
            title = f"Results for {typed}" if typed else "Emulators"
        card = ui.Container(ui.TextDisplay(f"## {title}"), accent_color=COLOR)
        if emulators:
            lines = []
            for emulator in emulators[:MOST_RESULTS]:
                systems = ", ".join(system.capitalize() for system, _, _ in _systems(board, emulator))
                lines.append(f"{emojis.get(emulator.icon, '')} **{emulator.title}**\n-# {_consoles(board, emulator)} // {systems}".strip())
            if len(emulators) > MOST_RESULTS:
                lines.append(f"-# +{len(emulators) - MOST_RESULTS} more, try a longer name")
            card.add_item(ui.TextDisplay("\n".join(lines)))
        elif labels:
            card.add_item(ui.TextDisplay("Not in the store yet."))
        else:
            card.add_item(ui.TextDisplay("Nothing found. Try the name of an emulator or of a console, like `eden` or `ps2`."))
    return ui.LayoutView(timeout=None).add_item(card)


async def _reply(bot, interaction, find):
    """find: board -> (labels, emulators, what was typed)."""
    # answered right away and not in the queue of the bot: Discord only waits three seconds
    await interaction.response.defer(ephemeral=True, thinking=True)
    board, emojis = await bot.status_board()
    labels, emulators, typed = find(board)
    await interaction.followup.send(view=answer(board, labels, emulators, emojis, typed), ephemeral=True)


class _Menu(ui.Select):
    def __init__(self, bot, options):
        super().__init__(custom_id=MENU, placeholder="Pick an emulator", options=options)
        self.bot = bot

    async def callback(self, interaction):
        kind, _, chosen = self.values[0].partition(":")

        def find(board):
            if kind == "console":
                return [chosen], board.of_console(chosen), ""
            return [], [emulator for emulator in board.emulators.values() if emulator.id == chosen], ""
        await _reply(self.bot, interaction, find)


class _SearchButton(ui.Button):
    def __init__(self, bot):
        super().__init__(custom_id=SEARCH, label="Search", style=discord.ButtonStyle.success)
        self.bot = bot

    async def callback(self, interaction):
        await interaction.response.send_modal(SearchModal(self.bot))


class SearchModal(ui.Modal, title="Search"):
    text = ui.Label(text="Emulator or console", component=ui.TextInput(placeholder="eden, ps2, switch...", max_length=50))

    def __init__(self, bot):
        super().__init__()
        self.bot = bot

    async def on_submit(self, interaction):
        typed = self.text.component.value
        await _reply(self.bot, interaction, lambda board: (*board.search(typed), typed))

    async def on_error(self, interaction, error):
        log.warning("Emulator search failed: %s", type(error).__name__)


def _options(board, emojis):
    """The emulators, or the consoles when there are more than a menu takes."""
    if len(board.emulators) <= MOST_OPTIONS:
        return [discord.SelectOption(label=emulator.title[:100], value=f"emulator:{emulator.id}", emoji=emojis.get(emulator.icon),
                                     description=_consoles(board, emulator)[:100]) for emulator in board.emulators.values()]
    ready = [(label, name, board.of_console(label)) for label, name, _ in board.consoles if board.of_console(label)]
    return [discord.SelectOption(label=name[:100], value=f"console:{label}", emoji=emojis.get(emulators[0].icon),
                                 description=", ".join(emulator.title for emulator in emulators)[:100])
            for label, name, emulators in ready[:MOST_OPTIONS]]


class StatusView(ui.LayoutView):
    """Without a board it only answers to the controls of messages from before the bot started."""

    def __init__(self, bot, board=None, emojis=None):
        super().__init__(timeout=None)
        options = [discord.SelectOption(label="-")]
        if board:
            picture = discord.MediaGalleryItem(f"attachment://{board.filename}", description=board.description)
            self.add_item(ui.MediaGallery(picture))
            options = _options(board, emojis)
        if options:
            self.add_item(ui.ActionRow(_Menu(bot, options)))
        self.add_item(ui.ActionRow(_SearchButton(bot)))

    async def on_error(self, interaction, error, item):
        log.warning("Emulator search failed: %s", type(error).__name__)
