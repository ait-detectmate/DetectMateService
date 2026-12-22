import logging
import sys

import pytest

from detectmatelibrary.tools.logging import logger as library_logger
from service.core import Service
from service.settings import ServiceSettings


@pytest.fixture(autouse=True)
def restore_library_logger():
    parent = logging.getLogger("detectmatelibrary")
    saved = parent.handlers, parent.level, parent.propagate
    yield
    parent.handlers, parent.propagate = saved[0], saved[2]
    parent.setLevel(saved[1])


@pytest.mark.parametrize("level", ["DEBUG", "INFO"])
@pytest.mark.parametrize("to_console", [True, False])
@pytest.mark.parametrize("to_file", [True, False])
def test_library_logs_follow_service_settings(tmp_path, capsys, monkeypatch, level, to_console, to_file):
    monkeypatch.setattr(sys, "__stdout__", sys.stdout)  # the service logs to the uncaptured stream
    settings = ServiceSettings(
        component_type="core",
        component_name=f"liblog-{level}-{to_console}-{to_file}",
        log_dir=tmp_path,
        log_level=level,
        log_to_console=to_console,
        log_to_file=to_file,
    )
    service = Service(settings=settings)
    try:
        # A second build (as done after resolving component_type) must not duplicate lines
        service._build_logger()
        library_logger.debug("lib-debug")
        library_logger.warning("lib-warning")
    finally:
        service.stop()

    captured = capsys.readouterr()
    console = captured.out + captured.err
    file_output = "".join(f.read_text() for f in tmp_path.glob("*.log"))
    for output, enabled in ((console, to_console), (file_output, to_file)):
        assert output.count("lib-warning") == int(enabled)
        assert output.count("lib-debug") == int(enabled and level == "DEBUG")


def test_library_log_level_overrides_log_level(tmp_path):
    settings = ServiceSettings(
        component_type="core",
        component_name="liblog-override",
        log_dir=tmp_path,
        log_level="DEBUG",
        library_log_level="INFO",
        log_to_console=False,
    )
    service = Service(settings=settings)
    try:
        service.log.debug("service-debug")
        library_logger.debug("lib-debug")
        library_logger.info("lib-info")
    finally:
        service.stop()

    output = "".join(f.read_text() for f in tmp_path.glob("*.log"))
    assert "service-debug" in output
    assert "lib-info" in output
    assert "lib-debug" not in output


def test_console_errors_go_to_stderr(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sys, "__stdout__", sys.stdout)
    monkeypatch.setattr(sys, "__stderr__", sys.stderr)
    settings = ServiceSettings(
        component_type="core", component_name="liblog-stderr", log_dir=tmp_path, log_to_file=False,
    )
    service = Service(settings=settings)
    try:
        for log, name in ((service.log, "service"), (library_logger, "lib")):
            log.warning(f"{name}-warning")
            log.error(f"{name}-error")
    finally:
        service.stop()

    out, err = capsys.readouterr()
    for name in ("service", "lib"):
        assert out.count(f"{name}-warning") == 1 and f"{name}-warning" not in err
        assert err.count(f"{name}-error") == 1 and f"{name}-error" not in out
