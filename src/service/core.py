from __future__ import annotations
import logging
import sys
from abc import ABC
from pathlib import Path
import threading
import json
from typing import Optional, Type, Literal, Dict, Any, cast
from types import TracebackType
from pydantic import BaseModel
from service.features.web.server import WebServer
from service.features.config_manager import ConfigManager, ServiceConfig
from service.settings import ServiceSettings
from service.features.engine import Engine, EngineException, EngineState
from service.features.component_loader import ComponentLoader
from service.features.config_loader import ConfigClassLoader
from service.features.component_resolver import ComponentResolver
from detectmatelibrary.common.core import CoreComponent, CoreConfig
from prometheus_client import REGISTRY, Counter, Enum, Histogram


engine_running = Enum(
    "engine_running",
    "Whether the service engine is running (running or stopped)",
    ["component_type", "component_id"],
    states=['running', 'stopped'],
)

engine_starts_total = Counter(
    "engine_starts_total",
    "Number of times the engine was started",
    ["component_type", "component_id"]
)

processing_duration_seconds = Histogram(
    "processing_duration_seconds",
    "Time spent processing messages in seconds",
    ["component_type", "component_id"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
)


def get_counter(name: str, documentation: str, labelnames: list[str]) -> Counter:
    """Safely get or create a Prometheus counter."""
    # Search the registry for an existing collector with this name
    for collector in REGISTRY._collector_to_names:
        if name in REGISTRY._collector_to_names[collector]:
            return collector
    # If not found, create it
    return Counter(name, documentation, labelnames)


data_processed_bytes_total = get_counter("data_processed_bytes_total",
                                         "Total bytes processed by the engine", [
                                             "component_type", "component_id"])

data_processed_lines_total = get_counter("data_processed_lines_total",
                                         "Total lines processed by the engine", [
                                             "component_type", "component_id"])


class Service(Engine, ABC):
    """Abstract base for every DetectMate service/component.

    Service acts as the processor - it implements the process() method
    that Engine calls directly.
    """

    def __init__(
            self,
            settings: ServiceSettings = ServiceSettings(),
            component_config: Dict[str, Any] | None = None
    ):
        # Prepare attributes & logger first
        self.settings: ServiceSettings = settings
        self.component_id: str = settings.component_id  # type: ignore[assignment]
        self.service_exit_event: threading.Event = threading.Event()
        self.web_server = WebServer(self)

        self.log: logging.Logger = self._build_logger()
        # set component_type: class attribute (set by the child class) wins;
        # otherwise resolve it from settings
        if not hasattr(self, 'component_type'):
            if (hasattr(settings, "component_type")
                    and self._is_library_component_type(settings.component_type)):
                resolved_type, resolved_config = ComponentResolver.resolve(
                    settings.component_type
                )
                old_component_type = settings.component_type
                settings.component_type = resolved_type

                self.component_type = resolved_type

                # Now build the logger (which uses component_type)
                self.log = self._build_logger()

                # Log what resolver did
                if resolved_type != old_component_type:
                    self.log.info(
                        "Resolved '%s'  →  component: %s  |  config: %s",
                        old_component_type, resolved_type, resolved_config,
                    )

                if not settings.component_config_class:
                    settings.component_config_class = resolved_config
            else:
                self.component_type = settings.component_type

        # Initialize config manager before loading the library component
        # so we can pass the loaded configs to the component
        self.config_manager: Optional[ConfigManager] = None
        loaded_config_dict: Dict[str, Any] = {}

        if hasattr(settings, 'config_file') and settings.config_file:
            self.log.debug(f"Init ConfigManager with file: {settings.config_file}")
            self.config_manager = ConfigManager(
                str(settings.config_file),
                self.get_config_schema(),
                logger=self.log
            )
            # Get the loaded configs to pass to library component
            configs = self.config_manager.get()
            self.log.debug(f"Initial configs: {configs}")
            if configs is not None:
                if hasattr(configs, 'model_dump'):
                    loaded_config_dict = configs.model_dump()
                elif isinstance(configs, dict):
                    loaded_config_dict = configs

        # Load library component if component_type is specified and not core
        self.library_component: Optional[CoreComponent] = None
        if hasattr(settings, 'component_type') and self._is_library_component_type(settings.component_type):

            try:
                self.log.info(f"Loading library component: {settings.component_type}")
                # use loaded configs from config_manager, fall back to component_config
                config_to_use = loaded_config_dict or component_config or {}
                self.library_component = ComponentLoader.load_component(
                    settings.component_type,
                    config_to_use, logger=self.log
                )
                self.log.info(f"Successfully loaded component: {self.library_component}")
            except Exception as e:
                self.log.error(f"Failed to load component {settings.component_type}: {e}")
                raise

        # Service IS the processor - Engine will call self.process() directly
        Engine.__init__(self, settings=settings, processor=self, logger=self.log)
        self.log.debug("%s[%s] created and fully initialized", self.component_type, self.component_id)

    @staticmethod
    def _is_library_component_type(component_type: str) -> bool:
        """True if component_type names a loadable library component rather
        than plain 'core'."""
        return component_type != "core" and not component_type.startswith("core")

    def get_config_schema(self) -> Type[CoreConfig]:
        """Return the configuration schema for this service.

        If component_config_class is specified in settings, load and
        return it. Otherwise, return the default CoreConfig.
        """
        if hasattr(self.settings, 'component_config_class') and self.settings.component_config_class:
            try:
                self.log.debug(f"Loading config class: {self.settings.component_config_class}")
                config_class = ConfigClassLoader.load_config_class(
                    self.settings.component_config_class, logger=self.log)
                self.log.debug(f"Successfully loaded config class: {config_class}")
                return config_class
            except Exception as e:
                self.log.error(f"Failed to load config class {self.settings.component_config_class}: {e}")
                raise
        return cast(Type[CoreConfig], CoreConfig)  # help mypy

    def process(self, raw_message: bytes) -> bytes | None | Any:
        """Process the raw message.

        This is the main processing method that Engine calls directly.

        Tracks metrics and delegates to library component if available,
        otherwise returns raw message unchanged.
        """
        if raw_message:
            data_processed_bytes_total.labels(
                component_type=self.component_type,
                component_id=self.component_id
            ).inc(len(raw_message))

            lines = raw_message.count(b'\n') or 1  # at least 1 if message exists
            data_processed_lines_total.labels(
                component_type=self.component_type,
                component_id=self.component_id
            ).inc(lines)

        # Track processing time
        with processing_duration_seconds.labels(
            component_type=self.component_type,
            component_id=self.component_id
        ).time():
            if self.library_component:
                # Delegate to the library component's process method
                return self.library_component.process(raw_message)
            else:
                # Default passthrough behavior for core services without components
                return raw_message

    def _warn_if_api_unauthenticated(self) -> None:
        if self.settings.http_api_key is None:
            self.log.warning(
                "HTTP API is unauthenticated. Set DETECTMATE_HTTP_API_KEY to require a key."
            )

    # public API
    def setup_io(self) -> None:
        """Hook for loading models, etc."""
        self.log.info("setup_io: ready to process messages")

    def run(self) -> None:
        """Starts the WebServer and waits for the shutdown signal."""
        try:
            # 1. Start Web Server (Admin API)
            if self.web_server:
                self.log.info(f"HTTP API active at {self.settings.http_host}:{self.settings.http_port}")
                self._warn_if_api_unauthenticated()
                self.web_server.start()

            # 2. Engine Start logic
            # __init__ is 100% finished
            if self.settings.engine_autostart:
                self.log.info("Auto-starting engine...")
                self.start()
            else:
                self.log.info("Engine idle. Awaiting /api/v1/start")

            # 3. Wait for the global shutdown event
            self.service_exit_event.wait()
        finally:
            # 4. Final teardown
            if self.web_server:
                self.web_server.stop()
            # This calls the Service.stop which calls Engine.stop; stop() is
            # a safe no-op if the engine isn't running, so no need to
            # pre-check state here (that check belongs solely to Engine's
            # locked transition, not to callers racing against it).
            self.stop()

    def _on_state_change(self, new_state: EngineState) -> None:
        """Keep the prometheus engine_running metric in sync with every engine
        state transition, including an unexpected loop-thread exit."""
        if new_state == EngineState.STOPPING:
            return
        engine_running.labels(
            component_type=self.component_type,
            component_id=self.component_id
        ).state("running" if new_state == EngineState.RUNNING else "stopped")

    def start(self) -> str:
        """Expose engine start as a command."""
        try:
            msg = Engine.start(self)
        except EngineException as e:
            self.log.error("Failed to start engine: %s", e)
            return f"error: failed to start engine - {e}"

        if msg == "engine started":
            engine_starts_total.labels(
                component_type=self.component_type,
                component_id=self.component_id
            ).inc()

        self.log.info(msg)
        return msg

    def stop(self) -> str:
        """Stop both the engine loop and mark the component to exit."""
        self.log.info("Stop command received")
        try:
            msg = Engine.stop(self)
            if msg == "engine stopped":
                self.log.info("Engine stopped successfully")
            else:
                self.log.info(msg)
            return msg
        except EngineException as e:
            self.log.error("Failed to stop engine: %s", e)
            return f"error: failed to stop engine - {e}"

    def status(self, cmd: str | None = None) -> str:
        """Comprehensive status report including settings and configs."""
        if self.config_manager:
            configs = self.config_manager.get()

        running = self._state == EngineState.RUNNING

        # Debug logging
        self.log.debug(f"Config manager exists: {self.config_manager is not None}")
        if self.config_manager:
            configs = self.config_manager.get()
            self.log.debug(f"Configurations: {configs}")
            self.log.debug(f"Config file: {self.settings.config_file}")

        # Create status report
        status_info = self._create_status_report(running)
        return json.dumps(status_info, indent=2)

    def reconfigure(self, config_data: Dict[str, Any], persist: bool = False) -> str:
        """Reconfigure service configurations dynamically.

        Args:
            config_data: Configuration dictionary to apply
            persist: If True, save the configuration to disk using to_dict()
                    to preserve only user-specified values without defaults

        Returns:
            Status message indicating success or failure
        """
        if not self.config_manager:
            return "reconfigure: no config manager configured"

        if not config_data:
            return "reconfigure: no-op (empty config data)"

        unknown_keys = set(config_data) - set(ServiceConfig.model_fields)
        if unknown_keys:
            return f"reconfigure: error - unknown config key(s): {', '.join(sorted(unknown_keys))}"

        try:
            # update in memory
            self.config_manager.update(config_data)

            if persist:
                # Get the validated config
                validated_config = self.config_manager.get()
                if validated_config is None:
                    config_dict = {}
                # Convert to dict using to_dict() to strip defaults and maintain YAML structure
                elif validated_config and hasattr(validated_config, 'to_dict'):
                    config_dict = validated_config.to_dict()
                    self.log.debug(f"Converted config to dict for persistence: {config_dict}")
                elif isinstance(validated_config, dict):
                    config_dict = validated_config
                elif isinstance(validated_config, BaseModel):
                    config_dict = validated_config.model_dump()
                else:
                    config_dict = {}

                # Save to disk
                self.config_manager.save(config_dict)
                self.log.info("Persisted configuration to disk")

            self.log.info("Reconfigured with: %s", config_data)
            return "reconfigure: ok"

        except Exception as e:
            self.log.error("Reconfiguration error: %s", e)
            return f"reconfigure: error - {e}"

    def shutdown(self) -> str:
        """Stops everything and exits the process."""
        self.log.info("Process shutdown initiated.")
        self.service_exit_event.set()
        return "Service is shutting down..."

    # helpers

    def _build_logger(self) -> logging.Logger:
        # component_type is not set yet when __init__ builds the first logger
        component_type = getattr(self, 'component_type', 'service')
        logger = logging.getLogger(f"{component_type}.{self.component_id}")
        logger.setLevel(self.settings.log_level)
        logger.propagate = False  # don't bubble to root logger -> avoid duplicate lines

        self.settings.log_dir.mkdir(parents=True, exist_ok=True)
        # getLogger returns the same logger for the same name: only add handlers once
        if not logger.handlers:
            log_file = self.settings.log_dir / f"{component_type}_{self.component_id}.log"
            for handler in self._build_log_handlers(log_file):
                logger.addHandler(handler)

        self._route_library_logs(logger)
        return logger

    def _build_log_handlers(self, log_file: Path) -> list[logging.Handler]:
        """Create the console and file handlers enabled in the settings."""
        handlers: list[logging.Handler] = []

        if self.settings.log_to_console:
            # errors go to stderr, everything else to stdout (same as cli.setup_logging)
            # sys.__stdout__ / sys.__stderr__ are the real, uncaptured streams
            stdout_handler = logging.StreamHandler(sys.__stdout__)
            stdout_handler.addFilter(lambda record: record.levelno < logging.ERROR)
            stderr_handler = logging.StreamHandler(sys.__stderr__)
            stderr_handler.setLevel(logging.ERROR)
            handlers += [stdout_handler, stderr_handler]

        if self.settings.log_to_file:
            # delay: don't open the file until the first write
            handlers.append(logging.FileHandler(log_file, encoding="utf-8", delay=True))

        formatter = logging.Formatter("[%(asctime)s] %(levelname)s %(name)s: %(message)s")
        for handler in handlers:
            handler.setFormatter(formatter)
        return handlers

    def _route_library_logs(self, logger: logging.Logger) -> None:
        """Make detectmatelibrary.* logs use the service logger's handlers, and
        its level unless library_log_level is set."""
        # shortcut: one library logger per process, the last built Service wins;
        # revisit if several Services ever share a process
        library_logger = logging.getLogger("detectmatelibrary")
        library_logger.setLevel(self.settings.library_log_level or self.settings.log_level)
        library_logger.propagate = False
        # NullHandler: without any handler, logging prints warnings to stderr
        library_logger.handlers = logger.handlers[:] or [logging.NullHandler()]

    def _create_status_report(self, running: bool) -> Dict[str, Any]:
        """Create a status report dictionary with settings and configs."""
        # JSON mode turns Paths into strings and masks SecretStr values (http_api_key)
        settings_dict = self.settings.model_dump(mode="json")

        # Handle configs
        if self.config_manager:
            configs = self.config_manager.get()
            if configs is not None:
                if hasattr(configs, 'model_dump'):
                    config_dict = configs.model_dump()
                    # Convert any Path objects in configs to strings
                    for key, value in config_dict.items():
                        if isinstance(value, Path):
                            config_dict[key] = str(value)
                else:
                    config_dict = configs
            else:
                config_dict = {}
                self.log.warning("ConfigManager.get() returned None")
        else:
            config_dict = {}
            self.log.warning("No ConfigManager initialized")

        return {
            "status": {
                "component_type": self.component_type,
                "component_id": self.component_id,
                "running": running
            },
            "settings": settings_dict,
            "configs": config_dict
        }

    # context-manager sugar
    def __enter__(self) -> "Service":
        self.setup_io()
        return self

    def __exit__(
            self,
            _exc_type: type[BaseException] | None,
            _exc_val: BaseException | None,
            _exc_tb: TracebackType | None
    ) -> Literal[False]:
        if not self.service_exit_event.is_set():  # only stop if not already stopped
            self.shutdown()  # shut down gracefully  # close REP socket & thread
        self.stop()  # engine must be idle before the final save; no-op if run() already stopped it
        if self.library_component is not None:
            try:
                self.library_component.__exit__(_exc_type, _exc_val, _exc_tb)
            except Exception:
                self.log.exception("Failed to close library component; its final state may not be saved")
        return False  # propagate exceptions
