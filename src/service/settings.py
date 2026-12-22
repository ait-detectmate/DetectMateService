import logging
import os
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL
from typing import Any, Dict, Optional, List, Annotated, Union
import yaml
from pydantic import (
    BaseModel, ValidationError, model_validator, UrlConstraints, field_serializer, Field, SecretStr,
    field_validator, ValidationInfo,
)
from pydantic_core import Url
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError


class TlsInputConfig(BaseModel):
    """TLS configuration for the input/listener socket.

    Required when engine_addr uses the tls+tcp:// scheme. Supports plain
    TLS only
    """
    cert_key_file: Path


class TlsOutputConfig(BaseModel):
    """TLS configuration for output/dialer sockets.

    Required when any address in out_addr uses the tls+tcp scheme.
    Supports plain TLS only
    """
    ca_file: Path               # CA cert used to verify the server certificate
    server_name: Optional[str] = None  # SNI override when hostname differs from cert CN


# Output address URL types
TcpUrl = Annotated[Url, UrlConstraints(allowed_schemes=["tcp"], host_required=True)]
TlsTcpUrl = Annotated[Url, UrlConstraints(allowed_schemes=["tls+tcp"], host_required=True)]
WsUrl = Annotated[Url, UrlConstraints(allowed_schemes=["ws"], host_required=True),]
IpcUrl = Annotated[Url, UrlConstraints(allowed_schemes=["ipc"], host_required=False)]
InprocUrl = Annotated[Url, UrlConstraints(allowed_schemes=["inproc"], host_required=False)]

NngAddr = Union[TcpUrl, IpcUrl, InprocUrl, WsUrl, TlsTcpUrl]


class ServiceSettings(BaseSettings):
    """Settings common to all services.

    Child services inherit & extend this via Pydantic.
    """

    # Give each instance either a stable name or explicit id via config/env.
    # DETECTMATE_COMPONENT_NAME=detector-1 (preferred)
    # or DETECTMATE_COMPONENT_ID=... (explicit)
    component_name: Optional[str] = None
    component_id: Optional[str] = None  # computed if not provided
    component_type: str = "core"  # e.g. detector, parser, etc
    component_config_class: Optional[str] = None

    # logger
    log_dir: Path = Path("./logs")
    log_to_console: bool = True
    log_to_file: bool = True
    log_level: str = "INFO"
    library_log_level: str | None = None  # None: same as log_level

    # Engine channel (PAIR0)
    engine_addr: str | None = "ipc:///tmp/detectmate.engine.ipc"
    engine_autostart: bool = True
    engine_recv_timeout: int = 100  # milliseconds
    engine_retry_count: int = Field(default=10, ge=1)
    engine_buffer_size: int = Field(default=100, ge=0, le=8192)

    # Output addresses (strongly typed URLs)
    out_addr: List[NngAddr] = Field(default_factory=list)
    # timeout for output dials. Used with blocking dial in Engine
    out_dial_timeout: int = 1000  # milliseconds

    # TLS configuration — required when the corresponding address uses tls+tcp://
    tls_input: Optional[TlsInputConfig] = None
    tls_output: Optional[TlsOutputConfig] = None

    # HTTP server (FastAPI) settings
    http_host: str = "127.0.0.1"
    http_port: int = 8000
    # Key required in the X-Auth-Token header for API routes.
    # None disables authentication. Set it via DETECTMATE_HTTP_API_KEY.
    http_api_key: Optional[SecretStr] = None

    model_config = SettingsConfigDict(
        env_prefix="DETECTMATE_",  # DETECTMATE_LOG_LEVEL etc.
        env_nested_delimiter="__",  # DETECTMATE_DETECTOR__THRESHOLD
        extra="forbid",
    )

    config_file: Optional[Path] = None

    @field_validator("http_api_key", mode="before")
    @classmethod
    def _empty_api_key_is_none(cls, v: Any) -> Any:
        """Treat an empty key (unset compose variable) as 'no auth'."""
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @field_validator("log_level", "library_log_level")
    @classmethod
    def _check_log_level(cls, v: str | None, info: ValidationInfo) -> str | None:
        """Reject unknown level names instead of silently logging at INFO."""
        if not v and info.field_name == "library_log_level":
            return None  # unset or empty: same as log_level
        level = (v or "").upper()
        if level not in logging.getLevelNamesMapping():
            raise ValueError(f"unknown log level '{v}', use DEBUG, INFO, WARNING, ERROR or CRITICAL")
        return level

    # serializer so dumps/json/status become strings again
    @field_serializer("out_addr")
    def _ser_out_addr(self, v: List[NngAddr]) -> List[str]:
        return [str(x) for x in v]

    @staticmethod
    def _generate_uuid_from_string(input_string: str) -> str:
        """Generate a stable UUID v5 hex string from the given input string."""
        return uuid5(NAMESPACE_URL, input_string).hex

    @model_validator(mode="after")
    def _ensure_component_id(self) -> "ServiceSettings":
        # If user provided explicitly, keep it.
        if self.component_id:
            return self

        # 1) Prefer a stable name -> stable UUIDv5
        if self.component_name:
            name = f"detectmate/{self.component_type}/{self.component_name}"
            self.component_id = self._generate_uuid_from_string(name)
            return self

        # 2) No name: derive deterministically from addresses (also stable)
        #    This stays the same as long as the addresses don't change.
        base = f"{self.component_type}|{self.engine_addr or ''}"
        self.component_id = self._generate_uuid_from_string(f"detectmate/{base}")
        return self

    @model_validator(mode="after")
    def _validate_tls_config_present(self) -> "ServiceSettings":
        """Fail at startup if a tls+tcp address is used without the matching
        TLS config."""
        if self.engine_addr and self.engine_addr.startswith("tls+tcp://"):
            if self.tls_input is None:
                raise ValueError(
                    "engine_addr uses tls+tcp:// but tls_input is not configured. "
                    "Add a tls_input block with cert_key_file."
                )
        if any(str(addr).startswith("tls+tcp://") for addr in self.out_addr):
            if self.tls_output is None:
                raise ValueError(
                    "out_addr contains a tls+tcp:// address but tls_output is not configured. "
                    "Add a tls_output block with ca_file."
                )
        return self

    @classmethod
    def from_yaml(cls, path: str | Path | None) -> "ServiceSettings":
        """Utility for one-liner loading w/ override by env vars."""
        data: Dict[str, Any] = {}
        if path:
            path = Path(path)
            if path.exists():
                try:
                    with open(path, "r") as fh:
                        data = yaml.safe_load(fh) or {}
                except (IOError, yaml.YAMLError) as e:
                    raise SystemExit(f"[config] Error reading YAML file {path}: {e}") from e

        # reject unknown keys (e.g. removed settings like manager_addr) instead of silently dropping them
        unknown_keys = sorted(set(data) - set(cls.model_fields))
        if unknown_keys:
            raise SystemExit(f"[config] Unknown setting(s) in {path}: {', '.join(unknown_keys)}")

        # convert string paths to Path objects
        if "log_dir" in data and isinstance(data["log_dir"], str):
            data["log_dir"] = Path(data["log_dir"])

        # check which fields have environment variable values
        env_fields = set()
        for field in cls.model_fields:
            env_name = f"{cls.model_config['env_prefix']}{field.upper()}"
            if env_name in os.environ:
                env_fields.add(field)

        # Pass only YAML values without an env var as init kwargs. BaseSettings reads
        # the env vars itself (decoding JSON for lists/models, e.g. out_addr), and init
        # kwargs would take priority over its env parsing, so env vars override yaml.
        yaml_data = {field: value for field, value in data.items() if field not in env_fields}

        try:
            return cls(**yaml_data)
        except (ValidationError, SettingsError) as e:
            raise SystemExit(f"[config] x {e}") from e
