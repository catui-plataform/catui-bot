"""Turn the notes of a CATui release into its Discord announcement."""
import re
from urllib.parse import quote, unquote
from .config import CATUI_REPO

WEBSITE = "https://catui.xyz/"
MESSAGE_LIMIT = 2000
EMBED_LIMIT = 4096

EMOJI_PATTERN = re.compile(
    "[\U0001F000-\U0001FAFF"  # pictographs, flags, enclosed characters
    "\u2300-\u23FF\u2600-\u27BF\u2B05-\u2B55"  # technical, misc symbols, dingbats, stars
    "\u24C2\u3030\u303D\u3297\u3299\uFE0F\u200D]+"
)
LINK = re.compile(r"\[([^\]]+)\]\((https?://[^\s)]+(?:\([^\s)]*\)[^\s)]*)*)\)")
URL = re.compile(r"https?://[^\s<>]+")
HTML = re.compile(r"<!--.*?-->|</?(?:a|b|br|center|details|div|em|h\d|i|img|p|picture|source|strong|sub|summary|sup|video)\b[^>]*>",
                  re.IGNORECASE | re.DOTALL)
BULLET = re.compile(r"^(\s*)[•*\-+]\s+(.*)$")


def strip_emojis(text):
    return EMOJI_PATTERN.sub("", str(text or "")).strip()


def release_url(tag):
    return f"https://github.com/{CATUI_REPO}/releases/tag/{quote(tag, safe='')}"


def mentions_release(text, tag):
    """Whether a message already links to this release, whatever the repository was called."""
    ending = "/releases/tag/" + tag.lower()
    return any(word.rstrip("*>.,;").endswith(ending) for word in unquote(text).lower().split())


def _is_redundant(url):
    """The website and the release have their own lines at the end."""
    return "catui.xyz" in url or "/releases/tag/" in url or url.rstrip("/").endswith("/releases")


class _Notes:
    def __init__(self, body):
        self.intro = []
        self.sections = {}  # title -> [(kind, text)]
        self.info = []
        self.credits = []
        self.links = {}  # url -> label
        self.seen = set()
        self._read(HTML.sub("", re.sub(r"!\[[^\]]*\]\([^)]*\)", "", strip_emojis(body))))

    def _inline(self, text):
        def named(match):
            label, url = match.group(1).strip("*_` "), match.group(2)
            if not _is_redundant(url):
                self.links.setdefault(url, label)
            return label

        def bare(match):
            url = match.group(0).rstrip("*.,;:)")
            if not _is_redundant(url):
                self.links.setdefault(url, "")
            return re.sub(r"^https?://(?:www\.)?([^/]+).*$", r"\1", url) + match.group(0)[len(url):]

        text = URL.sub(bare, LINK.sub(named, text))
        text = re.sub(r"\*\*|`", "", text)
        text = re.sub(r"(?<![\w*])[*_](\S(?:.*?\S)?)[*_](?![\w*])", r"\1", text)
        return re.sub(r"\s+", " ", text).strip()

    def _add(self, target, kind, text):
        key = re.sub(r"\W+", "", text).lower()
        if key and key not in self.seen:
            self.seen.add(key)
            target.append((kind, text))

    def _read(self, body):
        title, items, after_blank = None, None, False
        in_credits = False
        for raw in body.splitlines():
            line = raw.strip()
            if not line or re.fullmatch(r"[-*_]{3,}", line):
                after_blank = True
                continue
            was_blank, after_blank = after_blank, False

            heading = re.match(r"^#{1,6}\s+(.+?)\s*#*$", line)
            if heading:
                title = self._inline(heading.group(1)).rstrip(":").upper()
                in_credits = "CREDIT" in title
                items = None if in_credits else self.sections.setdefault(title, [])
                continue
            if re.match(r"^\W*(?:website|download|full changelog)\W*:?\W*https?://", line, re.IGNORECASE):
                continue
            # a line of nothing but links is the footer of the release page
            if not in_credits and LINK.search(line) and not re.search(r"\w", LINK.sub("", line)):
                continue

            bullet = BULLET.match(raw)
            if in_credits:
                urls = [url.rstrip("*.,;:)") for url in URL.findall(line)]
                self.credits += [url for url in urls if url not in self.credits]
                if not urls and self.credits and was_blank:
                    self._add(self.info, "text", self._inline(line))
                continue
            if bullet:
                nested = len(bullet.group(1).expandtabs(4)) >= 2
                text = self._inline(bullet.group(2))
                if items is None:
                    title, items = "WHAT'S NEW", self.sections.setdefault("WHAT'S NEW", [])
                self._add(items, "sub" if nested else "item", text)
            elif items is None:
                self._add(self.intro, "text", self._inline(line))
            elif items and items[-1][0] != "text" and not was_blank:
                kind, text = items[-1]
                items[-1] = (kind, text + " " + self._inline(line))
            elif any(kind != "text" for kind, _ in items):
                # prose after a list is about the whole release, not the list
                self._add(self.info, "text", self._inline(line))
            else:
                self._add(items, "text", self._inline(line))


def _block(entries, spaced):
    lines = []
    for index, (kind, text) in enumerate(entries):
        if kind == "text":
            lines.append(text)
            continue
        if kind == "item" and index and spaced:
            lines.append("")
        text = text if text.endswith(("!", "?")) else text.rstrip(".;") + ";"
        lines.append(("  - " if kind == "sub" else "- ") + text)
    return "\n".join(lines)


def format_release(tag, name, body):
    notes = _Notes(body)
    version = re.sub(r"^catui\b[\s|:\-]*", "", strip_emojis(name or tag), flags=re.IGNORECASE) or tag

    footer = []
    if notes.credits:
        footer.append("**Credits:**\n" + "\n".join(notes.credits) + "\n")
    footer += [f"**{label}:** {url}" if label else url
               for url, label in notes.links.items() if url not in notes.credits]
    footer += [f"**Website:** {WEBSITE}", f"**Release:** {release_url(tag)}"]
    footer = "\n".join(footer)

    def render(spaced):
        parts = [f"# CATUI | {version.upper()}", _block(notes.intro, spaced)]
        parts += [f"# {title}\n{_block(entries, spaced)}" for title, entries in notes.sections.items() if entries]
        if notes.info:
            parts.append("# RELEASE INFO\n" + _block(notes.info, spaced))
        return "\n\n".join(part for part in parts if part)

    room = EMBED_LIMIT - len("```yaml\n\n```\n") - len(footer)
    text = render(True)
    if len(text) > room:
        text = render(False)
    if len(text) > room:
        ending = "\n\n# MORE\nThe full notes are on the release page."
        text = text[:room - len(ending)].rsplit("\n", 1)[0].rstrip() + ending
    return f"```yaml\n{text}\n```\n{footer}"
