from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock

import discord

from catui_bot.commits import SHOWN, commit_from_github, commits_embed, split_title
from catui_bot.config import Config
from catui_bot.discord_app import Bot
from catui_bot.discord_io import DiscordRequestFailed


def github_commit(number, title, *, login="arthiee4", parents=1, sha=None):
    date = f"2026-12-28T00:{number // 60:02d}:{number % 60:02d}Z"
    return {"sha": sha or f"{number:040x}", "parents": [{}] * parents,
            "commit": {"message": title + "\n\nBody", "author": {"name": "Name", "date": date}, "committer": {"date": date}},
            "author": {"login": login, "avatar_url": "https://avatars.githubusercontent.com/u/1"}}


def commit(number, title, **kwargs):
    return commit_from_github(github_commit(number, title, **kwargs))


class CardTests(unittest.TestCase):
    def test_titles(self):
        self.assertEqual(split_title("profile: add songs"), ("Profile", "Add songs"))
        self.assertEqual(split_title("ui: add `picker`"), ("UI", "Add picker"))
        self.assertEqual(split_title("frame_gen: fix"), ("Frame gen", "Fix"))
        self.assertEqual(split_title("CATui 1.0.1"), ("", "CATui 1.0.1"))
        self.assertEqual(len(split_title("ui: " + "x" * 300)[1]), 150)

    def test_card_groups_areas_from_the_oldest(self):
        embed = commits_embed([commit(3, "ui: third"), commit(2, "home: second"), commit(1, "ui: first [a]")])
        url = "https://github.com/catui-plataform/catui/commit/"
        self.assertEqual(embed.description, f"**UI**\n[First \\[a\\]]({url}{1:040x})\n[Third]({url}{3:040x})\n\n"
                                            f"**Home**\n[Second]({url}{2:040x})")
        self.assertEqual(embed.author.name, "arthiee4")
        self.assertEqual(embed.footer.text, "3 commits")
        self.assertEqual(commits_embed([commit(1, "ui: one")]).footer.text, "1 commit")

    def test_several_authors_are_named_on_each_line(self):
        embed = commits_embed([commit(2, "ui: b", login="someone"), commit(1, "ui: a")])
        self.assertIsNone(embed.author.name)
        self.assertIn(") - someone", embed.description)

    def test_a_big_push_fits_one_card(self):
        embed = commits_embed([commit(n, f"area{n}: " + "x" * 200) for n in range(50, 0, -1)])
        self.assertLessEqual(len(embed.description), 4096)
        self.assertIn(f"[... {50 - SHOWN} more]", embed.description)

    def test_merges_and_malformed_commits_are_left_out(self):
        self.assertIsNone(commit(1, "Merge branch", parents=2))
        self.assertIsNone(commit_from_github({"sha": "x"}))


class WatcherTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.bot = Bot(Config("token", 123456789012345678, 223456789012345678, 323456789012345678, "github", "k" * 32,
                              "", (), 3600, Path(self.folder.name) / "state.db", False))
        self.bot._connection.user = SimpleNamespace(id=42)
        self.sent = []

        async def send(*, embed):
            self.sent.append(embed)

        async def history(limit=None):
            for embed in self.sent:
                yield SimpleNamespace(author=SimpleNamespace(id=42), content="", embeds=[embed])

        async def call(operation, *args, **kwargs):
            if operation != self.bot.tree.sync:
                return await operation(*args, **kwargs)

        self.bot.discord_io = MagicMock(ready=True, call=call)
        self.channel = self.bot.commits_channel = SimpleNamespace(id=1, send=send, history=history)
        self.commits = AsyncMock()
        self.bot.service = SimpleNamespace(upstream=SimpleNamespace(catui_commits=self.commits))

    async def asyncTearDown(self):
        self.bot.state.close()
        self.folder.cleanup()

    async def check(self, *commits):
        self.commits.return_value = list(commits)
        await self.bot.check_catui_commits()

    async def test_a_push_is_one_card_posted_once(self):
        old = commit(1, "ui: old")
        await self.check(old)
        self.assertEqual(self.sent, [])
        push = commit(3, "ui: c"), commit(2, "ui: b"), old
        await self.check(*push)
        await self.check(*push)
        self.assertEqual([embed.footer.text for embed in self.sent], ["2 commits"])

    async def test_rebased_commits_are_not_posted_again(self):
        await self.check(commit(1, "ui: a"))
        await self.check(commit(2, "ui: new"), commit(1, "ui: a", sha="f" * 40))
        self.assertEqual([embed.footer.text for embed in self.sent], ["1 commit"])

    async def test_old_commits_coming_back_into_the_list_are_not_posted(self):
        listed = [commit(n, f"ui: {n}") for n in range(200, 100, -1)]
        await self.check(*listed)
        await self.check(*listed[5:], *(commit(n, f"ui: {n}") for n in range(100, 95, -1)))
        self.assertEqual(self.sent, [])

    async def test_failed_send_is_tried_again_and_a_delivered_one_is_not(self):
        await self.check()
        send = self.channel.send
        self.channel.send = AsyncMock(side_effect=DiscordRequestFailed())
        with self.assertRaises(DiscordRequestFailed):
            await self.check(commit(1, "ui: a"))

        async def delivered_but_failed(*, embed):
            await send(embed=embed)
            raise TimeoutError

        self.channel.send = delivered_but_failed
        with self.assertRaises(TimeoutError):
            await self.check(commit(1, "ui: a"))
        self.channel.send = send
        await self.check(commit(1, "ui: a"))
        self.assertEqual(len(self.sent), 1)

    async def test_preview_is_private_and_changes_nothing(self):
        self.bot.monitor = MagicMock()
        await self.bot.setup_hook()
        try:
            self.bot.service.upstream.catui_commits = AsyncMock(return_value=[commit(2, "ui: b"), commit(1, "ui: a")])
            command = self.bot.tree.get_command("commit-preview", guild=discord.Object(id=self.bot.config.guild_id))
            followup = AsyncMock()
            await command.callback(SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()), followup=SimpleNamespace(send=followup)), count=1)
            self.assertTrue(followup.call_args.kwargs["ephemeral"])
            self.assertEqual(followup.call_args.kwargs["embed"].footer.text, "1 commit")
            self.assertEqual(self.sent, [])
            self.assertEqual(self.bot.state.announced_commits(), set())
        finally:
            await self.bot.session.close()
