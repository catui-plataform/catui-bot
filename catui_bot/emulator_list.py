"""The button under the pictures of the consoles, that opens the list of the emulators. Anyone in the server can use it."""
import logging
import discord
from discord import ui
from .poster import SYSTEMS

log = logging.getLogger("catui")

# of all the text of a window; it also takes five parts at most
MOST_TEXT, MOST_PARTS = 4000, 5


def _full(board, emulator, emoji):
    consoles = ", ".join(board.name_of(label) for label in emulator.consoles)
    systems = ", ".join(system.capitalize() for system in SYSTEMS if system in emulator.systems)
    return f"{emoji} **{emulator.title}**\n-# {consoles} // {systems}".strip()


def _short(board, emulator, emoji):
    return f"{emoji} {emulator.title} - {', '.join(emulator.consoles)}".strip()


def list_texts(board, emojis):
    """A text for each family, in fewer words when the full ones do not fit. emojis: icon -> emoji."""
    families = board.by_family()[:MOST_PARTS]
    for line in (_full, _short):
        texts = [f"### {family}\n" + "\n".join(line(board, emulator, emojis.get(emulator.icon, "")) for emulator in emulators)
                 for family, emulators in families]
        if sum(map(len, texts)) <= MOST_TEXT:
            return texts
    # not even the short ones: as many as fit of each family
    room, texts = MOST_TEXT // len(families), []
    for family, emulators in families:
        text = f"### {family}"
        for index, emulator in enumerate(emulators):
            following = "\n" + _short(board, emulator, "")
            if len(text) + len(following) > room - 20:
                text += f"\n-# +{len(emulators) - index} more"
                break
            text += following
        texts.append(text)
    return texts


class EmulatorList(ui.Modal, title="Emulators"):
    def __init__(self, board, emojis):
        super().__init__()
        for text in list_texts(board, emojis):
            self.add_item(ui.TextDisplay(text))

    async def on_submit(self, interaction):
        # Discord always puts a button to send; here it only closes
        await interaction.response.defer()

    async def on_error(self, interaction, error):
        log.warning("Emulator list failed: %s", type(error).__name__)


class _ListButton(ui.Button):
    def __init__(self, bot):
        super().__init__(custom_id="catui:emulators", label="All emulators", style=discord.ButtonStyle.secondary)
        self.bot = bot

    async def callback(self, interaction):
        # a window can only be the first answer and within three seconds, so there is no time to read the store here
        if self.bot.board:
            await interaction.response.send_modal(EmulatorList(*self.bot.board))
        else:
            await interaction.response.send_message("The bot is starting. Try again in a minute.", ephemeral=True)


class StatusView(ui.LayoutView):
    """Without pictures it only answers to the button of messages from before the bot started."""

    def __init__(self, bot, pages=()):
        super().__init__(timeout=None)
        for filename, _, words in pages:
            self.add_item(ui.MediaGallery(discord.MediaGalleryItem(f"attachment://{filename}", description=words)))
        self.add_item(ui.ActionRow(_ListButton(bot)))

    async def on_error(self, interaction, error, item):
        log.warning("Emulator list failed: %s", type(error).__name__)
