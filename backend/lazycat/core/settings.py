"""User settings, plus the one-time move from the old .env setup."""

import json
import os
from dataclasses import asdict, dataclass, field, fields

from lazycat.core import secrets
from lazycat.core.log import log
from lazycat.core.paths import data_dir, legacy_dirs

DEFAULT_MODEL = "claude-sonnet-5"
_KEY_PLACEHOLDER = "sk-ant-..."


@dataclass
class Settings:
    watch_folder: str = field(default_factory=lambda: os.path.expanduser("~\\Downloads"))
    library_folders: list[str] = field(default_factory=list)
    model: str = DEFAULT_MODEL
    theme: str = "system"  # system | light | dark
    popup: bool = True  # bring the panel back when a file needs an answer
    sign_in: bool = True  # without an API key, use the sign-in found on this computer
    panel_x: int | None = None
    panel_y: int | None = None

    @property
    def ready(self):
        """Whether there is anywhere to put files yet."""
        return bool(self.library_folders)

    def save(self):
        target = data_dir() / "settings.json"
        partial = target.with_suffix(".tmp")
        partial.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(partial, target)


def true_path(path):
    """The path as Windows itself spells it. Without this, "c:\\docs" and
    "C:\\Docs" would look like two folders holding copies of each other."""
    path = os.path.abspath(os.path.expandvars(os.path.expanduser(path.strip().strip('"'))))
    try:
        real = os.path.realpath(path, strict=True)
    except OSError:
        return path
    return real if os.path.normcase(real) == os.path.normcase(path) else path


def load():
    path = data_dir() / "settings.json"
    if not path.exists():
        settings = _from_legacy_env()
        settings.save()
        return settings
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
        known = {f.name for f in fields(Settings)}
        return Settings(**{key: value for key, value in stored.items() if key in known})
    except (OSError, ValueError, TypeError):
        log.exception("settings.json is unreadable; using defaults")
        return Settings()


def read_env_file(path):
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, separator, value = line.partition("=")
        if separator and not key.lstrip().startswith("#"):
            values[key.strip()] = value.strip().strip("\"'")
    return values


def _from_legacy_env():
    """First launch: carry over what the old version had in its .env."""
    settings = Settings()
    env = next((read_env_file(folder / ".env") for folder in legacy_dirs() if (folder / ".env").is_file()), {})
    if env.get("WATCH_FOLDER"):
        settings.watch_folder = true_path(env["WATCH_FOLDER"])
    folders = [true_path(p) for p in env.get("ROOT_FOLDERS", "").split(",") if p.strip()]
    settings.library_folders = [folder for folder in folders if os.path.isdir(folder)]
    settings.model = env.get("CLAUDE_MODEL") or settings.model
    key = env.get("ANTHROPIC_API_KEY", "")
    if key and key != _KEY_PLACEHOLDER and not secrets.read_api_key():
        try:
            secrets.write_api_key(key)
        except OSError:
            log.exception("Couldn't store the API key in Credential Manager")
    if env:
        log.info("Imported settings from the old .env")
    return settings
