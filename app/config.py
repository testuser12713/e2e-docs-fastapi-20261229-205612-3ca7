"""Application settings, read from API_KEY and the NOTES_* environment variables."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration of one application instance."""

    # An empty variable counts as unset: FastAPI refuses to start with an empty title.
    model_config = SettingsConfigDict(
        env_prefix="NOTES_", env_ignore_empty=True, hide_input_in_errors=True
    )

    app_name: str = "Notes API"
    database_path: str = "notes.db"
    # Required: the alias keeps the NOTES_ prefix off the variable name.
    api_key: SecretStr = Field(validation_alias="API_KEY", min_length=1)
