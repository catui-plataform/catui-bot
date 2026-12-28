from dataclasses import dataclass
import os
from pathlib import Path
import re
from .openrouter import configured_models
ROOT = Path(__file__).resolve().parents[1]
CATUI_REPO = "catui-plataform/catui"
STORE_REPO = "catui-plataform/catui-store"
STORE_CORES = "store/windows/x86_64/cores"
# when CATUI_REPO was created again; issue numbers from before belong to the old one
CATUI_REPO_SINCE = 1798233079
BOT_REPO = "catui-plataform/catui-bot"
CORE_IDS = ("pcsx2", "eden", "rpcs3", "shadps4", "ppsspp", "cemu", "flycast")
CORE_NAMES = {"pcsx2": "PCSX2", "eden": "Eden", "rpcs3": "RPCS3", "shadps4": "shadPS4",
              "ppsspp": "PPSSPP", "cemu": "Cemu", "flycast": "Flycast"}
DEFAULT_ISSUES_CHANNEL_ID = 1460650067139756165
DEFAULT_RELEASE_CHANNEL_ID = 1461812248614928445
DEFAULT_COMMITS_CHANNEL_ID = 1586971843292700792
DEFAULT_ISSUES_REPO = CATUI_REPO
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")


@dataclass(frozen=True)
class Config:
    discord_token: str
    owner_id: int
    guild_id: int
    channel_id: int
    github_token: str
    signing_key: str
    llm_key: str
    llm_models: tuple
    interval: int
    state_path: Path
    updates_enabled: bool
    issues_channel_id: int = DEFAULT_ISSUES_CHANNEL_ID
    issues_repo: str = DEFAULT_ISSUES_REPO
    release_channel_id: int = DEFAULT_RELEASE_CHANNEL_ID
    commits_channel_id: int = DEFAULT_COMMITS_CHANNEL_ID

    @classmethod
    def load(cls):
        def required(name):
            value = os.environ.get(name, "").strip()
            if not value:
                raise ValueError(f"Configure {name} in the hosting environment")
            return value

        def snowflake(name):
            value = required(name)
            if not re.fullmatch(r"\d{15,22}", value):
                raise ValueError(f"{name} must be a Discord ID")
            return int(value)

        key = required("APPROVAL_SIGNING_KEY")
        if len(key) < 32:
            raise ValueError("APPROVAL_SIGNING_KEY must have at least 32 characters")
        issues_channel_raw = os.environ.get("ISSUES_CHANNEL_ID", "").strip()
        issues_channel_id = int(issues_channel_raw) if issues_channel_raw.isdigit() else DEFAULT_ISSUES_CHANNEL_ID
        issues_repo = os.environ.get("ISSUES_REPO", "").strip() or DEFAULT_ISSUES_REPO
        release_channel_raw = os.environ.get("RELEASE_CHANNEL_ID", "").strip()
        release_channel_id = int(release_channel_raw) if release_channel_raw.isdigit() else DEFAULT_RELEASE_CHANNEL_ID
        commits_channel_raw = os.environ.get("COMMITS_CHANNEL_ID", "").strip()
        commits_channel_id = int(commits_channel_raw) if commits_channel_raw.isdigit() else DEFAULT_COMMITS_CHANNEL_ID
        return cls(required("DISCORD_TOKEN"), snowflake("DISCORD_OWNER_ID"),
                   snowflake("DISCORD_GUILD_ID"), snowflake("DISCORD_CHANNEL_ID"),
                   required("GITHUB_TOKEN"), key, os.environ.get("OPENROUTER_API_KEY", "").strip(),
                   configured_models(),
                   max(300, int(os.environ.get("CHECK_INTERVAL_SECONDS", "3600"))),
                   Path(os.environ.get("STATE_PATH", "data/bot.sqlite3")),
                   os.environ.get("CORE_UPDATES_ENABLED", "true").lower() == "true",
                   issues_channel_id,
                   issues_repo,
                   release_channel_id,
                   commits_channel_id)
