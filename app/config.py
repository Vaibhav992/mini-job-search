from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

PROVIDERS = {
    "deepseek": ("https://api.deepseek.com", "deepseek-flash"),
    "openrouter": ("https://openrouter.ai/api/v1", "deepseek/deepseek-v4.1-flash"),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = ""
    llm_provider: Literal["deepseek", "openrouter"] = "deepseek"
    deepseek_api_key: str = ""
    openrouter_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    api_url: str = ""

    @property
    def llm_key(self) -> str:
        return self.deepseek_api_key if self.llm_provider == "deepseek" else self.openrouter_api_key

    @property
    def base_url(self) -> str:
        return (self.llm_base_url or PROVIDERS[self.llm_provider][0]).rstrip("/")

    @property
    def model(self) -> str:
        return self.llm_model or PROVIDERS[self.llm_provider][1]


settings = Settings()
