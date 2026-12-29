"""The server's theme token allowlist and the desktop's must be the same list."""
import re
from pathlib import Path

from tinyagentos.themes.schema import theme_vocabulary, validate_theme_config

CLIENT = Path(__file__).resolve().parents[2] / "desktop/src/theme/theme-config.ts"


def _client_tokens() -> set[str]:
    block = CLIENT.read_text(encoding="utf-8").split("ALLOWED_TOKENS = new Set<string>([")[1]
    return set(re.findall(r'"(--[a-z-]+)"', block.split("]);")[0]))


def test_server_and_desktop_allow_the_same_tokens():
    assert set(theme_vocabulary()["tokens"]) == _client_tokens()


def test_a_theme_may_set_the_words_on_its_accent():
    config = {"tokens": {"--color-on-accent": "#071412", "--color-scrollbar": "#888888"}}
    assert validate_theme_config(config)["tokens"] == config["tokens"]
