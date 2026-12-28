import asyncio
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock

import discord

from catui_bot.config import CATUI_REPO, CATUI_REPO_SINCE, Config
from catui_bot.discord_app import Bot, announcement_message, find_existing_issue_in_thread
from catui_bot.discord_io import DiscordRequestFailed
from catui_bot.release_notes import EMBED_LIMIT, format_release, mentions_release, release_url, strip_emojis
from catui_bot.state import State

NOTES = """CATui 1.0.1 fixes profile pictures.

### What's new

- **Account name:** You can now change your @ in the profile editor.
- **Updates:** Open **Settings > Updates** or run `catui`!

### Fixes

- Covers can be removed.
- Covers can be removed.

Feedback is welcome in [Issues](https://github.com/catui-plataform/catui/issues)!

Website: https://catui.xyz/

[Code signing policy](https://example.com/signing.md) - [Privacy](https://example.com/privacy.md)

<img width="10" src="https://example.com/a.png" />
"""


class FormatTests(unittest.TestCase):
    def test_whole_announcement(self):
        self.assertEqual(format_release("v1.0.1", "CATui 1.0.1", NOTES), """```yaml
# CATUI | 1.0.1

CATui 1.0.1 fixes profile pictures.

# WHAT'S NEW
- Account name: You can now change your @ in the profile editor;

- Updates: Open Settings > Updates or run catui!

# FIXES
- Covers can be removed;

# RELEASE INFO
Feedback is welcome in Issues!
```
**Issues:** https://github.com/catui-plataform/catui/issues
**Website:** https://catui.xyz/
**Release:** https://github.com/catui-plataform/catui/releases/tag/v1.0.1""")

    def test_credits_and_sections_without_a_list(self):
        text = format_release("build-zero(0.2.0)", "build-zero (0.2.0)", """Intro.

### What's new
• **Icons:** Fixed.

### Status
Still experimental.

### Asset Credits
From these projects:

• **Keyboard:** https://github.com/RebeccaRGB/keyboards

**Build ZERO is in closed testing.** Expect bugs.""")
        self.assertIn("# CATUI | BUILD-ZERO (0.2.0)", text)
        self.assertIn("# STATUS\nStill experimental.", text)
        self.assertIn("# RELEASE INFO\nBuild ZERO is in closed testing. Expect bugs.", text)
        self.assertIn("**Credits:**\nhttps://github.com/RebeccaRGB/keyboards\n", text)
        self.assertEqual(text.count("RebeccaRGB"), 1)
        self.assertTrue(text.endswith(release_url("build-zero(0.2.0)")))

    def test_notes_cannot_close_the_block(self):
        text = format_release("v1", "v1", "- run ``` now\n- see https://example.com/a/b for more")
        self.assertEqual(text.count("```"), 2)
        block = text[:text.rindex("```")]
        self.assertNotIn("https://", block)
        self.assertIn("see example.com for more", block)

    def test_names_with_underscores_are_kept(self):
        self.assertIn("mupen64plus_next and genesis_plus_gx", format_release("v1", "v1", "- mupen64plus_next and genesis_plus_gx"))

    def test_nested_and_wrapped_items(self):
        text = format_release("v1", "v1", "- One\n  more\n  - Inside\n- Two")
        self.assertIn("- One more;\n  - Inside;\n\n- Two;", text)

    def test_long_notes_still_fit_one_message(self):
        body = "### What's new\n" + "\n".join(f"- Item {i}: {'x' * 80}" for i in range(200))
        text = format_release("v1", "v1", body)
        self.assertLessEqual(len(text), EMBED_LIMIT)
        self.assertIn("The full notes are on the release page.", text)
        self.assertIn(release_url("v1"), text)
        self.assertIn("embed", announcement_message(text))
        self.assertIn("content", announcement_message("short"))

    def test_empty_notes(self):
        self.assertIn("# CATUI | V2", format_release("v2", "", ""))

    def test_mentions_release(self):
        old = "**Release:** https://github.com/catui-plataform/CATui/releases/tag/build-zero(0.4.0)"
        self.assertTrue(mentions_release(old, "build-zero(0.4.0)"))
        self.assertTrue(mentions_release(release_url("build-zero(0.4.0)"), "build-zero(0.4.0)"))
        self.assertFalse(mentions_release(release_url("v1.0.10"), "v1.0.1"))

    def test_strip_emojis_keeps_other_scripts(self):
        self.assertEqual(strip_emojis("🎮 ポケモン 한국어 漢字 ⭐"), "ポケモン 한국어 漢字")


class History:
    def __init__(self, messages):
        self.messages = messages

    def __call__(self, limit=None):
        async def read():
            for message in self.messages[:limit]:
                yield message
        return read()


def release(tag, id, date="2026-12-26T00:00:00Z"):
    return {"id": id, "tag": tag, "name": tag, "body": "- Fix", "url": release_url(tag), "published_at": date}


class WatcherTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.TemporaryDirectory()
        config = Config("token", 123456789012345678, 223456789012345678, 323456789012345678, "github", "k" * 32,
                        "", "model", 3600, Path(self.folder.name) / "state.db", False)
        self.bot = Bot(config)
        self.bot._connection.user = SimpleNamespace(id=42)
        self.sent = []

        async def send(**message):
            self.sent.append(message["content"])

        async def call(operation, *args, **kwargs):
            return await operation(*args, **kwargs)

        self.bot.discord_io = MagicMock(ready=True, call=call)
        self.channel = SimpleNamespace(send=send, history=History([]))
        self.bot.release_channel = self.channel
        self.releases = AsyncMock()
        self.bot.service = SimpleNamespace(upstream=SimpleNamespace(catui_releases=self.releases))

    async def asyncTearDown(self):
        self.bot.state.close()
        self.folder.cleanup()

    async def check(self, *releases):
        self.releases.return_value = list(releases)
        await self.bot.check_catui_releases()

    async def test_first_check_posts_nothing_and_new_release_posts_once(self):
        first = release("v1.0.0", 1)
        await self.check(first)
        self.assertEqual(self.sent, [])
        for _ in range(3):
            await self.check(release("v1.0.1", 2), first)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("v1.0.1", self.sent[0])

    async def test_baseline_without_releases(self):
        await self.check()
        await self.check(release("v1", 1))
        self.assertEqual(len(self.sent), 1)

    async def test_release_published_again_is_not_reposted(self):
        await self.check(release("v1", 1, "2026-10-01T00:00:00Z"))
        await self.check(release("v1", 99, "2026-12-25T00:00:00Z"))
        self.assertEqual(self.sent, [])

    async def test_release_already_in_the_channel_is_not_reposted(self):
        await self.check()
        old = "**Release:** https://github.com/catui-plataform/CATui/releases/tag/v1"
        self.channel.history = History([SimpleNamespace(author=SimpleNamespace(id=42), content="", embeds=[SimpleNamespace(description=old)], components=[])])
        await self.check(release("v1", 1))
        self.assertEqual(self.sent, [])
        self.assertIn("v1", self.bot.state.announced_releases(CATUI_REPO))

    async def test_failed_send_is_tried_again(self):
        await self.check()
        send, self.channel.send = self.channel.send, AsyncMock(side_effect=DiscordRequestFailed())
        with self.assertRaises(DiscordRequestFailed):
            await self.check(release("v1", 1))
        self.channel.send = send
        await self.check(release("v1", 1))
        self.assertEqual(len(self.sent), 1)

    async def test_manual_release_in_the_channel_counts(self):
        await self.check()
        self.bot.note_manual_release(1, "v1")
        self.assertNotIn("v1", self.bot.state.announced_releases(CATUI_REPO))
        self.bot.note_manual_release(self.bot.config.release_channel_id, "v1")
        await self.check(release("v1", 1))
        self.assertEqual(self.sent, [])

    async def test_failing_step_does_not_stop_the_release_check(self):
        self.bot.private_ready = True
        self.bot.service.resume_after_update = AsyncMock(side_effect=RuntimeError())
        self.bot.service.scan = AsyncMock(side_effect=RuntimeError())
        self.bot.check_catui_releases = AsyncMock()
        await Bot.monitor.coro(self.bot)
        self.bot.check_catui_releases.assert_awaited_once()
        self.bot.service.scan.assert_awaited_once()

    async def test_preview_publishes_once_on_a_double_click(self):
        await self.check()
        self.bot.monitor = MagicMock()
        call = self.bot.discord_io.call

        async def without_sync(operation, *args, **kwargs):
            if operation != self.bot.tree.sync:
                return await call(operation, *args, **kwargs)

        self.bot.discord_io.call = without_sync
        await self.bot.setup_hook()
        try:
            self.bot.service.get_release_announcement = AsyncMock(return_value={"announcement": "notes", "tag": "v1"})
            command = self.bot.tree.get_command("release", guild=discord.Object(id=self.bot.config.guild_id))
            followup = AsyncMock()
            interaction = SimpleNamespace(channel=self.channel, channel_id=self.bot.config.release_channel_id,
                                          response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=followup))
            await command.callback(interaction, preview=True)
            self.assertEqual(self.sent, [])
            button = followup.call_args.kwargs["view"].children[0]
            click = SimpleNamespace(user=SimpleNamespace(id=self.bot.config.owner_id),
                                    response=SimpleNamespace(edit_message=AsyncMock(), defer=AsyncMock()))
            await asyncio.gather(button.callback(click), button.callback(click))
            self.assertEqual(self.sent, ["notes"])
            self.assertIn("v1", self.bot.state.announced_releases(CATUI_REPO))
        finally:
            await self.bot.session.close()


class OldRepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_issue_numbers_of_the_old_repository_are_forgotten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.db"
            state = State(path)
            state.save_thread_issue(1, "catui-plataform/CATui", 7, "url")
            state.save_thread_issue(2, "catui-plataform/catui", 8, "url")
            with state.db:
                state.db.execute("UPDATE thread_issues SET created_at=? WHERE thread_id=1", (CATUI_REPO_SINCE - 1,))
            state.close()
            state = State(path)
            self.assertIsNone(state.get_thread_issue(1))
            self.assertEqual(state.get_thread_issue(2)["issue_number"], 8)
            state.close()

    async def test_old_links_in_a_thread_are_skipped(self):
        def message(when):
            return SimpleNamespace(content="https://github.com/catui-plataform/CATui/issues/7", embeds=[], components=[],
                                   created_at=datetime.fromtimestamp(when, timezone.utc))
        old = SimpleNamespace(history=History([message(CATUI_REPO_SINCE - 1)]))
        self.assertIsNone(await find_existing_issue_in_thread(old, CATUI_REPO))
        new = SimpleNamespace(history=History([message(CATUI_REPO_SINCE + 1)]))
        self.assertEqual((await find_existing_issue_in_thread(new, CATUI_REPO))["issue_number"], 7)
