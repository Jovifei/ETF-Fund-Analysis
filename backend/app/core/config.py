from __future__ import annotations

import json
import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from argon2 import Type, extract_parameters
from pydantic import AliasChoices, Field, FiniteFloat, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.analysis.contracts import AnalysisProvider
from app.market_context.contracts import RegistryConfig

PROJECT_ROOT = Path(__file__).resolve().parents[3]
_ANALYSIS_CONFIG_FIELDS = frozenset(
    {
        "analysis_enabled",
        "analysis_primary_provider",
        "analysis_primary_model",
        "analysis_primary_mode",
        "analysis_prompt_version",
        "analysis_schema_version",
        "analysis_max_input_chars",
        "analysis_codex_enabled",
        "analysis_anthropic_enabled",
        "analysis_deepseek_enabled",
        "openai_api_key",
        "anthropic_api_key",
        "deepseek_api_key",
        "analysis_codex_base_url",
        "analysis_anthropic_base_url",
        "analysis_deepseek_base_url",
        "analysis_codex_timeout_seconds",
        "analysis_anthropic_timeout_seconds",
        "analysis_deepseek_timeout_seconds",
    }
)
_UNSAFE_PRIVATE_ACCESS_TOKENS = frozenset(
    {
        "change-this-private-token-at-least-32-chars",
        "CHANGE_ME_AT_LEAST_32_RANDOM_CHARS",
    }
)


def _is_unsafe_private_access_token(value: str) -> bool:
    token = value.strip()
    return token in _UNSAFE_PRIVATE_ACCESS_TOKENS or token.upper().startswith("CHANGE_ME")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", PROJECT_ROOT / "deploy" / ".env.production"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    # SHADOW & LOCAL_DISPLAY only: never changes canonical providers, routes, users or DB.
    shadow_sync_enabled: bool = False
    shadow_sync_root: str = str(PROJECT_ROOT / '.local' / 'shadow-store')
    shadow_sync_code_sha: str = ''
    shadow_sync_config_hash: str = ''
    shadow_sync_producer_token: SecretStr = SecretStr('')
    shadow_sync_active_key_id: str = ''
    shadow_sync_signing_secret: SecretStr = SecretStr('')
    shadow_sync_max_bytes: int = Field(default=335544320, ge=1048576, le=536870912)
    shadow_sync_max_request_bytes: int = Field(default=16777216, ge=1024, le=33554432)
    shadow_sync_max_generations: int = Field(default=20, ge=2, le=100)

    # Local compute display v2 switch
    workspace_research_source: Literal["database", "local_bundle"] = "database"
    # Audited maintenance exceptions in local_bundle mode; only refresh_decision_board is honoured.
    display_only_allowed_tasks: list[str] = Field(default_factory=list)
    local_display_v2_store_root: str = str(PROJECT_ROOT / '.local' / 'local-display-v2')
    local_display_v2_max_bytes: int = Field(default=335544320, ge=1024, le=536870912)  # ~20 x 16MiB bundles
    local_display_v2_max_decompressed_bytes: int = Field(default=67108864, ge=1024, le=67108864)

    app_name: str = "中国 ETF/LOF 私有决策看板"
    app_env: Literal["development", "test", "production"] = "development"
    app_version: str = "1.0.17"
    timezone_name: str = Field(default="Asia/Shanghai", alias="TZ")

    database_url: str = "sqlite:///./fund_decision.sqlite3"
    auto_create_schema: bool = True
    sql_echo: bool = False

    auth_enabled: bool = True
    # Browser authentication is account/password based. This remains only as
    # an optional machine/API credential while existing CLI callers migrate.
    private_access_token: str = Field(default="", repr=False, exclude=True)
    # Machine-to-machine token for local-compute → remote display-snapshot sync.
    # Separate from browser sessions and legacy PRIVATE_ACCESS_TOKEN (POST-capable).
    display_snapshot_sync_token: SecretStr = Field(
        default=SecretStr(""),
        validation_alias="DISPLAY_SNAPSHOT_SYNC_TOKEN",
        repr=False,
        exclude=True,
    )
    display_snapshot_max_bytes: int = Field(
        default=2_000_000,
        validation_alias="DISPLAY_SNAPSHOT_MAX_BYTES",
        ge=10_000,
        le=10_000_000,
    )
    auth_username: str = Field(default="", validation_alias="AUTH_USERNAME", max_length=128)
    auth_email: str = Field(default="", validation_alias="AUTH_EMAIL", max_length=320)
    auth_password_hash: SecretStr = Field(
        default=SecretStr(""), validation_alias="AUTH_PASSWORD_HASH", repr=False, exclude=True
    )
    auth_session_secret: SecretStr = Field(
        default=SecretStr(""), validation_alias="AUTH_SESSION_SECRET", repr=False, exclude=True
    )
    auth_session_ttl_minutes: int = Field(
        default=480, validation_alias="AUTH_SESSION_TTL_MINUTES", ge=1, le=1440
    )
    auth_cookie_secure: bool = Field(default=True, validation_alias="AUTH_COOKIE_SECURE")
    # Fail-closed by default: self-service registration only opens when the
    # deployment explicitly sets REGISTRATION_ENABLED=true AND a secret invite
    # code. Never ship a usable default invite code.
    # 多周期分钟线（30m/60m）同步开关：生产默认关闭，真实数据资格后再显式启用；
    # Mock provider 不受此开关限制（本地演示需要，mock 永远 actionable=false）。
    minute_bars_enabled: bool = Field(default=False, validation_alias="MINUTE_BARS_ENABLED")
    registration_enabled: bool = Field(default=False, validation_alias="REGISTRATION_ENABLED")
    registration_invite_code: str = Field(default="", validation_alias="REGISTRATION_INVITE_CODE")
    trusted_proxy_headers: bool = False

    market_provider: Literal["mock", "tushare", "akshare", "ftshare", "public_composite", "composite", "yfinance"] = "mock"
    allow_mock_fallback: bool = False
    tushare_token: str = Field(default="", repr=False, exclude=True)
    tushare_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    tushare_realtime_candidates: str = "rt_etf_k,realtime_quote,rt_k"
    # ETF spot data is a paginated public response; the bounded child process
    # needs enough budget for all pages plus startup and serialization.
    akshare_timeout_seconds: float = Field(default=60.0, gt=0, le=120)
    # FTShare is an explicitly opt-in, read-only public source.  Bounds keep a
    # malformed or unexpectedly large upstream response from becoming a local
    # resource exhaustion vector.
    ftshare_enabled: bool = Field(default=False, validation_alias="FTSHARE_ENABLED")
    # Qualification is deliberately separate from enablement.  Operators must
    # run the bounded qualification script and explicitly set this value
    # before FTShare can enter a production fallback chain.
    ftshare_qualification: Literal["unverified", "qualified", "rejected", "unqualified"] = Field(
        default="unverified", validation_alias="FTSHARE_QUALIFICATION"
    )
    ftshare_daily_qualification: Literal["unverified", "qualified", "rejected", "unqualified"] = Field(
        default="unverified", validation_alias="FTSHARE_DAILY_QUALIFICATION"
    )
    ftshare_quote_qualification: Literal["unverified", "qualified", "rejected", "unqualified"] = Field(
        default="unverified", validation_alias="FTSHARE_QUOTE_QUALIFICATION"
    )
    ftshare_base_url: str = Field(
        default="https://market.ft.tech/gateway", validation_alias="FTSHARE_BASE_URL"
    )
    ftshare_allow_custom_base_url: bool = Field(
        default=False, validation_alias="FTSHARE_ALLOW_CUSTOM_BASE_URL"
    )
    ftshare_timeout_seconds: FiniteFloat = Field(
        default=20.0, validation_alias="FTSHARE_TIMEOUT_SECONDS", gt=0, le=120
    )
    ftshare_max_pages: int = Field(default=10, validation_alias="FTSHARE_MAX_PAGES", ge=1, le=100)
    ftshare_max_rows: int = Field(default=10_000, validation_alias="FTSHARE_MAX_ROWS", ge=1, le=100_000)
    ftshare_max_date_span_days: int = Field(
        default=366, validation_alias="FTSHARE_MAX_DATE_SPAN_DAYS", ge=1, le=3_650
    )
    ftshare_max_response_bytes: int = Field(
        default=2_000_000, validation_alias="FTSHARE_MAX_RESPONSE_BYTES", ge=1_024, le=20_000_000
    )
    news_rss_urls: str = ""
    news_rss_timeout_seconds: float = 20.0

    watchlist_path: Path = PROJECT_ROOT / "config" / "watchlist.json"
    strategy_path: Path = PROJECT_ROOT / "config" / "strategy.json"
    taxonomy_path: Path = PROJECT_ROOT / "config" / "sector_taxonomy.json"
    market_context_path: Path = PROJECT_ROOT / "config" / "market_context.json"
    board_catalog_path: Path = PROJECT_ROOT / "config" / "board_catalog.json"
    # Frozen HS300-tracking ETF list for the research-only passive ratio.
    # Runtime only reads it; the service refuses anything not marked confirmed.
    hs300_universe_path: Path = PROJECT_ROOT / "config" / "hs300_etf_universe.json"
    reports_dir: Path = PROJECT_ROOT / "reports"

    # Portfolio screenshot OCR is local-only by default.  The transient root
    # intentionally lives in the OS private temp area, never under reports.
    ocr_mode: Literal["local_paddle", "disabled", "cloud_review"] = Field(
        default="local_paddle", validation_alias="OCR_MODE"
    )
    ocr_cloud_review_enabled: bool = Field(default=False, validation_alias="OCR_CLOUD_REVIEW_ENABLED")
    ocr_transient_ttl_minutes: int = Field(default=15, validation_alias="OCR_TRANSIENT_TTL_MINUTES", ge=1, le=1440)
    ocr_max_bytes: int = Field(
        default=10 * 1024 * 1024,
        validation_alias=AliasChoices("OCR_MAX_IMAGE_BYTES", "OCR_MAX_BYTES"),
        ge=1024,
        le=50 * 1024 * 1024,
    )
    ocr_max_width: int = Field(default=12_000, validation_alias="OCR_MAX_WIDTH", ge=1, le=50_000)
    ocr_max_height: int = Field(default=12_000, validation_alias="OCR_MAX_HEIGHT", ge=1, le=50_000)
    ocr_max_pixels: int = Field(default=40_000_000, validation_alias="OCR_MAX_PIXELS", ge=1, le=100_000_000)
    ocr_timeout_seconds: FiniteFloat = Field(default=60.0, validation_alias="OCR_TIMEOUT_SECONDS", gt=0, le=300)
    ocr_transient_root: Path = Field(
        default_factory=lambda: Path(tempfile.gettempdir()) / "china-fund-decision" / "ocr-transient",
        validation_alias="OCR_TRANSIENT_ROOT",
    )
    ocr_local_model_dir: Path = Field(
        default=PROJECT_ROOT / "models" / "ocr", validation_alias="OCR_LOCAL_MODEL_DIR"
    )

    quote_refresh_minutes: int = 3
    signal_refresh_minutes: int = 15
    news_refresh_minutes: int = 30
    lunch_news_refresh_minutes: int = 10
    market_context_refresh_minutes: int = 15
    scheduler_tick_seconds: int = 30
    scheduler_enabled: bool = True
    # Disabled until the deployment's single scheduler and provider budgets are audited.
    balanced_refresh_enabled: bool = Field(default=False, validation_alias="BALANCED_REFRESH_ENABLED")

    llm_enabled: bool = False
    llm_api_base: str = "https://api.openai.com/v1"
    llm_api_key: str = Field(default="", repr=False, exclude=True)
    llm_model: str = ""
    llm_api_mode: Literal["chat_completions", "responses"] = "chat_completions"
    llm_timeout_seconds: float = 50.0
    llm_max_input_chars: int = 12000

    # Provider-neutral analysis gateway. Keys are SecretStr so settings reprs and
    # validation errors never disclose server-local credentials. ``OPENAI_API_KEY``
    # is the design name for the Codex/OpenAI Responses adapter.
    analysis_enabled: bool = Field(default=False, validation_alias="ANALYSIS_ENABLED")
    analysis_primary_provider: AnalysisProvider | None = Field(
        default=None, validation_alias="ANALYSIS_PRIMARY_PROVIDER"
    )
    analysis_primary_model: str = Field(default="", validation_alias="ANALYSIS_PRIMARY_MODEL", max_length=512)
    analysis_primary_mode: Literal["responses", "messages", "chat_completions"] = Field(
        default="responses", validation_alias="ANALYSIS_PRIMARY_MODE"
    )
    analysis_prompt_version: str = Field(
        default="analysis-v1", validation_alias="ANALYSIS_PROMPT_VERSION", max_length=512
    )
    analysis_schema_version: str = Field(
        default="analysis-v1", validation_alias="ANALYSIS_SCHEMA_VERSION", max_length=512
    )
    analysis_max_input_chars: int = Field(
        default=12000, validation_alias="ANALYSIS_MAX_INPUT_CHARS", gt=0, le=120000
    )

    analysis_codex_enabled: bool = Field(
        default=False, validation_alias=AliasChoices("ANALYSIS_CODEX_ENABLED", "ANALYSIS_OPENAI_ENABLED")
    )
    analysis_anthropic_enabled: bool = Field(default=False, validation_alias="ANALYSIS_ANTHROPIC_ENABLED")
    analysis_deepseek_enabled: bool = Field(default=False, validation_alias="ANALYSIS_DEEPSEEK_ENABLED")
    openai_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices(
            "OPENAI_API_KEY", "ANALYSIS_CODEX_API_KEY", "analysis_codex_api_key"
        ),
        repr=False,
    )
    anthropic_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="ANTHROPIC_API_KEY", repr=False
    )
    deepseek_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="DEEPSEEK_API_KEY", repr=False
    )
    analysis_codex_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias=AliasChoices("ANALYSIS_CODEX_BASE_URL", "OPENAI_BASE_URL"),
    )
    analysis_anthropic_base_url: str = Field(
        default="https://api.anthropic.com", validation_alias="ANALYSIS_ANTHROPIC_BASE_URL"
    )
    analysis_deepseek_base_url: str = Field(
        default="https://api.deepseek.com", validation_alias="ANALYSIS_DEEPSEEK_BASE_URL"
    )
    analysis_codex_timeout_seconds: FiniteFloat = Field(
        default=50.0,
        validation_alias=AliasChoices("ANALYSIS_CODEX_TIMEOUT_SECONDS", "ANALYSIS_OPENAI_TIMEOUT_SECONDS"),
        gt=0,
        le=300,
    )
    analysis_anthropic_timeout_seconds: FiniteFloat = Field(
        default=50.0, validation_alias="ANALYSIS_ANTHROPIC_TIMEOUT_SECONDS", gt=0, le=300
    )
    analysis_deepseek_timeout_seconds: FiniteFloat = Field(
        default=50.0, validation_alias="ANALYSIS_DEEPSEEK_TIMEOUT_SECONDS", gt=0, le=300
    )

    cors_origins: str = ""
    log_level: str = "INFO"

    @field_validator("private_access_token")
    @classmethod
    def validate_token(cls, value: str) -> str:
        value = value.strip()
        if value and len(value) < 16:
            raise ValueError("PRIVATE_ACCESS_TOKEN 至少 16 个字符；生产环境建议 32 个以上")
        return value

    @field_validator("auth_username", "auth_email")
    @classmethod
    def normalize_auth_identifiers(cls, value: str) -> str:
        return value.strip().casefold()

    @model_validator(mode="after")
    def validate_auth_password_hash(self) -> Settings:
        password_hash = self.auth_password_hash.get_secret_value()
        if not password_hash:
            return self
        if not password_hash.startswith("$argon2id$"):
            raise ValueError("AUTH_PASSWORD_HASH 必须是 Argon2id 哈希")
        try:
            parameters = extract_parameters(password_hash)
        except Exception as exc:
            raise ValueError("AUTH_PASSWORD_HASH 不是有效的 Argon2id 哈希") from exc
        if parameters.type != Type.ID:
            raise ValueError("AUTH_PASSWORD_HASH 必须是 Argon2id 哈希")
        return self

    @field_validator("quote_refresh_minutes")
    @classmethod
    def validate_quote_interval(cls, value: int) -> int:
        if not 1 <= value <= 60:
            raise ValueError("QUOTE_REFRESH_MINUTES 必须在 1-60")
        return value

    @field_validator("signal_refresh_minutes")
    @classmethod
    def validate_signal_interval(cls, value: int) -> int:
        if not 5 <= value <= 120:
            raise ValueError("SIGNAL_REFRESH_MINUTES 必须在 5-120")
        return value

    @field_validator("market_context_refresh_minutes")
    @classmethod
    def validate_market_context_interval(cls, value: int) -> int:
        if not 5 <= value <= 1440:
            raise ValueError("MARKET_CONTEXT_REFRESH_MINUTES 必须在 5-1440")
        return value

    @field_validator(
        "analysis_primary_provider",
        "analysis_primary_model",
        "analysis_primary_mode",
        "analysis_prompt_version",
        "analysis_schema_version",
        mode="before",
    )
    @classmethod
    def trim_analysis_identifiers(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


    @model_validator(mode="after")
    def validate_production_secrets(self) -> Settings:
        if self.app_env == "production":
            if "auth_enabled" not in self.model_fields_set:
                raise ValueError("生产环境必须显式配置 AUTH_ENABLED")
            if not self.auth_enabled:
                raise ValueError("生产环境必须配置 AUTH_ENABLED=true")
            if not self.auth_cookie_secure:
                raise ValueError("生产环境 AUTH_COOKIE_SECURE 必须为 true")
            if not self.database_url.startswith(("postgresql://", "postgresql+psycopg://")):
                raise ValueError("生产环境数据库会话认证必须使用 PostgreSQL DATABASE_URL")
            if self.auto_create_schema:
                raise ValueError("生产环境数据库会话认证必须关闭 AUTO_CREATE_SCHEMA")
            obsolete = (
                self.auth_username,
                self.auth_email,
                self.auth_password_hash.get_secret_value(),
                self.auth_session_secret.get_secret_value(),
                self.private_access_token,
            )
            if any(obsolete):
                raise ValueError("生产环境数据库会话认证不支持 AUTH_USERNAME、AUTH_EMAIL、AUTH_PASSWORD_HASH、AUTH_SESSION_SECRET 或 legacy Bearer")
            if self.llm_enabled and not (self.llm_api_key and self.llm_model):
                raise ValueError("LLM_ENABLED=true 时必须配置 LLM_API_KEY 与 LLM_MODEL")
        return self

    @property
    def password_auth_configured(self) -> bool:
        return bool(
            self.auth_username
            and self.auth_password_hash.get_secret_value()
            and self.auth_session_secret.get_secret_value()
        )


    @property
    def display_snapshot_sync_configured(self) -> bool:
        token = self.display_snapshot_sync_token.get_secret_value().strip()
        return bool(token) and len(token) >= 16 and not _is_unsafe_private_access_token(token)

    @property
    def legacy_bearer_configured(self) -> bool:
        """Whether the optional legacy credential is non-placeholder and usable."""

        token = self.private_access_token.strip()
        return self.app_env != "production" and bool(token and not _is_unsafe_private_access_token(token))

    @model_validator(mode="after")
    def validate_ocr_configuration(self) -> Settings:
        if self.ocr_mode == "cloud_review" and not self.ocr_cloud_review_enabled:
            raise ValueError("OCR_MODE=cloud_review requires OCR_CLOUD_REVIEW_ENABLED=true")
        if self.ocr_mode == "disabled":
            return self
        transient = self.ocr_transient_root.resolve()
        reports = self.reports_dir.resolve()
        protected = (
            reports,
            (PROJECT_ROOT / "backend" / "app" / "static").resolve(),
            (PROJECT_ROOT / "backend" / "app").resolve(),
            self.ocr_local_model_dir.resolve(),
        )
        if any(transient == item or transient.is_relative_to(item) or item.is_relative_to(transient) for item in protected):
            raise ValueError("OCR_TRANSIENT_ROOT must be private and separate from reports, source, static, and models")
        if self.ocr_transient_root.is_symlink():
            raise ValueError("OCR_TRANSIENT_ROOT must not be a symlink")
        if transient == Path(transient.anchor):
            raise ValueError("OCR_TRANSIENT_ROOT must not be a filesystem root")
        if self.app_env == "production":
            if os.name == "nt":
                raise ValueError("生产环境 OCR 暂不支持无法可靠验证私有目录 ACL 的 Windows 主机")
            if not self.ocr_transient_root.is_dir():
                raise ValueError("生产环境必须配置已存在的 OCR_TRANSIENT_ROOT")
            # Windows ACL/private-directory validation remains a deployment
            # gate; C2 creates session subdirectories with restrictive ACLs.
            if os.name != "nt":
                mode = self.ocr_transient_root.stat().st_mode
                if mode & 0o077:
                    raise ValueError("生产环境 OCR_TRANSIENT_ROOT 必须是私有 POSIX 目录")
        if self.app_env == "production" and self.ocr_mode == "local_paddle":
            if not self.ocr_local_model_dir.is_dir():
                raise ValueError("生产环境 local_paddle 必须配置已存在的 OCR_LOCAL_MODEL_DIR")
        return self

    @property
    def analysis_codex_api_key(self) -> SecretStr:
        """Compatibility property for the Codex/OpenAI provider-specific name."""
        return self.openai_api_key

    @model_validator(mode="after")
    def validate_analysis_configuration(self) -> Settings:
        """Resolve the one-primary contract and reject ambiguous configurations."""
        explicit_new = self.model_fields_set.intersection(_ANALYSIS_CONFIG_FIELDS)
        legacy_provider = (
            AnalysisProvider.CODEX_OPENAI_RESPONSES
            if self.llm_api_mode == "responses"
            else AnalysisProvider.DEEPSEEK_OPENAI_COMPATIBLE
        )
        if self.llm_enabled and explicit_new:
            raise ValueError("legacy LLM 不得与显式 analysis 配置混用")
        elif self.llm_enabled:
            # One-release bridge for the original LLM_* settings. Responses mode
            # maps to Codex/OpenAI; chat-completions mode maps to the compatible
            # provider. Existing LLM fields remain available to legacy services.
            self.analysis_enabled = True
            if self.analysis_primary_provider is None:
                self.analysis_primary_provider = legacy_provider
            if not self.analysis_primary_model:
                self.analysis_primary_model = self.llm_model.strip()
            if self.analysis_primary_provider == AnalysisProvider.CODEX_OPENAI_RESPONSES:
                if not self.openai_api_key.get_secret_value():
                    self.openai_api_key = SecretStr(self.llm_api_key)
                if self.analysis_codex_base_url == "https://api.openai.com/v1":
                    self.analysis_codex_base_url = self.llm_api_base
                self.analysis_codex_enabled = True
                self.analysis_primary_mode = "responses"
            elif self.analysis_primary_provider == AnalysisProvider.DEEPSEEK_OPENAI_COMPATIBLE:
                if not self.deepseek_api_key.get_secret_value():
                    self.deepseek_api_key = SecretStr(self.llm_api_key)
                if self.analysis_deepseek_base_url == "https://api.deepseek.com":
                    self.analysis_deepseek_base_url = self.llm_api_base
                self.analysis_deepseek_enabled = True
                self.analysis_primary_mode = "chat_completions"

        if not self.analysis_enabled:
            return self

        if self.analysis_primary_provider is None:
            raise ValueError("ANALYSIS_ENABLED=true 时必须配置 ANALYSIS_PRIMARY_PROVIDER")
        enabled = {
            AnalysisProvider.CODEX_OPENAI_RESPONSES: self.analysis_codex_enabled,
            AnalysisProvider.ANTHROPIC_MESSAGES: self.analysis_anthropic_enabled,
            AnalysisProvider.DEEPSEEK_OPENAI_COMPATIBLE: self.analysis_deepseek_enabled,
        }
        explicitly_enabled = [provider for provider, flag in enabled.items() if flag]
        if len(explicitly_enabled) != 1 or explicitly_enabled[0] != self.analysis_primary_provider:
            raise ValueError("分析配置必须且只能启用一个与主 provider 一致的 provider")

        if not self.analysis_primary_model.strip():
            raise ValueError("ANALYSIS_ENABLED=true 时必须配置 ANALYSIS_PRIMARY_MODEL")
        if not self.analysis_prompt_version.strip() or not self.analysis_schema_version.strip():
            raise ValueError("分析配置的 prompt/schema version 不能为空")
        required_key = {
            AnalysisProvider.CODEX_OPENAI_RESPONSES: self.openai_api_key,
            AnalysisProvider.ANTHROPIC_MESSAGES: self.anthropic_api_key,
            AnalysisProvider.DEEPSEEK_OPENAI_COMPATIBLE: self.deepseek_api_key,
        }[self.analysis_primary_provider]
        if not required_key.get_secret_value():
            raise ValueError("分析主 provider 缺少必需的 API key")
        expected_modes = {
            AnalysisProvider.CODEX_OPENAI_RESPONSES: "responses",
            AnalysisProvider.ANTHROPIC_MESSAGES: "messages",
        }
        expected_mode = expected_modes.get(self.analysis_primary_provider)
        if expected_mode is not None and self.analysis_primary_mode != expected_mode:
            raise ValueError("分析主 provider 与 ANALYSIS_PRIMARY_MODE 不一致")
        if self.analysis_primary_provider == AnalysisProvider.DEEPSEEK_OPENAI_COMPATIBLE and self.analysis_primary_mode not in {
            "chat_completions",
            "responses",
        }:
            raise ValueError("DeepSeek 兼容 provider 只支持 chat_completions 或 responses 模式")
        return self

    @property
    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone_name)

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def news_rss_url_list(self) -> list[str]:
        normalized = self.news_rss_urls.replace("\n", ",").replace(";", ",")
        return [item.strip() for item in normalized.split(",") if item.strip()]

    def load_strategy(self) -> dict:
        data = json.loads(self.strategy_path.read_text(encoding="utf-8"))
        intervals = data.setdefault("intervals", {})
        intervals["quote_minutes"] = self.quote_refresh_minutes
        intervals["signal_minutes"] = self.signal_refresh_minutes
        intervals["news_minutes"] = self.news_refresh_minutes
        intervals["lunch_news_minutes"] = self.lunch_news_refresh_minutes
        return data

    def load_watchlist(self) -> dict:
        return json.loads(self.watchlist_path.read_text(encoding="utf-8"))

    def load_taxonomy(self) -> dict:
        return json.loads(self.taxonomy_path.read_text(encoding="utf-8"))

    def load_market_context(self) -> RegistryConfig:
        return RegistryConfig.model_validate(json.loads(self.market_context_path.read_text(encoding="utf-8")))

    def load_board_catalog(self) -> dict:
        return json.loads(self.board_catalog_path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
