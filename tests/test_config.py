import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from catui_bot.config import Config

ENVIRONMENT = {
    "DISCORD_TOKEN": "fixture-token",
    "DISCORD_OWNER_ID": "123456789012345678",
    "DISCORD_GUILD_ID": "234567890123456789",
    "DISCORD_CHANNEL_ID": "345678901234567890",
    "GITHUB_TOKEN": "fixture-github",
    "APPROVAL_SIGNING_KEY": "fixture" * 8,
}


class ConfigTests(unittest.TestCase):
    def test_host_environment_is_the_only_configuration_source(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, ENVIRONMENT, clear=True):
            root = Path(directory)
            (root / ".env").write_text("DISCORD_TOKEN=unused-file-token\n")
            with patch("catui_bot.config.ROOT", root):
                config = Config.load()
            self.assertEqual(config.discord_token, "fixture-token")
            self.assertTrue(config.updates_enabled)

    def test_dotenv_does_not_supply_missing_host_configuration(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            root = Path(directory)
            (root / ".env").write_text("\n".join(f"{key}={value}" for key, value in ENVIRONMENT.items()))
            with patch("catui_bot.config.ROOT", root), self.assertRaisesRegex(ValueError, "APPROVAL_SIGNING_KEY"):
                Config.load()

    def test_models_are_free_unless_configured(self):
        with patch.dict(os.environ, ENVIRONMENT, clear=True):
            models = Config.load().llm_models
        self.assertTrue(models)
        self.assertTrue(all(name.endswith(":free") for name in models))
        with patch.dict(os.environ, {**ENVIRONMENT, "OPENROUTER_MODELS": "a/b:free, c/d:free,"}, clear=True):
            self.assertEqual(Config.load().llm_models, ("a/b:free", "c/d:free"))
