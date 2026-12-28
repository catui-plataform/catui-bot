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
    parents = item.get("parents") or []
    if not title or not re.fullmatch(r"[a-f0-9]{40}", sha) or len(parents) > 1:
        return None
    account = item.get("author") or {}
    return {
        "sha": sha,
        "title": title,
        "parent": str(parents[0].get("sha") or "") if parents else "",
        "author": str(account.get("login") or author.get("name") or "")[:80],
        "date": str((details.get("committer") or author).get("date") or ""),
        # a rebase changes the sha but keeps these
        "key": f"{author.get('date')} {title}",
    }


def split_title(title):
    """"area: what changed" as ("area", "What changed"); the area is empty without one."""
    title = strip_emojis(title).replace("`", "")
    match = re.match(r"^([A-Za-z][\w./ -]{0,30}?)(?:\([^)]*\))?!?:\s+(\S.*)$", title)
    area, text = match.groups() if match else ("", title)
    if len(text) > 150:
        text = text[:147].rstrip() + "..."
    return area.lower(), text[:1].upper() + text[1:]


def commits_url(commits):
    """The page with the changes of all of them, given from the newest to the oldest."""
    base = f"https://github.com/{CATUI_REPO}"
    if len(commits) == 1:
        return f"{base}/commit/{commits[0]['sha']}"
    if commits[-1]["parent"]:
        return f"{base}/compare/{commits[-1]['parent']}...{commits[0]['sha']}"
    return f"{base}/commits/{commits[0]['sha']}"


def escape(text):
    return re.sub(r"([\\*_~|<>\[\]])", r"\\\1", text)


def commits_embed(commits):
    authors = {commit["author"] for commit in commits}
    lines = []
    for commit in commits[:SHOWN]:
        area, text = split_title(commit["title"])
        line = f"`{area}` {escape(text)}" if area else escape(text)
        if len(authors) > 1 and commit["author"]:
            line += f" - {escape(commit['author'])}"
        lines.append(line)
    if len(commits) > SHOWN:
        lines.append(f"... {len(commits) - SHOWN} more")

    title = "New commit" if len(commits) == 1 else f"{len(commits)} new commits"
    embed = discord.Embed(title=title, description="\n".join(lines), color=COLOR)
    if len(authors) == 1 and commits[0]["author"]:
        embed.set_footer(text="by " + commits[0]["author"])
    try:
        embed.timestamp = datetime.fromisoformat(commits[0]["date"].replace("Z", "+00:00"))
    except ValueError:
        pass
    return embed


def commits_message(commits):
    """Arguments of the message for commits given from the newest to the oldest."""
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="View on GitHub", url=commits_url(commits)))
    return {"embed": commits_embed(commits), "view": view}
