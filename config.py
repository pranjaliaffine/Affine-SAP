"""
config.py
=========

Centralised configuration loader for the SAP HANA Schema Validation Tool.

All secrets and environment-specific values are read from environment
variables (optionally populated from a local ``.env`` file). Nothing is
hardcoded, so the same code can be shipped across DEV / QA / PROD without
modification.

Environment variables used
--------------------------
SAP HANA connection:
    HANA_HOST        Hostname or IP of the SAP HANA server.
    HANA_PORT        SQL port (e.g. 30015 or 443 for HANA Cloud).
    HANA_USER        Database user.
    HANA_PASSWORD    Database password.
    HANA_ENCRYPT     "true"/"false" - enable TLS (default: true).
    HANA_SSL_VALIDATE_CERT
                     "true"/"false" - validate server certificate (default: true).
    HANA_SSL_TRUST_STORE
                     Trust store for TLS. "certifi" resolves the certifi CA
                     bundle; any other value is treated as a path; empty uses
                     the system default (default: "certifi").
    HANA_SSL_CRYPTO_PROVIDER
                     TLS crypto provider: "openssl", "commoncrypto",
                     "mscrypto", or "sapcrypto". On Windows a PEM trust store
                     (e.g. certifi) requires "openssl". Empty lets the driver
                     choose its platform default.
    HANA_CONNECT_TIMEOUT_MS
                     Connection timeout in milliseconds (default: 30000).

Tables to compare (CLI mode):
    SOURCE_SCHEMA    Schema name of the source table.
    SOURCE_TABLE     Source table name.
    TARGET_SCHEMA    Schema name of the target table.
    TARGET_TABLE     Target table name.

OpenAI:
    OPENAI_API_KEY              API key for the OpenAI project.
    OPENAI_MODEL                Model name to use for report generation
                                (default: "gpt-5").

Reporting:
    REPORT_OUTPUT_PATH          Optional path for the generated Markdown
                                report document. If unset, a timestamped file
                                is written to the current directory.

Table-level validation (direct SQL on business tables):
    VALIDATION_KEY_COLUMNS      Comma-separated business/PK columns. If unset,
                                defaults to BOOKING_RECORD_LOCATOR for the
                                standard BOOKING_DATA vs BOOKING_ANALYTICS pair.
    VALIDATION_DATE_COLUMN      Min/max date column (default: BOOKING_DATE_UTC).
    VALIDATION_LOAD_TIMESTAMP_COLUMN
                                MAX load/audit timestamp column (inferred if unset).
    VALIDATION_ENABLE_CHECKSUM  Enable row fingerprint (default: false).
    VALIDATION_CHECKSUM_MAX_ROWS
                                Skip checksum above this row count (default: 500000).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Optional

# Load variables from a local .env file if present. This is a no-op in
# environments where the variables are already exported (e.g. CI/CD).
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover - dotenv is an optional convenience.
    logging.getLogger(__name__).debug(
        "python-dotenv not installed; relying on process environment variables."
    )


class ConfigError(Exception):
    """Raised when a required configuration value is missing or invalid."""


def _get_required(name: str) -> str:
    """Return a required environment variable or raise :class:`ConfigError`.

    Args:
        name: The environment variable name.

    Returns:
        The environment variable value.

    Raises:
        ConfigError: If the variable is unset or empty.
    """
    value = os.getenv(name)
    if value is None or value.strip() == "":
        raise ConfigError(f"Required environment variable '{name}' is not set.")
    return value.strip()


def _get_bool(name: str, default: bool) -> bool:
    """Parse a boolean environment variable.

    Accepts ``true/false``, ``1/0``, ``yes/no`` (case-insensitive).
    """
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _get_int(name: str, default: int) -> int:
    """Parse an integer environment variable, falling back to a default."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"Environment variable '{name}' must be an integer.") from exc


def _resolve_trust_store(raw: Optional[str]) -> Optional[str]:
    """Resolve the ``HANA_SSL_TRUST_STORE`` setting to a usable path.

    Args:
        raw: The raw environment value.

    Returns:
        * ``None`` if unset/empty (use the system default trust store).
        * The certifi CA bundle path if the value is ``"certifi"``.
        * The value itself otherwise (treated as an explicit file path).

    Raises:
        ConfigError: If ``"certifi"`` is requested but not installed.
    """
    if raw is None or raw.strip() == "":
        return None

    value = raw.strip()
    if value.lower() == "certifi":
        try:
            import certifi
        except ImportError as exc:  # pragma: no cover - depends on env.
            raise ConfigError(
                "HANA_SSL_TRUST_STORE=certifi requires the 'certifi' package. "
                "Install it via 'pip install certifi'."
            ) from exc
        return certifi.where()

    return value


@dataclass(frozen=True)
class HanaConfig:
    """Immutable SAP HANA connection configuration."""

    host: str
    port: int
    user: str
    password: str
    encrypt: bool = True
    ssl_validate_cert: bool = True
    # Resolved absolute path to a PEM trust store, or None for system default.
    ssl_trust_store: Optional[str] = None
    # TLS crypto provider (e.g. "openssl"); None uses the driver default.
    ssl_crypto_provider: Optional[str] = None
    connect_timeout_ms: int = 30_000


@dataclass(frozen=True)
class TableRef:
    """A fully-qualified reference to a single table."""

    schema: str
    table: str


@dataclass(frozen=True)
class OpenAIConfig:
    """Immutable OpenAI configuration."""

    api_key: str
    model: str = "gpt-5"


# Business key for BOOKING_DATA vs BOOKING_ANALYTICS reconciliation (override in .env).
DEFAULT_VALIDATION_KEY_COLUMNS = "BOOKING_RECORD_LOCATOR"
DEFAULT_VALIDATION_DATE_COLUMN = "BOOKING_DATE_UTC"


@dataclass(frozen=True)
class TableValidationConfig:
    """Optional columns and flags for table-level data validation."""

    key_columns: Optional[str] = None
    date_column: Optional[str] = None
    load_timestamp_column: Optional[str] = None
    enable_checksum: bool = False
    checksum_max_rows: int = 500_000


def load_table_validation_config() -> TableValidationConfig:
    """Build table validation settings from environment variables."""
    key_raw = os.getenv("VALIDATION_KEY_COLUMNS")
    date_raw = os.getenv("VALIDATION_DATE_COLUMN")
    load_raw = os.getenv("VALIDATION_LOAD_TIMESTAMP_COLUMN")
    return TableValidationConfig(
        key_columns=(key_raw.strip() if key_raw and key_raw.strip() else None),
        date_column=(
            date_raw.strip()
            if date_raw and date_raw.strip()
            else DEFAULT_VALIDATION_DATE_COLUMN
        ),
        load_timestamp_column=(
            load_raw.strip() if load_raw and load_raw.strip() else None
        ),
        enable_checksum=_get_bool("VALIDATION_ENABLE_CHECKSUM", False),
        checksum_max_rows=_get_int("VALIDATION_CHECKSUM_MAX_ROWS", 500_000),
    )


@dataclass(frozen=True)
class AppConfig:
    """Aggregate configuration for the whole application."""

    hana: HanaConfig
    source: TableRef
    target: TableRef
    openai: OpenAIConfig
    table_validation: TableValidationConfig
    # Optional explicit path for the Markdown report document. When None, a
    # timestamped filename is generated at runtime.
    report_output_path: Optional[str] = None


def load_hana_config() -> HanaConfig:
    """Build a :class:`HanaConfig` from environment variables."""
    return HanaConfig(
        host=_get_required("HANA_HOST"),
        port=_get_int("HANA_PORT", 30_015),
        user=_get_required("HANA_USER"),
        password=_get_required("HANA_PASSWORD"),
        encrypt=_get_bool("HANA_ENCRYPT", True),
        ssl_validate_cert=_get_bool("HANA_SSL_VALIDATE_CERT", True),
        ssl_trust_store=_resolve_trust_store(os.getenv("HANA_SSL_TRUST_STORE", "certifi")),
        ssl_crypto_provider=(os.getenv("HANA_SSL_CRYPTO_PROVIDER") or None),
        connect_timeout_ms=_get_int("HANA_CONNECT_TIMEOUT_MS", 30_000),
    )


def load_openai_config() -> OpenAIConfig:
    """Build an :class:`OpenAIConfig` from environment variables."""
    return OpenAIConfig(
        api_key=_get_required("OPENAI_API_KEY"),
        model=(os.getenv("OPENAI_MODEL") or "gpt-5").strip() or "gpt-5",
    )


def load_app_config() -> AppConfig:
    """Load the full application configuration.

    Returns:
        A populated :class:`AppConfig`.

    Raises:
        ConfigError: If any required environment variable is missing.
    """
    return AppConfig(
        hana=load_hana_config(),
        source=TableRef(
            schema=_get_required("SOURCE_SCHEMA"),
            table=_get_required("SOURCE_TABLE"),
        ),
        target=TableRef(
            schema=_get_required("TARGET_SCHEMA"),
            table=_get_required("TARGET_TABLE"),
        ),
        openai=load_openai_config(),
        table_validation=load_table_validation_config(),
        report_output_path=(os.getenv("REPORT_OUTPUT_PATH") or None),
    )
