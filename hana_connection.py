"""
hana_connection.py
===================

Thin, reusable wrapper around the official SAP HANA Python driver
(``hdbcli``) responsible for establishing database connections.

The module exposes:
    * ``connect_hana`` - open a connection given raw parameters.
    * ``connect_from_config`` - convenience wrapper using :class:`HanaConfig`.
    * ``HanaConnectionError`` - a single, well-typed exception surface.

Connection objects are ordinary ``hdbcli.dbapi.Connection`` instances and
should be closed by the caller (see ``main.py`` for a context-managed
example).
"""

from __future__ import annotations

import logging
from typing import Optional

from hdbcli import dbapi

from config import HanaConfig

logger = logging.getLogger(__name__)


class HanaConnectionError(Exception):
    """Raised when a connection to SAP HANA cannot be established."""


def connect_hana(
    host: str,
    port: int,
    username: str,
    password: str,
    *,
    encrypt: bool = True,
    ssl_validate_cert: bool = True,
    ssl_trust_store: Optional[str] = None,
    ssl_crypto_provider: Optional[str] = None,
    connect_timeout_ms: int = 30_000,
) -> dbapi.Connection:
    """Open and return a connection to an SAP HANA database.

    Args:
        host: Hostname or IP address of the SAP HANA server.
        port: SQL port (e.g. ``30015`` on-premise, ``443`` for HANA Cloud).
        username: Database user name.
        password: Database user password.
        encrypt: Whether to use TLS encryption. Required for HANA Cloud.
        ssl_validate_cert: Whether to validate the server certificate.
        ssl_trust_store: Optional path to a PEM CA trust store (e.g. the
            certifi bundle). ``None`` uses the system default.
        ssl_crypto_provider: Optional TLS crypto provider (e.g. ``"openssl"``).
            Required as ``"openssl"`` on Windows when using a PEM trust store.
        connect_timeout_ms: Connection timeout, in milliseconds.

    Returns:
        A live ``hdbcli.dbapi.Connection`` object.

    Raises:
        HanaConnectionError: For authentication failures, network/timeout
            errors, invalid credentials, or any other unexpected error.
    """
    logger.info("Connecting to SAP HANA at %s:%s as user '%s'.", host, port, username)

    # Only pass sslTrustStore when a path is provided so we don't override the
    # driver's default behaviour with a None value.
    connect_kwargs: dict = {
        "address": host,
        "port": port,
        "user": username,
        "password": password,
        "encrypt": encrypt,
        "sslValidateCertificate": ssl_validate_cert,
        "connectTimeout": connect_timeout_ms,
    }
    if ssl_trust_store:
        connect_kwargs["sslTrustStore"] = ssl_trust_store
    if ssl_crypto_provider:
        connect_kwargs["sslCryptoProvider"] = ssl_crypto_provider

    try:
        connection = dbapi.connect(**connect_kwargs)
        logger.info("Successfully connected to SAP HANA.")
        return connection

    except dbapi.Error as exc:
        # hdbcli surfaces most server/driver problems as dbapi.Error with a
        # numeric error code. We map the common ones to friendly messages.
        message = _describe_dbapi_error(exc)
        logger.error("SAP HANA connection failed: %s", message)
        raise HanaConnectionError(message) from exc

    except OSError as exc:
        # Network-level failures (host unreachable, DNS, refused connection)
        # can bubble up as OSError depending on platform.
        message = f"Network error while connecting to {host}:{port}: {exc}"
        logger.error(message)
        raise HanaConnectionError(message) from exc

    except Exception as exc:  # noqa: BLE001 - deliberate catch-all safety net.
        message = f"Unexpected error while connecting to SAP HANA: {exc}"
        logger.exception(message)
        raise HanaConnectionError(message) from exc


def connect_from_config(config: HanaConfig) -> dbapi.Connection:
    """Open a connection using a :class:`HanaConfig` instance.

    Args:
        config: Populated SAP HANA configuration.

    Returns:
        A live ``hdbcli.dbapi.Connection`` object.
    """
    return connect_hana(
        host=config.host,
        port=config.port,
        username=config.user,
        password=config.password,
        encrypt=config.encrypt,
        ssl_validate_cert=config.ssl_validate_cert,
        ssl_trust_store=config.ssl_trust_store,
        ssl_crypto_provider=config.ssl_crypto_provider,
        connect_timeout_ms=config.connect_timeout_ms,
    )


def close_connection(connection: Optional[dbapi.Connection]) -> None:
    """Safely close a connection, swallowing any secondary errors.

    Args:
        connection: The connection to close. ``None`` is tolerated.
    """
    if connection is None:
        return
    try:
        connection.close()
        logger.info("SAP HANA connection closed.")
    except Exception:  # noqa: BLE001 - closing must never raise.
        logger.warning("Error while closing SAP HANA connection.", exc_info=True)


def _describe_dbapi_error(exc: dbapi.Error) -> str:
    """Translate an ``hdbcli`` error into a human-friendly message.

    SAP HANA error codes of interest:
        * 10   - authentication failed / invalid username or password.
        * 414  - user is deactivated.
        * -10709 - connection failed (network/timeout/host unreachable).

    Args:
        exc: The raised ``dbapi.Error``.

    Returns:
        A descriptive error string.
    """
    code: Optional[int] = getattr(exc, "errorcode", None)
    text: str = getattr(exc, "errortext", str(exc))

    if code in (10, 414):
        return f"Authentication failed - invalid credentials (code {code}): {text}"
    if code == -10709:
        return f"Network/timeout error connecting to SAP HANA (code {code}): {text}"

    return f"SAP HANA driver error (code {code}): {text}"
