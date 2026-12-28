from pathlib import Path
from typing import Literal, Self

from pydantic import Field, HttpUrl, RedisDsn, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    postgres_password: SecretStr = Field(min_length=1)
    app_db_password: SecretStr = Field(min_length=16)
    registration_open: bool = True
    production: bool = False
    session_idle_seconds: int = Field(default=1800, ge=1)
    session_lifetime_seconds: int = Field(default=86400, ge=1)
    session_limit: int = Field(default=5, ge=1, le=100)
    auth_rate_limit: int = Field(default=30, ge=1)
    request_limit: int = Field(default=300, ge=1)
    profile: Literal["standard", "lite", "development", "evaluation"] = "standard"
    log_dir: Path = Path("data/logs")
    log_days: int = Field(default=14, ge=1, le=365)
    job_days: int = Field(default=30, ge=1, le=365)
    stale_minutes: int = Field(default=60, ge=10, le=1440)
    metrics_token: SecretStr | None = None
    postgres_host: str = Field(default="127.0.0.1", min_length=1)
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_user: str = Field(default="doclens", min_length=1)
    postgres_db: str = Field(default="doclens", min_length=1)
    redis_url: RedisDsn = RedisDsn("redis://127.0.0.1:6379/0")
    ollama_url: HttpUrl = HttpUrl("http://127.0.0.1:11434")
    smtp_host: str = Field(default="127.0.0.1", min_length=1)
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    storage_dir: Path = Path("data/files")
    model_dir: Path = Path("data/models")
    jobs_inline: bool = False
    upload_bytes: int = Field(default=50 * 1024 * 1024, ge=1)
    batch_bytes: int = Field(default=128 * 1024 * 1024, ge=1)
    library_bytes: int = Field(default=1024 * 1024 * 1024, ge=1)
    max_files: int = Field(default=10, ge=1, le=100)
    max_pages: int = Field(default=500, ge=1)
    max_chunks: int = Field(default=4096, ge=1)
    chunk_tokens: int = Field(default=384, ge=32, le=480)
    chunk_overlap: int = Field(default=64, ge=0, le=256)
    inference_threads: int = Field(default=3, ge=1, le=16)
    pipeline_version: int = Field(default=4, ge=1, le=4)
    semantic_limit: int = Field(default=20, ge=1, le=100)
    lexical_limit: int = Field(default=20, ge=1, le=100)
    rerank_limit: int = Field(default=15, ge=1, le=100)
    evidence_limit: int = Field(default=5, ge=1, le=20)
    relevance_threshold: float = Field(default=0.58, ge=0, le=1)
    ollama_model: str = "qwen2.5:3b"
    context_tokens: int = Field(default=4096, ge=1024, le=32768)
    output_tokens: int = Field(default=512, ge=32, le=2048)
    temperature: float = Field(default=0.1, ge=0, le=2)
    model_timeout: float = Field(default=180, ge=1, le=600)
    generation_concurrency: int = Field(default=1, ge=1, le=16)
    diagnostic_days: int = Field(default=7, ge=1, le=365)
    cloud_endpoint: HttpUrl | None = None
    cloud_model: str = ""
    cloud_key: SecretStr | None = None

    @property
    def cloud_available(self) -> bool:
        return bool(
            self.cloud_endpoint
            and self.cloud_model.strip()
            and self.cloud_key
            and self.cloud_key.get_secret_value().strip()
        )

    @field_validator("cloud_endpoint", "metrics_token", "cloud_key", mode="before")
    @classmethod
    def empty_optional(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def validate_limits(self) -> Self:
        if self.profile == "lite":
            self.pipeline_version = min(2, self.pipeline_version)
            self.inference_threads = min(self.inference_threads, 2)
            self.generation_concurrency = 1
        if self.chunk_overlap >= self.chunk_tokens:
            raise ValueError("CHUNK_OVERLAP must be less than CHUNK_TOKENS")
        if self.output_tokens + 512 >= self.context_tokens:
            raise ValueError("Reserve prompt space in CONTEXT_TOKENS")
        if self.cloud_endpoint and (
            self.cloud_endpoint.scheme != "https"
            or self.cloud_endpoint.username
            or self.cloud_endpoint.password
            or self.cloud_endpoint.query
            or self.cloud_endpoint.fragment
        ):
            raise ValueError("CLOUD_ENDPOINT must be HTTPS with no credentials or query parameters")
        return self
