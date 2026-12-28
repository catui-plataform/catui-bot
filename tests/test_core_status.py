import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock

import discord
from discord import ui
from discord.components import _component_factory
from PIL import Image

from catui_bot.config import CATUI_REPO, STORE_REPO, Config
from catui_bot.core_status import platform_statuses, posted_status
from catui_bot.discord_app import Bot
from catui_bot.http import RemoteError
from catui_bot.poster import SCALE, WIDTH, _lines

RELEASE = {"tag": "v1.0.1", "assets": ["CATui-1.0.1-linux.zip", "CATui-1.0.1-windows-unsigned.zip"]}


def picture():
    out = io.BytesIO()
    Image.new("RGBA", (40, 30), "red").save(out, "PNG")
    return out.getvalue()


def item(name, title, system, *, platform="windows", category="cores", architecture="x86_64", icon="icon.png"):
    return {"id": name, "title": title, "system": system, "platform": platform, "category": category,
            "architecture": architecture, "iconFile": icon}


def catalog(*items):
    return {"items": list(items)}


class StatusTests(unittest.TestCase):
    def test_status_of_a_platform(self):
        statuses = platform_statuses(catalog(
            item("eden_standalone", "Eden", "Switch", category="seamless"), item("shadps4_standalone", "shadPS4", "ps4", category="seamless"),
            item("snes9x", "Snes9x", "SNES"), item("dolphin", "Dolphin", "GameCube / Wii"), item("pcsx2", "PCSX2", "PS2"),
            item("new", "New Core", "Saturn"), item("ffmpeg", "FFmpeg", "", category="tools")), RELEASE, {})
        self.assertEqual([status.description for status in statuses], [
            "CATui for Windows, Build 1.0.1, x86_64. Libretro: PCSX2 (PS2), Snes9x (SNES), Dolphin (GC/WII), New Core (SATURN). "
            "Seamless: shadPS4 (PS4), Eden (SWITCH)"])

    def test_platforms_are_separate(self):
        statuses = platform_statuses(catalog(
            item("gpsp", "gpSP", "GBA", platform="android", architecture="arm32"),
            item("pcsx2_standalone", "PCSX2", "PS2", platform="linux", category="seamless"), item("mesen", "Mesen", "NES")), RELEASE, {})
        self.assertEqual([(status.name, status.architecture, status.build) for status in statuses],
                         [("Windows", "x86_64", "Build 1.0.1"), ("Linux", "x86_64", "Build 1.0.1"), ("Android", "arm32", "In development")])
        self.assertEqual([title for title, _ in statuses[1].sections], ["Seamless"])
        self.assertEqual(statuses[1].description, "CATui for Linux, Build 1.0.1, x86_64. Seamless: PCSX2 (PS2)")

    def test_posters_have_the_same_size(self):
        items = [item(f"core{n}", "Core", "NES") for n in range(7)] + [item("mesen", "Mesen", "NES", platform="linux")]
        items += [item(f"emu{n}_standalone", "Emulator", "PS2", platform="linux", category="seamless") for n in range(4)]
        statuses = platform_statuses(catalog(*items), RELEASE, {})
        items += [item("gpsp", "gpSP", "GBA", platform="android", architecture="arm32")]
        statuses = platform_statuses(catalog(*items), RELEASE, {})
        self.assertEqual({Image.open(io.BytesIO(status.draw({}))).size for status in statuses}, {(WIDTH * SCALE, statuses[0].height * SCALE)})

    def test_names_in_a_cell(self):
        def lines(text, room, two):
            return _lines(text, room, two)[0]
        self.assertEqual(lines("Mesen", 80, False), ["Mesen"])
        self.assertEqual(lines("Genesis Plus GX", 85, True), ["Genesis", "Plus GX"])
        self.assertEqual(lines("Mupen64Plus-Next", 85, True), ["Mupen64Plus-", "Next"])
        self.assertEqual(lines("Mupen64Plus-Next", 97, False), ["Mupen64Plus-Next"])
        self.assertTrue(lines("Mupen64Plus-Next", 60, False)[0].endswith("..."))

    def test_icons(self):
        path = "store/windows/x86_64/seamless/rpcs3/icon"
        files = {f"{path}.svg": "a", f"{path}.png": "b"}
        for kind, icon in (("svg", (CATUI_REPO, "assets/cores/big/rpcs3.png", "")), ("png", (STORE_REPO, f"{path}.png", "b"))):
            status = platform_statuses(catalog(item("rpcs3_standalone", "RPCS3", "PS3", category="seamless", icon=f"icon.{kind}")), None, files)[0]
            self.assertEqual(status.icons(), {icon})

    def test_name_of_the_file_follows_what_is_in_it(self):
        def name(release=RELEASE, sha="a", title="Mesen"):
            return platform_statuses(catalog(item("mesen", title, "NES")), release, {"store/windows/x86_64/cores/mesen/icon.png": sha})[0].filename
        self.assertRegex(name(), r"^catui-windows-x86_64-[0-9a-f]{12}\.png$")
        self.assertEqual(name(), name())
        self.assertEqual(len({name(), name(release=None), name(sha="b"), name(title="Mesen 2")}), 4)

    def test_poster(self):
        items = [item(f"core{n}", "A very long name for an emulator" if n else "Mesen", "NES") for n in range(4)]
        status = platform_statuses(catalog(*items), RELEASE, {})[0]
        poster = Image.open(io.BytesIO(status.draw({icon: picture() for icon in list(status.icons())[:2]})))
        self.assertEqual((poster.format, poster.width), ("PNG", WIDTH * SCALE))
        small = poster.resize((poster.width // SCALE, poster.height // SCALE), Image.NEAREST)
        self.assertEqual(small.resize(poster.size, Image.NEAREST).tobytes(), poster.tobytes())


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

        async def send(*, view, file):
            self.add(42, self.received(view, file))

        async def history(limit=None):
            for message in reversed(self.posts):
                yield message

        self.bot.discord_io = MagicMock(ready=True, call=call)
        self.bot.status_channel = SimpleNamespace(send=send, history=history)
        self.sha = "a"
        self.upstream = SimpleNamespace(content=AsyncMock(), catui_release=AsyncMock(return_value=RELEASE),
                                        file=AsyncMock(return_value=picture()), store_files=AsyncMock())
        self.bot.service = SimpleNamespace(upstream=self.upstream)
        self.windows = [item("mesen", "Mesen", "NES")]
        self.linux = [item("mesen", "Mesen", "NES", platform="linux")]

    async def asyncTearDown(self):
        self.bot.state.close()
        self.folder.cleanup()

    @staticmethod
    def received(view, file):
        """The components as they come back from Discord, the attachment with its address."""
        components = view.to_components()
        media = components[0]["items"][0]["media"]
        assert media["url"] == f"attachment://{file.filename}"
        media["url"] = f"https://cdn.discordapp.com/attachments/1/2/{file.filename}?ex=1"
        return [_component_factory(component) for component in components]

    def add(self, author, components=()):
        message = SimpleNamespace(author=SimpleNamespace(id=author), components=components)

        async def edit(*, view, attachments):
            message.components = self.received(view, attachments[0])
            self.edits += 1

        message.edit = edit
        self.posts.append(message)

    def names(self):
        return [posted_status(post.components) for post in self.posts]

    async def update(self):
        self.upstream.content.return_value = catalog(*self.windows, *self.linux)
        self.upstream.store_files.return_value = {f"store/{platform}/x86_64/cores/mesen/icon.png": self.sha for platform in ("windows", "linux")}
        await self.bot.update_core_status()

    async def test_posters_are_posted_once_and_only_the_changed_one_is_edited(self):
        self.add(7)
        self.add(42)
        await self.update()
        await self.update()
        self.assertEqual((len(self.posts), self.edits), (4, 0))
        before = self.names()
        self.linux.append(item("snes9x", "Snes9x", "SNES", platform="linux"))
        await self.update()
        self.assertEqual((len(self.posts), self.edits), (4, 1))
        self.assertEqual([old == new for old, new in zip(before, self.names())], [True, True, True, False])

    async def test_new_release_and_new_icon_update_the_posters(self):
        await self.update()
        self.upstream.catui_release.return_value = {"tag": "v1.0.2", "assets": ["CATui-1.0.2-windows.zip", "CATui-1.0.2-linux.zip"]}
        await self.update()
        self.assertEqual((len(self.posts), self.edits), (2, 2))
        self.sha = "b"
        await self.update()
        self.assertEqual((len(self.posts), self.edits), (2, 4))

    async def test_cards_of_text_become_posters(self):
        for platform in ("Windows", "Linux"):
            card = ui.LayoutView(timeout=None).add_item(ui.Container(ui.TextDisplay(f"## CATui for {platform}\n-# Build 1.0.1 // x86_64")))
            self.add(42, [_component_factory(component) for component in card.to_components()])
        await self.update()
        await self.update()
        self.assertEqual((len(self.posts), self.edits), (2, 2))
        self.assertTrue(all(filename for _, _, filename in self.names()))

    async def test_deleted_poster_comes_back(self):
        await self.update()
        self.posts.pop(0)
        await self.update()
        self.assertEqual(len(self.posts), 2)

    async def test_nothing_is_posted_when_the_channel_cannot_be_read(self):
        async def forbidden(limit=None):
            raise discord.Forbidden(SimpleNamespace(status=403, reason=""), "")
            yield

        self.bot.status_channel.history = forbidden
        with self.assertRaises(discord.Forbidden):
            await self.update()
        self.assertEqual(self.posts, [])

    async def test_icons_are_read_once_and_one_that_fails_is_left_out(self):
        await self.update()
        await self.update()
        self.assertEqual(self.upstream.file.await_count, 2)
        self.sha = "b"
        self.upstream.file = AsyncMock(side_effect=RemoteError("missing", 404))
        await self.update()
        self.assertEqual((len(self.posts), self.edits), (2, 2))

    async def test_preview_is_private(self):
        self.bot.monitor = MagicMock()
        await self.bot.setup_hook()
        try:
            self.bot.service = SimpleNamespace(upstream=self.upstream)
            self.upstream.content.return_value = catalog(*self.windows, *self.linux)
            self.upstream.store_files.return_value = {}
            command = self.bot.tree.get_command("status-preview", guild=discord.Object(id=self.bot.config.guild_id))
            followup = AsyncMock()
            await command.callback(SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=followup)))
            self.assertEqual(followup.await_count, 2)
            self.assertTrue(all(call.kwargs["ephemeral"] for call in followup.call_args_list))
            self.assertEqual(self.posts, [])
        finally:
            await self.bot.session.close()
