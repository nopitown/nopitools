"""Settings, read from environment variables or `.env`."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Gemini: required, so the server refuses to start without them
    gemini_api_key: str = Field(min_length=1)
    text_model: str = Field(min_length=1)
    image_model: str = Field(min_length=1)

    # Protection
    client_secret: str = Field(min_length=16)
    redis_url: str = "redis://localhost:6379/0"
    daily_limit_per_ip: int = Field(10, ge=0)
    daily_limit_total: int = Field(30, ge=0)
    trusted_proxies: str = ""

    # Agent caps, per request
    agent_model_call_limit: int = Field(10, ge=5)
    agent_tool_call_limit: int = Field(10, ge=4)

    # Requests
    max_variation_chars: int = Field(300, ge=1)

    # Most accessories (faces, logos, illustrations...) sent with one infographic
    max_accessories: int = Field(3, ge=0, le=10)

    # Proportion of generated images, e.g. "1:1" or "4:5"
    image_aspect_ratio: str = "1:1"

    # Directus MCP
    directus_mcp_url: str = ""
    directus_token: str = ""
    directus_posts_collection: str = "posts"

    # Relative output paths are based on the data directory.
    data_dir: Path = Path(".")
    output_dir: Path = Path("output")

    @property
    def output_root(self) -> Path:
        return self.data_dir / self.output_dir

    def output_path(self, path: Path) -> str:
        """Keep paths under DATA_DIR relative in API responses."""
        if path.is_relative_to(self.data_dir):
            return str(path.relative_to(self.data_dir))
        return str(path.absolute())

    @property
    def trusted_proxy_set(self) -> set[str]:
        return {p.strip() for p in self.trusted_proxies.split(",") if p.strip()}

    @property
    def max_variations(self) -> int:
        """Most icons one request may ask for: one tool call per icon,
        and one model call per icon plus a final answer."""
        return min(self.agent_tool_call_limit, self.agent_model_call_limit - 1)
