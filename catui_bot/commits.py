"""The message that shows new commits of CATui."""
from datetime import datetime
import re
import discord
from .config import CATUI_REPO
from .release_notes import strip_emojis

SHOWN = 12
COLOR = 0xF28C28


def commit_from_github(item):
    """The parts used here, or None for a merge or something malformed."""
    details = item.get("commit") or {}
    title = str(details.get("message") or "").split("\n", 1)[0].strip()
    author = details.get("author") or {}
    sha = str(item.get("sha") or "")
    if not title or not re.fullmatch(r"[a-f0-9]{40}", sha) or len(item.get("parents") or []) > 1:
        return None
    account = item.get("author") or {}
    return {
        "sha": sha,
        "title": title,
        "url": f"https://github.com/{CATUI_REPO}/commit/{sha}",
        "author": str(account.get("login") or author.get("name") or "")[:80],
        "avatar": str(account.get("avatar_url") or ""),
        "date": str((details.get("committer") or author).get("date") or ""),
        # a rebase changes the sha but keeps these
        "key": f"{author.get('date')} {title}",
    }


def split_title(title):
    """"area: what changed" as ("Area", "What changed"); the area is empty without one."""
    title = strip_emojis(title).replace("`", "")
    match = re.match(r"^([A-Za-z][\w./ -]{0,30}?)(?:\([^)]*\))?!?:\s+(\S.*)$", title)
    area, text = match.groups() if match else ("", title)
    area = area.upper() if len(area) <= 2 else area[:1].upper() + area[1:].replace("_", " ")
    if len(text) > 150:
        text = text[:147].rstrip() + "..."
    return area, text[:1].upper() + text[1:]


def commits_embed(commits):
    """One card for commits given from the newest to the oldest, grouped by area."""
    areas = {}
    authors = {commit["author"] for commit in commits}
    for commit in reversed(commits[:SHOWN]):
        area, text = split_title(commit["title"])
        escaped = re.sub(r"([][*_~|<>])", r"\\\1", text)
        line = f"[{escaped}]({commit['url']})"
        if len(authors) > 1 and commit["author"]:
            line += f" - {discord.utils.escape_markdown(commit['author'])}"
        areas.setdefault(area, []).append(line)
    blocks = ["\n".join(([f"**{area}**"] if area else []) + lines) for area, lines in areas.items()]
    if len(commits) > SHOWN:
        blocks.append(f"[... {len(commits) - SHOWN} more](https://github.com/{CATUI_REPO}/commits)")

    newest = commits[0]
    embed = discord.Embed(description="\n\n".join(blocks), color=COLOR)
    if len(authors) == 1 and newest["author"]:
        embed.set_author(name=newest["author"], icon_url=newest["avatar"] or None)
    embed.set_footer(text="1 commit" if len(commits) == 1 else f"{len(commits)} commits")
    try:
        embed.timestamp = datetime.fromisoformat(newest["date"].replace("Z", "+00:00"))
    except ValueError:
        pass
    return embed
