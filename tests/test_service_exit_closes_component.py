"""Service.__exit__ must close the library component, which triggers its final
save."""
from unittest.mock import MagicMock, patch

import pytest

from service.core import Service
from service.features.engine import EngineState
from service.settings import ServiceSettings


@pytest.fixture
def make_service(tmp_path):
    def _make(component_type="core", component_config=None):
        return Service(
            settings=ServiceSettings(
                component_type=component_type,
                engine_addr=f"ipc://{tmp_path}/exit.ipc",
                log_dir=tmp_path / "logs",
            ),
            component_config=component_config,
        )
    return _make


@pytest.mark.parametrize("already_shut_down", [True, False])
def test_exit_closes_component_after_engine_stopped(make_service, already_shut_down):
    service = make_service()
    states = []
    service.library_component = MagicMock()
    service.library_component.__exit__.side_effect = lambda *_: states.append(service._state)

    with service:
        service.start()
        if already_shut_down:
            service.shutdown()

    assert states == [EngineState.STOPPED]


def test_failed_final_save_is_logged_by_service(make_service, tmp_path):
    """Real detector: the save error lands in the Service log, not in atexit."""
    service = make_service(
        "detectors.new_value_detector.NewValueDetector",
        {"detectors": {"NewValueDetector": {
            "method_type": "new_value_detector",
            "persist": {"path": str(tmp_path / "state")},
        }}},
    )
    saver = service.library_component.saver
    assert saver is not None

    with patch.object(service.log, "exception") as log_exception, \
            patch("detectmatelibrary.utils.persistency.persistency_saver._write",
                  side_effect=OSError("disk full")):
        with service:
            pass

    log_exception.assert_called_once()
    assert saver._timer is None  # stopped, so its atexit hook is unregistered


def test_component_failure_does_not_mask_original_exception(make_service):
    service = make_service()
    service.library_component = MagicMock()
    service.library_component.__exit__.side_effect = RuntimeError("save failed")

    with pytest.raises(ValueError, match="original"):
        with service:
            raise ValueError("original")
