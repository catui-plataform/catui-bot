import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from discord.components import _component_factory
from PIL import Image

from catui_bot import poster
from catui_bot.config import CATUI_REPO, ROOT, STORE_REPO, Config
from catui_bot.core_status import CONSOLES, Board, is_poster
from catui_bot.discord_app import Bot
from catui_bot.discord_io import DiscordRequestFailed
from catui_bot.emulator_list import MOST_TEXT, EmulatorList, StatusView, list_texts
from catui_bot.http import RemoteError

RELEASE = {"tag": "v1.0.1", "assets": ["CATui-1.0.1-linux.zip", "CATui-1.0.1-windows-unsigned.zip"]}


def picture(color="red"):
    out = io.BytesIO()
    Image.new("RGBA", (40, 30), color).save(out, "PNG")
    return out.getvalue()


def item(name, title, system, *, platform="windows", category="cores", architecture="x86_64", icon="icon.png", extensions=()):
    return {"id": name, "title": title, "system": system, "platform": platform, "category": category, "architecture": architecture,
            "iconFile": icon, "extensions": list(extensions), "description": f"{title} emulator."}


STORE = [
    item("eden", "Eden", "Switch"), item("eden_standalone", "Eden", "Switch", category="seamless"),
    item("eden_standalone", "Eden", "Switch", category="seamless", platform="linux"),
    item("eglantine_standalone", "Eglantine", "Switch 2", category="seamless"), item("lichii_standalone", "Lichii", "Switch 2", category="seamless"),
    item("dolphin", "Dolphin", "GameCube / Wii"), item("pcsx2", "PCSX2", "PS2"), item("shadps4", "shadPS4", "ps4"),
    item("mgba", "mGBA", "GBA", extensions=("gba", "gb", "gbc")), item("mgba", "mGBA", "GBA", platform="android", architecture="arm32"),
    item("genesis_plus_gx", "Genesis Plus GX", "Mega Drive"), item("ffmpeg", "FFmpeg", "", category="tools"),
]


def board(items=STORE, release=RELEASE, files=None):
    return Board({"items": list(items)}, release, files or {})


class BoardTests(unittest.TestCase):
    def test_emulators_and_consoles(self):
        full = board()
        self.assertEqual([emulator.title for emulator in full.emulators.values()],
                         ["Dolphin", "Eden", "Eglantine", "Genesis Plus GX", "Lichii", "mGBA", "PCSX2", "shadPS4"])
        self.assertEqual(full.emulators["eden"].systems, {"windows": ["Libretro", "Seamless"], "linux": ["Seamless"]})
        self.assertEqual(full.emulators["dolphin"].consoles, ["GC", "WII"])
        self.assertEqual(full.emulators["mgba"].consoles, ["GBA", "GB", "GBC"])
        self.assertEqual((full.version, full.unreleased, full.note), ("1.0.1", ["android"], "No keys or BIOS bundled // android in development"))
        self.assertEqual([(family, [emulator.title for emulator in emulators]) for family, emulators in full.by_family()],
                         [("Nintendo", ["Dolphin", "Eden", "Eglantine", "Lichii", "mGBA"]), ("PlayStation", ["PCSX2", "shadPS4"]), ("Sega", ["Genesis Plus GX"])])

    def test_every_console_has_its_drawing(self):
        self.assertEqual(len({label for label, _, _, _ in CONSOLES}), len(CONSOLES))
        for _, _, art, _ in CONSOLES:
            self.assertTrue((ROOT / f"assets/consoles/{art}.png").is_file(), art)

    def test_new_console_shows_up_at_the_end(self):
        full = board([*STORE, item("new", "New", "Jaguar")])
        self.assertEqual((full.consoles[-1], len(full.consoles)), (("JAGUAR", "Jaguar", "", "Others"), len(CONSOLES) + 1))
        self.assertEqual([emulator.title for emulator in full.of_console("JAGUAR")], ["New"])

    def test_icons(self):
        path = "store/windows/x86_64/seamless/rpcs3/icon"
        files = {f"{path}.svg": "a", f"{path}.png": "b"}
        for kind, icon in (("svg", (CATUI_REPO, "assets/cores/big/rpcs3.png", "")), ("png", (STORE_REPO, f"{path}.png", "b"))):
            full = board([item("rpcs3_standalone", "RPCS3", "PS3", category="seamless", icon=f"icon.{kind}")], files=files)
            self.assertEqual(full.icons(), {icon})

    def test_name_of_the_file_follows_what_is_in_it(self):
        names = [board(), board(), board(release=None), board(STORE[1:]), board(files={"store/windows/x86_64/cores/pcsx2/icon.png": "a"})]
        self.assertRegex(names[0].filename, r"^catui-consoles-[0-9a-f]{12}\.png$")
        self.assertEqual(names[0].filename, names[1].filename)
        self.assertEqual(len({full.filename for full in names}), 4)


class PictureTests(unittest.TestCase):
    def test_pictures_have_the_same_size_and_the_shape_of_discord(self):
        full = board()
        pages = full.draw({icon: picture() for icon in list(full.icons())[:5]})
        self.assertEqual([name for name, _, _ in pages], [full.filename, full.filename.replace(".png", "-2.png")])
        self.assertTrue(pages[0][2].startswith("CATui 1.0.1 runs: PlayStation 2, PlayStation 4, Nintendo GameCube, Nintendo Wii, Nintendo Switch. Not yet: PlayStation,"))
        self.assertIn("Nintendo Switch 2, Nintendo Game Boy", pages[1][2])
        shown = [Image.open(io.BytesIO(png)) for _, png, _ in pages]
        self.assertEqual({(image.format, *image.size) for image in shown}, {("PNG", poster.WIDTH * poster.SCALE, poster.PICTURE_HEIGHT * poster.SCALE)})
        self.assertAlmostEqual(shown[0].width / shown[0].height, 12 / 7, places=2)

    def test_more_consoles_are_more_pictures_and_more_emulators_are_not(self):
        self.assertEqual([len(tiles) for tiles in poster.split(CONSOLES)], [14, 21])
        lots = board([*STORE, *(item(f"core{n}", f"Core {n}", "GBA") for n in range(200))])
        self.assertEqual(len(lots.draw({})), 2)
        pages = board([*STORE, item("new", "New", "Jaguar")]).draw({})
        self.assertEqual(len({Image.open(io.BytesIO(png)).size for _, png, _ in pages}), 1)
        self.assertEqual((len(pages), pages[2][2]), (3, "CATui 1.0.1 runs: Jaguar."))

    def test_pile_is_centered_and_stops_growing(self):
        for count, pieces, number in ((1, 1, None), (2, 2, None), (4, 4, None), (5, 4, "+2"), (9, 4, "+6"), (150, 4, "+147")):
            canvas = poster._Canvas(100, 40, 0)
            with patch.object(poster._Canvas, "_number", side_effect=poster._Canvas._number) as numbers:
                canvas.pile(50, 10, [Image.new("RGBA", (20, 20), "red")] * count)
            chips = [(x, x + shown.width) for shown, x, _ in canvas.fine if shown.width == poster.CHIP * poster.SCALE]
            self.assertEqual(len(chips), pieces)
            self.assertAlmostEqual((chips[0][0] + chips[-1][1]) / 2, 50 * poster.SCALE, delta=1)
            self.assertEqual([call.args[0] for call in numbers.call_args_list], [number] if number else [])
            if number:
                shown, x, y = canvas.fine[-1]
                self.assertTrue(chips[-1][0] < x and x + shown.width < chips[-1][1])

    def test_small_icon_fits_an_emoji(self):
        out = io.BytesIO()
        Image.effect_noise((900, 900), 90).convert("RGBA").save(out, "PNG")
        small = poster.small_icon(out.getvalue())
        self.assertLess(len(small), 256 * 1024)
        self.assertEqual(Image.open(io.BytesIO(small)).size, (128, 128))


class ListTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.board = board()
        self.emojis = {self.board.emulators["pcsx2"].icon: discord.PartialEmoji(name="pcsx2", id=5)}

    async def test_window_lists_the_emulators_by_family(self):
        window = EmulatorList(self.board, self.emojis).to_dict()
        self.assertEqual(window["title"], "Emulators")
        parts = [part["content"] for part in window["components"]]
        self.assertEqual(parts[1], "### PlayStation\n<:pcsx2:5> PCSX2 `PS2`\nshadPS4 `PS4`")
        self.assertIn("\nmGBA `GBA` `GB` `GBC`", parts[0])
        self.assertEqual(len(parts), 3)

    async def test_long_list_still_fits_a_window(self):
        emoji = discord.PartialEmoji(name="a_long_name_12345678", id=1234567890123456789)
        for count, words in ((30, "78:1234567890123456789> Core 029 `SNES`"), (300, "Core 010 `SNES`"), (300, "more")):
            full = board([*STORE, *(item(f"core{n}", f"Core {n:03d}", "SNES") for n in range(count))])
            texts = list_texts(full, {icon: emoji for icon in full.icons()})
            self.assertLessEqual(sum(map(len, texts)), MOST_TEXT)
            self.assertIn(words, "\n".join(texts))
            self.assertEqual(len(texts), 3)

    async def test_button_opens_the_window_for_anyone(self):
        bot = SimpleNamespace(board=(self.board, self.emojis))
        button = StatusView(bot).children[-1].children[0]
        self.assertEqual((button.label, button.style), ("All emulators", discord.ButtonStyle.secondary))
        interaction = SimpleNamespace(response=SimpleNamespace(send_modal=AsyncMock(), send_message=AsyncMock(), defer=AsyncMock()))
        await button.callback(interaction)
        window = interaction.response.send_modal.call_args.args[0]
        self.assertIsInstance(window, EmulatorList)
        await window.on_submit(interaction)
        interaction.response.defer.assert_awaited_once_with()
        bot.board = None
        await button.callback(interaction)
        self.assertTrue(interaction.response.send_message.call_args.kwargs["ephemeral"])

    async def test_message_says_where_it_comes_from(self):
        view = StatusView(None, [("a.png", b"", "words"), ("b.png", b"", "words")])
        self.assertEqual([component["type"] for component in view.to_components()], [12, 12, 10, 1])
        self.assertIn("[CATui store](https://github.com/catui-plataform/catui-store)", view.children[2].content)

    async def test_button_answers_after_a_restart(self):
        self.assertTrue(StatusView(None).is_persistent())
        self.assertEqual(StatusView(None).children[0].children[0].custom_id, "catui:emulators")


class UpdateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.bot = Bot(Config("token", 123456789012345678, 223456789012345678, 323456789012345678, "github", "k" * 32,
                              "", (), 3600, Path(self.folder.name) / "state.db", False))
        self.bot._connection.user = SimpleNamespace(id=42)
        self.posts = []
        self.edits = 0

        async def call(operation, *args, **kwargs):
            if operation != self.bot.tree.sync:
                return await operation(*args, **kwargs)

        async def send(*, view, files):
            self.add(42, self.received(view, files))

        async def history(limit=None):
            for message in reversed(self.posts):
                yield message

        async def create(*, name, image):
            return discord.PartialEmoji(name=name, id=1)

        self.bot.discord_io = MagicMock(ready=True, call=call)
        self.bot.status_channel = SimpleNamespace(send=send, history=history)
        self.bot.fetch_application_emojis = AsyncMock(return_value=[discord.PartialEmoji(name="eden", id=9)])
        self.bot.create_application_emoji = AsyncMock(side_effect=create)
        self.items = list(STORE)
        self.upstream = SimpleNamespace(content=AsyncMock(side_effect=lambda path: {"items": self.items}), catui_release=AsyncMock(return_value=RELEASE),
                                        file=AsyncMock(return_value=picture()), store_files=AsyncMock(return_value={}))
        self.bot.service = SimpleNamespace(upstream=self.upstream)

    async def asyncTearDown(self):
        self.bot.state.close()
        self.folder.cleanup()

    @staticmethod
    def received(view, files):
        """The components as they come back from Discord, the attachments with their addresses."""
        components = view.to_components()
        for component, file in zip([component for component in components if component["type"] == 12], files, strict=True):
            media = component["items"][0]["media"]
            assert media["url"] == f"attachment://{file.filename}"
            media["url"] = f"https://cdn.discordapp.com/attachments/1/2/{file.filename}?ex=1"
        return [_component_factory(component) for component in components]

    def add(self, author, components=()):
        message = SimpleNamespace(author=SimpleNamespace(id=author), components=components)

        async def edit(*, view, attachments):
            message.components = self.received(view, attachments)
            self.edits += 1

        async def delete():
            self.posts.remove(message)

        message.edit, message.delete = edit, delete
        self.posts.append(message)

    def add_old(self, name):
        gallery = {"type": 12, "items": [{"media": {"url": f"https://cdn.discordapp.com/attachments/1/2/{name}?ex=1"}}]}
        self.add(42, [_component_factory(gallery)])

    async def test_message_is_posted_once_and_edited_when_something_changes(self):
        self.add(7)
        self.add(42)
        for _ in range(2):
            await self.bot.update_core_status()
        self.assertEqual((len(self.posts), self.edits), (3, 0))
        self.items = self.items[1:] + [item("snes9x", "Snes9x", "SNES")]
        await self.bot.update_core_status()
        self.assertEqual((len(self.posts), self.edits), (3, 1))
        self.upstream.catui_release.return_value = {**RELEASE, "tag": "v1.0.2"}
        await self.bot.update_core_status()
        await self.bot.update_core_status()
        self.assertEqual((len(self.posts), self.edits), (3, 2))

    async def test_old_messages_become_one(self):
        self.add(7)
        for name in ("windows-x86_64", "linux-x86_64", "android-arm32", "consoles"):
            self.add_old(f"catui-{name}-0123456789ab.png")
        first = self.posts[1]
        await self.bot.update_core_status()
        await self.bot.update_core_status()
        self.assertEqual((len(self.posts), self.edits), (2, 1))
        self.assertIs(self.posts[1], first)
        self.assertEqual(is_poster(first.components), self.bot.board[0].filename)

    async def test_deleted_message_comes_back(self):
        await self.bot.update_core_status()
        self.posts.clear()
        await self.bot.update_core_status()
        self.assertEqual(len(self.posts), 1)

    async def test_nothing_is_posted_when_the_channel_cannot_be_read(self):
        async def forbidden(limit=None):
            raise discord.Forbidden(SimpleNamespace(status=403, reason=""), "")
            yield

        self.bot.status_channel.history = forbidden
        with self.assertRaises(discord.Forbidden):
            await self.bot.update_core_status()
        self.assertEqual(self.posts, [])

    async def test_icons_are_uploaded_once_and_the_ones_the_bot_has_are_used(self):
        await self.bot.update_core_status()
        await self.bot.update_core_status()
        self.assertEqual(self.bot.create_application_emoji.await_count, 7)
        _, emojis = self.bot.board
        self.assertEqual(emojis[(CATUI_REPO, "assets/cores/big/eden.png", "")].id, 9)
        self.upstream.store_files.return_value = {"store/windows/x86_64/cores/pcsx2/icon.png": "abcdef0123456789"}
        await self.bot.update_core_status()
        self.assertEqual(self.bot.create_application_emoji.call_args.kwargs["name"], "pcsx2_abcdef01")
        self.assertEqual((len(self.posts), self.edits), (1, 1))

    async def test_icons_that_fail_are_left_out(self):
        self.upstream.file = AsyncMock(side_effect=RemoteError("missing", 404))
        await self.bot.update_core_status()
        self.assertEqual(len(self.posts), 1)
        self.upstream.file = AsyncMock(return_value=picture())
        self.bot.create_application_emoji = AsyncMock(side_effect=DiscordRequestFailed())
        self.items = self.items[1:]
        await self.bot.update_core_status()
        self.assertEqual((len(self.posts), self.edits, len(self.bot.board[1])), (1, 1, 1))

    async def test_preview_is_private(self):
        self.bot.monitor = MagicMock()
        await self.bot.setup_hook()
        try:
            self.bot.service = SimpleNamespace(upstream=self.upstream)
            self.assertIn("StatusView", {type(view).__name__ for view in self.bot.persistent_views})
            command = self.bot.tree.get_command("status-preview", guild=discord.Object(id=self.bot.config.guild_id))
            followup = AsyncMock()
            await command.callback(SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=followup)))
            self.assertTrue(followup.call_args.kwargs["ephemeral"])
            self.assertEqual(self.posts, [])
        finally:
            await self.bot.session.close()
