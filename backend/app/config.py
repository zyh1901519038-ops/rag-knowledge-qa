from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_path: Path = Path("data/rag.db")
    web_dist: Path = Path(__file__).resolve().parents[2] / "web" / "dist"

    public_demo_mode: bool = False
    # Enable when the upstream proxy replaces client-supplied forwarding headers.
    trust_proxy_headers: bool = False
    chat_rate_limit: int = Field(default=20, ge=1)
    upload_rate_limit: int = Field(default=5, ge=1)
    eval_rate_limit: int = Field(default=3, ge=1)
    max_upload_bytes: int = Field(default=2 * 1024 * 1024, ge=1)
    max_chunks_per_doc: int = Field(default=200, ge=1)
    max_custom_docs: int = Field(default=15, ge=0)
    daily_token_budget: int = Field(default=200_000, ge=0)

    embed_api_key: SecretStr | None = None
    embed_base_url: str = "https://api.siliconflow.cn/v1"
    embed_model: str = "BAAI/bge-m3"
    embed_dimension: int = Field(default=1024, ge=1)
    rerank_api_key: SecretStr | None = None
    rerank_base_url: str = "https://api.siliconflow.cn/v1"
    rerank_model: str = "BAAI/bge-reranker-v2-m3"

    llm_api_key: SecretStr | None = None
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_model: str = "deepseek-chat"
    llm_max_tokens: int = Field(default=1024, ge=1)
    llm_offline: bool = False
    byok_allowed_hosts: list[str] = Field(default_factory=list)
