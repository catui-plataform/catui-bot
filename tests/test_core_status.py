from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock

import discord
from discord.components import _component_factory

from catui_bot.config import CATUI_REPO, STORE_REPO, Config
from catui_bot.core_status import card_contents, card_platform, icon_sources, status_cards
from catui_bot.discord_app import Bot
from catui_bot.discord_io import DiscordRequestFailed
from catui_bot.http import RemoteError

RELEASE = {"tag": "v1.0.1", "assets": ["CATui-1.0.1-linux.zip", "CATui-1.0.1-windows-unsigned.zip"]}


def item(name, title, system, *, platform="windows", category="cores", architecture="x86_64", icon="icon.png"):
    return {"id": name, "title": title, "system": system, "platform": platform, "category": category,
            "architecture": architecture, "iconFile": icon}


def catalog(*items):
    return {"items": list(items)}


def received(card):
    """The components of a card as they come back from Discord."""
    return [_component_factory(component) for component in card.to_components()]


class CardTests(unittest.IsolatedAsyncioTestCase):
    async def test_card_of_a_platform(self):
        cards = status_cards(catalog(
            item("eden_standalone", "Eden", "Switch", category="seamless"), item("shadps4_standalone", "shadPS4", "ps4", category="seamless"),
            item("snes9x", "Snes9x", "SNES"), item("pcsx2", "PCSX2", "PS2"), item("flycast", "Flycast", "Dreamcast"),
            item("ffmpeg", "FFmpeg", "", category="tools")), RELEASE,
            {"store/windows/x86_64/cores/pcsx2": "<:pcsx2:1>", "store/windows/x86_64/seamless/eden": "<:eden:2>"})
        self.assertEqual(len(cards), 1)
        self.assertEqual(card_contents(cards[0].children), [
            "## CATui for Windows\n-# Build 1.0.1 // x86_64",
            "### Libretro", "`PS2     ` <:pcsx2:1> PCSX2\n`SNES    ` Snes9x\n`DreamC  ` Flycast",
            "### Seamless", "`PS4     ` shadPS4\n`Switch  ` <:eden:2> Eden",
            "-# No keys or BIOS bundled"])

    async def test_platforms_are_separate(self):
        cards = status_cards(catalog(
            item("gpsp", "gpSP", "GBA", platform="android", architecture="arm32"),
            item("pcsx2_standalone", "PCSX2", "PS2", platform="linux", category="seamless"), item("mesen", "Mesen", "NES")), RELEASE, {})
        contents = [card_contents(card.children) for card in cards]
        self.assertEqual([card_platform(texts) for texts in contents],
                         [("## CATui for Windows", "x86_64"), ("## CATui for Linux", "x86_64"), ("## CATui for Android", "arm32")])
        self.assertFalse(any("Libretro" in text for text in contents[1]))
        self.assertIn("In development", contents[2][0])

    async def test_new_core_and_console_still_show_up(self):
        card = status_cards(catalog(item("new", "New Core", "Saturn"), item("mesen", "Mesen", "NES")), None, {})[0]
        self.assertTrue(card_contents(card.children)[2] == "`NES     ` Mesen\n`Saturn  ` New Core")

    async def test_card_read_back_is_the_same(self):
        card = status_cards(catalog(item("mesen", "Mesen", "NES")), RELEASE, {"store/windows/x86_64/cores/mesen": "<:mesen:1>"})[0]
        self.assertTrue(card.has_components_v2())
        self.assertEqual(card_contents(received(card)), card_contents(card.children))
        self.assertIsNone(card_platform([]))
        self.assertIsNone(card_platform(["something else"]))

    def test_icon_sources(self):
        fallback = ("rpcs3", CATUI_REPO, "assets/cores/big/rpcs3.png")
        path = "store/windows/x86_64/seamless/rpcs3/icon"
        files = {f"{path}.svg": ("a" * 40, 10), f"{path}.png": ("b" * 40, 10)}
        svg, png = (item("rpcs3_standalone", "RPCS3", "PS3", category="seamless", icon=f"icon.{kind}") for kind in ("svg", "png"))
        self.assertEqual(icon_sources(svg, files), [fallback])
        self.assertEqual(icon_sources(png, files), [("rpcs3_bbbbbbbb", STORE_REPO, f"{path}.png"), fallback])
        self.assertEqual(icon_sources(png, {}), [fallback])
        self.assertEqual(icon_sources(png, {f"{path}.png": ("b" * 40, 256 * 1024 + 1)}), [fallback])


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

        async def send(*, view):
            self.add(42, view)

        async def history(limit=None):
            for message in reversed(self.posts):
                yield message

        async def create(*, name, image):
            return discord.PartialEmoji(name=name, id=1)

        self.bot.discord_io = MagicMock(ready=True, call=call)
        self.bot.status_channel = SimpleNamespace(send=send, history=history)
        self.bot.fetch_application_emojis = AsyncMock(return_value=[])
        self.bot.create_application_emoji = AsyncMock(side_effect=create)
        self.upstream = SimpleNamespace(content=AsyncMock(), catui_release=AsyncMock(return_value=RELEASE), file=AsyncMock(return_value=b"png"),
                                        store_files=AsyncMock())
        self.bot.service = SimpleNamespace(upstream=self.upstream)
        self.sha = "a" * 40
        self.windows = [item("mesen", "Mesen", "NES")]
        self.linux = [item("mesen", "Mesen", "NES", platform="linux")]

    async def asyncTearDown(self):
        self.bot.state.close()
        self.folder.cleanup()

    def add(self, author, view=None):
        message = SimpleNamespace(author=SimpleNamespace(id=author), components=received(view) if view else [])

        async def edit(*, view):
            message.components = received(view)
            self.edits += 1

        message.edit = edit
        self.posts.append(message)

    async def update(self):
        self.upstream.content.return_value = catalog(*self.windows, *self.linux)
        self.upstream.store_files.return_value = {f"store/{platform}/x86_64/cores/mesen/icon.png": (self.sha, 10) for platform in ("windows", "linux")}
        await self.bot.update_core_status()

    async def test_cards_are_posted_once_and_only_the_changed_one_is_edited(self):
        self.add(7)
        self.add(42)
        await self.update()
        await self.update()
        self.assertEqual((len(self.posts), self.edits), (4, 0))
        self.linux.append(item("snes9x", "Snes9x", "SNES", platform="linux"))
        await self.update()
        self.assertEqual((len(self.posts), self.edits), (4, 1))
        self.assertIn("Snes9x", card_contents(self.posts[3].components)[2])

    async def test_new_release_updates_the_build(self):
        await self.update()
        self.upstream.catui_release.return_value = {"tag": "v1.0.2", "assets": ["CATui-1.0.2-windows.zip", "CATui-1.0.2-linux.zip"]}
        await self.update()
        self.assertEqual((len(self.posts), self.edits), (2, 2))
        self.assertTrue(all("Build 1.0.2" in card_contents(post.components)[0] for post in self.posts))

    async def test_posted_card_with_buttons_loses_them(self):
        await self.update()
        buttons = discord.ui.ActionRow(discord.ui.Button(label="Store", url="https://example.com"))
        old = status_cards(catalog(*self.windows), RELEASE, {"store/windows/x86_64/cores/mesen": "<:mesen_aaaaaaaa:1>"})[0]
        old.children[0].add_item(buttons)
        self.posts[0].components = received(old)
        await self.update()
        self.assertEqual((len(self.posts), self.edits), (2, 1))
        self.assertNotIn("https://example.com", card_contents(self.posts[0].components))

    async def test_deleted_card_comes_back(self):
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

    async def test_icons_are_uploaded_once_and_again_when_they_change(self):
        await self.update()
        await self.update()
        self.bot.create_application_emoji.assert_awaited_once()
        self.assertIn("<:mesen_aaaaaaaa:1> Mesen", card_contents(self.posts[0].components)[2])
        self.sha = "b" * 40
        await self.update()
        self.assertEqual((self.bot.create_application_emoji.await_count, len(self.posts), self.edits), (2, 2, 2))
        self.assertIn("<:mesen_bbbbbbbb:1> Mesen", card_contents(self.posts[0].components)[2])

    async def test_icons_already_uploaded_are_used(self):
        self.bot.fetch_application_emojis.return_value = [discord.PartialEmoji(name="mesen_aaaaaaaa", id=9)]
        await self.update()
        self.bot.create_application_emoji.assert_not_awaited()
        self.assertIn("<:mesen_aaaaaaaa:9>", card_contents(self.posts[0].components)[2])

    async def test_icon_that_cannot_be_read_uses_the_one_of_catui(self):
        self.upstream.file = AsyncMock(side_effect=[RemoteError("missing", 404), b"png"])
        await self.update()
        self.assertEqual(self.upstream.file.call_args.args, (CATUI_REPO, "assets/cores/big/mesen.png"))
        self.assertIn("<:mesen:1> Mesen", card_contents(self.posts[0].components)[2])

    async def test_card_goes_without_an_icon_that_fails(self):
        self.bot.create_application_emoji = AsyncMock(side_effect=DiscordRequestFailed())
        await self.update()
        await self.update()
        self.assertEqual(self.bot.create_application_emoji.await_count, 2)
        self.assertIn("` Mesen", card_contents(self.posts[0].components)[2])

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
