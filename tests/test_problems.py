from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from catui_bot.commits import commit_from_github
from catui_bot.config import Config
from catui_bot.discord_app import Bot
from catui_bot.discord_io import DiscordRequestFailed
from catui_bot.http import RemoteError

GUILD, COMMITS = 223456789012345678, 777


def commit(number):
    date = f"2026-12-28T00:00:{number:02d}Z"
    return commit_from_github({"sha": f"{number:040x}", "parents": [{"sha": "0" * 40}],
                               "commit": {"message": f"ui: change {number}", "author": {"date": date}, "committer": {"date": date}}})


class ProblemTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.told, self.posted = [], []
        self.permissions = discord.Permissions(view_channel=True, send_messages=True, embed_links=True, read_message_history=True)
        self.commits = [commit(1)]
        self.start()

    def start(self):
        """A bot with the state of before, as after a restart."""
        self.bot = Bot(Config("token", 123456789012345678, GUILD, 323456789012345678, "github", "k" * 32,
                              "", (), 3600, Path(self.folder.name) / "state.db", False, commits_channel_id=COMMITS))
        self.bot._connection.user = SimpleNamespace(id=42)
        self.bot.private_ready = True

        async def call(operation, *args, **kwargs):
            return await operation(*args, **kwargs)

        async def tell(*, embed):
            self.told.append((embed.title, embed.description))

        async def send(*, embed, view):
            if not self.permissions.send_messages:
                raise DiscordRequestFailed(status=403)
            self.posted.append(embed.description)

        async def history(limit=None):
            return
            yield

        async def fetch(channel_id):
            channel = MagicMock(spec=discord.TextChannel)
            channel.guild = SimpleNamespace(id=GUILD, me=object())
            channel.permissions_for = lambda member: self.permissions
            channel.send, channel.history = send, history
            return channel

        async def commits():
            return list(self.commits)

        self.bot.discord_io = MagicMock(ready=True, call=call)
        self.bot.control_channel = SimpleNamespace(send=tell)
        self.bot.fetch_channel = AsyncMock(side_effect=fetch)
        self.bot.service = SimpleNamespace(upstream=SimpleNamespace(catui_commits=commits))

    async def asyncTearDown(self):
        self.bot.state.close()
        self.folder.cleanup()

    async def check(self, times=1):
        for _ in range(times):
            await self.bot.run_step("Commits", self.bot.check_catui_commits)

    async def test_missing_permission_is_told_once_and_the_commit_goes_out_when_it_is_given(self):
        await self.check()
        self.permissions.update(embed_links=False)
        self.bot.commits_channel = None
        self.commits.insert(0, commit(2))
        await self.check(3)
        expected = ("Commits: needs attention", f"I cannot post in <#{COMMITS}>. Give me **Embed Links** there.\nI will keep trying.")
        self.assertEqual((self.told, self.posted), ([expected], []))
        self.bot.state.close()
        self.start()
        await self.check(2)
        self.assertEqual(self.told, [expected])
        self.permissions.update(embed_links=True)
        await self.check(2)
        self.assertEqual(self.told[1:], [("Commits: working again", "Nothing else to do.")])
        self.assertEqual(self.posted, ["`ui` Change 2"])

    async def test_problem_is_told_before_there_is_anything_to_post(self):
        await self.check()
        self.assertEqual(self.told, [])
        self.permissions.update(view_channel=False, send_messages=False)
        self.bot.commits_channel = None
        await self.check()
        self.assertIn("**View Channel, Send Messages**", self.told[0][1])

    async def test_permission_taken_away_later_is_found(self):
        await self.check(2)
        self.permissions.update(send_messages=False)
        self.commits.insert(0, commit(2))
        await self.check()
        self.assertEqual(self.told, [])
        await self.check()
        self.assertIn("**Send Messages**", self.told[0][1])

    async def test_channel_that_cannot_be_opened(self):
        await self.check()
        self.bot.fetch_channel = AsyncMock(side_effect=DiscordRequestFailed(status=404))
        self.bot.commits_channel = None
        await self.check()
        self.assertIn(f"I cannot open <#{COMMITS}>", self.told[0][1])

    async def test_other_failures_are_only_told_when_they_last(self):
        step = AsyncMock(side_effect=RemoteError("secret detail", 502))
        with patch("catui_bot.discord_app.time.monotonic", side_effect=lambda: self.now):
            for self.now in (100, 300, 690):
                await self.bot.run_step("Releases", step)
            self.assertEqual(self.told, [])
            for self.now in (700, 900):
                await self.bot.run_step("Releases", step)
            self.assertEqual(len(self.told), 1)
            self.assertIn("RemoteError (HTTP 502)", self.told[0][1])
            self.assertNotIn("secret detail", self.told[0][1])
            await self.bot.run_step("Releases", AsyncMock())
        self.assertEqual(self.told[1][0], "Releases: working again")

    async def test_notice_that_could_not_be_sent_is_tried_again(self):
        await self.check()
        tell, self.bot.control_channel.send = self.bot.control_channel.send, AsyncMock(side_effect=DiscordRequestFailed(status=500))
        self.permissions.update(send_messages=False)
        self.bot.commits_channel = None
        await self.check()
        self.bot.control_channel.send = tell
        await self.check()
        self.assertEqual(len(self.told), 1)
