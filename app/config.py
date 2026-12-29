"""Application settings, read from NOTES_* environment variables."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration of one application instance."""

    # An empty variable counts as unset: FastAPI refuses to start with an empty title.
    model_config = SettingsConfigDict(env_prefix="NOTES_", env_ignore_empty=True)

    app_name: str = "Notes API"
    database_path: str = "notes.db"
