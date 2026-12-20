"""Central settings, read from the .env file at the project root."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root = two levels above this file (backend/app/config.py -> root)
ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # Credentials from https://my.telegram.org -> API development tools
    api_id: int
    api_hash: str

    # Session file name (stored at data/<session_name>.session)
    session_name: str = "minha_conta"

    # Where videos are saved
    download_dir: Path = ROOT_DIR / "downloads"

    # How many videos to download at once (2-3 is ideal; beyond that Telegram
    # usually throttles and it gets no faster)
    max_parallel: int = 2

    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", env_file_encoding="utf-8")

    @property
    def session_path(self) -> Path:
        return ROOT_DIR / "data" / self.session_name

    @property
    def db_path(self) -> Path:
        """SQLite database: download history, pending queue, folder owners."""
        return ROOT_DIR / "data" / "telerilx.db"


settings = Settings()

# Make sure the folders exist before the app starts
settings.session_path.parent.mkdir(parents=True, exist_ok=True)
settings.download_dir.mkdir(parents=True, exist_ok=True)
