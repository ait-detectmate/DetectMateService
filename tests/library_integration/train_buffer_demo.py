"""Integration tests for the complete pipeline: Reader -> Parser -> Detector.

Tests verify the full data flow where:
1. Reader outputs LogSchema
2. Parser consumes LogSchema and outputs ParserSchema
3. Detector consumes ParserSchema and outputs DetectorSchema (or None)

The DummyDetector alternates: False, True, False
"""
import math

from detectmatelibrary.common._core_op._train_buffer import TrainBuffer
from detectmatelibrary.helper.from_to import From
from detectmatelibrary.schemas import LogSchema, ParserSchema
import pynng
from pathlib import Path
import time
import uuid
from library_integration_base import start_service, cleanup_service, free_port, AUDIT_TEMPLATES, AUDIT_LOG
from detectmatelibrary.parsers.template_matcher._parser import MatcherParser
from datetime import datetime
import os

pytest_plugins = ["library_integration_base_fixtures"]
_PARSER_CONFIG = {
    "parsers": {
        "MatcherParser": {
            "method_type": "matcher_parser",
            "auto_config": False,
            "log_format": "type=<Type> msg=audit(<Time>): <Content>",
            "time_format": None,
            "params": {
                "remove_spaces": True,
                "remove_punctuation": True,
                "lowercase": True,
                "path_templates": AUDIT_TEMPLATES,
            },
        }
    }
}
TRAIN_UNTIL = 1800


def send_request(detector_engine, parsed_log, response=False):
    with pynng.Pair0(dial=detector_engine, recv_timeout=2000) as socket:
        while True:
            try:
                socket.send(parsed_log, block=False)
                break
            except pynng.exceptions.TryAgain:
                pass
        if response:
            try:
                res = socket.recv()
                return True
            except pynng.Timeout:
                return False
    return None



def run_original(logs: list[bytes], train_until: int) -> str:
    """Start all three services (Reader, Parser, Detector) with test
    configs."""
    unique_id = uuid.uuid4().hex
    module_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tmp_path = Path("/tmp")

    # Parser settings
    parser_settings = {
        "component_type": "detectmatelibrary.parsers.template_matcher._parser.MatcherParser",
        "component_config_class": "detectmatelibrary.parsers.template_matcher._parser.MatcherParserConfig",
        "component_name": "test-parser",
        "http_host": "127.0.0.1",
        "http_port": free_port(),
        "engine_addr": f"ipc:///tmp/test_pipeline_parser_engine_{unique_id}.ipc",
        "log_level": "DEBUG",
        "log_dir": "./logs",
        "log_to_console": False,
        "log_to_file": False,
        "engine_autostart": True,
    }
    parser_config = {
        "parsers": {
            "MatcherParser": {
                "method_type": "matcher_parser",
                "auto_config": False,
                "log_format": "type=<Type> msg=audit(<Time>): <Content>",
                "time_format": None,
                "params": {
                    "remove_spaces": True,
                    "remove_punctuation": True,
                    "lowercase": True,
                    "path_templates": AUDIT_TEMPLATES,
                },
            }
        }
    }

    # Detector settings
    nvd_settings = {
        "component_type": "detectmatelibrary.detectors.new_value_detector.NewValueDetector",
        "component_config_class": "detectmatelibrary.detectors.new_value_detector.NewValueDetectorConfig",
        "component_name": "NewValueDetector",
        "http_host": "127.0.0.1",
        "http_port": free_port(),
        "engine_addr": f"ipc:///tmp/test_pipeline_detector_engine_{unique_id}.ipc",
        "log_level": "DEBUG",
        "log_dir": "./logs",
        "log_to_console": False,
        "log_to_file": False,
        "engine_autostart": True,
    }
    nvd_config = {"detectors": {
        "NewValueDetector": {
            "method_type": "new_value_detector",
            "auto_config": True,
            "data_use_configure": train_until,
            "data_use_training": train_until,
            "use_config_data_as_training": True,
            "params": {}
        }}}
    ned_settings = {
        "component_type": "detectmatelibrary.detectors.new_event_detector.NewEventDetector",
        "component_config_class": "detectmatelibrary.detectors.new_event_detector.NewEventDetectorConfig",
        "component_name": "NewEventDetector",
        "http_host": "127.0.0.1",
        "http_port": free_port(),
        "engine_addr": f"ipc:///tmp/test_pipeline_detector_engine_{unique_id}.ipc",
        "log_level": "DEBUG",
        "log_dir": "./logs",
        "log_to_console": False,
        "log_to_file": False,
        "engine_autostart": True,
    }
    ned_config = {"detectors": {
        "NewEventDetector": {
            "method_type": "new_event_detector",
            "auto_config": True,
            "data_use_configure": train_until,
            "data_use_training": train_until,
            "use_config_data_as_training": True,
            "params": {}
        }}}
    bfd_settings = {
        "component_type": "detectmatelibrary.detectors.bigram_frequency_detector.BigramFrequencyDetector",
        "component_config_class": "detectmatelibrary.detectors.bigram_frequency_detector.BigramFrequencyDetectorConfig",
        "component_name": "BigramFrequencyDetector",
        "http_host": "127.0.0.1",
        "http_port": free_port(),
        "engine_addr": f"ipc:///tmp/test_pipeline_detector_engine_{unique_id}.ipc",
        "log_level": "DEBUG",
        "log_dir": "./logs",
        "log_to_console": False,
        "log_to_file": False,
        "engine_autostart": True,
    }
    bfd_config = {"detectors": {
        "BigramFrequencyDetector": {
            "method_type": "bigram_frequency_detector",
            "auto_config": True,
            "data_use_configure": train_until,
            "data_use_training": train_until,
            "use_config_data_as_training": True,
            "params": {"skip_repetitions": True},
        }}}
    esd_settings = {
        "component_type": "detectmatelibrary.detectors.event_sequence_detector.EventSequenceDetector",
        "component_config_class": "detectmatelibrary.detectors.event_sequence_detector.EventSequenceDetectorConfig",
        "component_name": "EventSequenceDetector",
        "http_host": "127.0.0.1",
        "http_port": free_port(),
        "engine_addr": f"ipc:///tmp/test_pipeline_detector_engine_{unique_id}.ipc",
        "log_level": "DEBUG",
        "log_dir": "./logs",
        "log_to_console": False,
        "log_to_file": False,
        "engine_autostart": True,
    }
    esd_config = {"detectors": {
        "EventSequenceDetector": {
            "method_type": "event_sequence_detector",
            "auto_config": True,
            "data_use_configure": train_until,
            "data_use_training": train_until,
            "use_config_data_as_training": True,
            "fixed_window_size": 10,
            "params": {}
        }}}

    parser_proc, parser_url = start_service(
        module_path, parser_settings, parser_config, tmp_path / "parser_settings.yaml",
        tmp_path / "parser_config.yaml")
    nvd_proc, nvd_url = start_service(
        module_path, nvd_settings, nvd_config, tmp_path / "nvd_settings.yaml",
        tmp_path / "nvd_config.yaml")
    ned_proc, ned_url = start_service(
        module_path, ned_settings, ned_config, tmp_path / "ned_settings.yaml",
        tmp_path / "ned_config.yaml")
    bfd_proc, bfd_url = start_service(
        module_path, bfd_settings, bfd_config, tmp_path / "bfd_settings.yaml",
        tmp_path / "bfd_config.yaml")
    esd_proc, esd_url = start_service(
        module_path, esd_settings, esd_config, tmp_path / "esd_settings.yaml",
        tmp_path / "esd_config.yaml")

    time.sleep(1.0)
    service_info = {
        "parser_process": parser_proc,
        "nvd_process": nvd_proc,
        "ned_process": ned_proc,
        "bfd_process": bfd_proc,
        "esd_process": esd_proc,
        "http_host": parser_settings["http_host"],
        "parser_http_port": parser_settings["http_port"],
        "parser_engine_addr": parser_settings["engine_addr"],
        "parser_config": parser_config,
        "nvd_http_port": nvd_settings["http_port"],
        "nvd_engine_addr": nvd_settings["engine_addr"],
        "ned_http_port": ned_settings["http_port"],
        "ned_engine_addr": ned_settings["engine_addr"],
        "bfd_http_port": bfd_settings["http_port"],
        "bfd_engine_addr": bfd_settings["engine_addr"],
        "esd_http_port": esd_settings["http_port"],
        "esd_engine_addr": esd_settings["engine_addr"]
    }

    detectors = [service_info["nvd_engine_addr"], service_info["ned_engine_addr"], service_info["bfd_engine_addr"], service_info["esd_engine_addr"]]
    total = 0
    start = datetime.now()
    for i in range(math.ceil(train_until / TRAIN_UNTIL)):
        for log in logs[:TRAIN_UNTIL]:
            print(total)
            if total == train_until:
                break
            for proc in detectors:
                send_request(proc, log)
            total += 1
    end = datetime.now()

    detector_ids = [set() for _ in detectors]  # type: ignore
    for log in logs[TRAIN_UNTIL:]:
        results = []
        for proc in detectors:
            results.append(send_request(proc, log, True))
        for i, detector in enumerate(detectors):
            if results[i]:
                schema = LogSchema()
                schema.deserialize(log)
                detector_ids[i].add(schema["logID"])
    detector_ids = [sorted(list(x)) for x in detector_ids]  # type: ignore[misc]
    results = [[str(x) for x in range(1800, 2316) if x != 1863], ['1863'],
               ['1859', '1860', '1861', '1862', '1864', '1865', '1866', '1867'],
               ['1861', '1862', '1863', '1864', '1865', '1866', '1867', '1868', '1869', '1870', '1871',
                '1872', '1873']]
    assert all([detector_ids[x] == results[x] for x in range(len(detector_ids))])  # type: ignore #nosec B101
    output = f"Time needed for configuration and training with original setup {end - start} and train_until" \
             f" {train_until}."
    print(output)

    cleanup_service(module_path, parser_proc, parser_url)
    cleanup_service(module_path, nvd_proc, nvd_url)
    cleanup_service(module_path, ned_proc, ned_url)
    cleanup_service(module_path, bfd_proc, bfd_url)
    cleanup_service(module_path, esd_proc, esd_url)
    return output


def run_new(logs: list[bytes], train_until: int) -> str:
    """Start all three services (Reader, Parser, Detector) with test
    configs."""
    unique_id = uuid.uuid4().hex
    module_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tmp_path = Path("/tmp")

    # Parser settings
    parser_settings = {
        "component_type": "detectmatelibrary.parsers.template_matcher._parser.MatcherParser",
        "component_config_class": "detectmatelibrary.parsers.template_matcher._parser.MatcherParserConfig",
        "component_name": "test-parser",
        "http_host": "127.0.0.1",
        "http_port": free_port(),
        "engine_addr": f"ipc:///tmp/test_pipeline_parser_engine_{unique_id}.ipc",
        "log_level": "DEBUG",
        "log_dir": "./logs",
        "log_to_console": False,
        "log_to_file": False,
        "engine_autostart": True,
    }
    parser_config = {
        "parsers": {
            "MatcherParser": {
                "method_type": "matcher_parser",
                "auto_config": False,
                "log_format": "type=<Type> msg=audit(<Time>): <Content>",
                "time_format": None,
                "params": {
                    "remove_spaces": True,
                    "remove_punctuation": True,
                    "lowercase": True,
                    "path_templates": AUDIT_TEMPLATES,
                },
            }
        }
    }

    # Detector settings
    nvd_settings = {
        "component_type": "detectmatelibrary.detectors.new_value_detector.NewValueDetector",
        "component_config_class": "detectmatelibrary.detectors.new_value_detector.NewValueDetectorConfig",
        "component_name": "NewValueDetector",
        "http_host": "127.0.0.1",
        "http_port": free_port(),
        "engine_addr": f"ipc:///tmp/test_pipeline_detector_engine_{unique_id}.ipc",
        "log_level": "DEBUG",
        "log_dir": "./logs",
        "log_to_console": False,
        "log_to_file": False,
        "engine_autostart": True,
    }
    nvd_config = {"detectors": {
        "NewValueDetector": {
            "method_type": "new_value_detector",
            "auto_config": True,
            "data_use_configure": train_until,
            "data_use_training": train_until,
            "use_config_data_as_training": False,
            "params": {}
        }}}
    ned_settings = {
        "component_type": "detectmatelibrary.detectors.new_event_detector.NewEventDetector",
        "component_config_class": "detectmatelibrary.detectors.new_event_detector.NewEventDetectorConfig",
        "component_name": "NewEventDetector",
        "http_host": "127.0.0.1",
        "http_port": free_port(),
        "engine_addr": f"ipc:///tmp/test_pipeline_detector_engine_{unique_id}.ipc",
        "log_level": "DEBUG",
        "log_dir": "./logs",
        "log_to_console": False,
        "log_to_file": False,
        "engine_autostart": True,
    }
    ned_config = {"detectors": {
        "NewEventDetector": {
            "method_type": "new_event_detector",
            "auto_config": True,
            "data_use_configure": train_until,
            "data_use_training": train_until,
            "use_config_data_as_training": False,
            "params": {}
        }}}
    bfd_settings = {
        "component_type": "detectmatelibrary.detectors.bigram_frequency_detector.BigramFrequencyDetector",
        "component_config_class": "detectmatelibrary.detectors.bigram_frequency_detector.BigramFrequencyDetectorConfig",
        "component_name": "BigramFrequencyDetector",
        "http_host": "127.0.0.1",
        "http_port": free_port(),
        "engine_addr": f"ipc:///tmp/test_pipeline_detector_engine_{unique_id}.ipc",
        "log_level": "DEBUG",
        "log_dir": "./logs",
        "log_to_console": False,
        "log_to_file": False,
        "engine_autostart": True,
    }
    bfd_config = {"detectors": {
        "BigramFrequencyDetector": {
            "method_type": "bigram_frequency_detector",
            "auto_config": True,
            "data_use_configure": train_until,
            "data_use_training": train_until,
            "use_config_data_as_training": False,
            "params": {"skip_repetitions": True},
        }}}
    esd_settings = {
        "component_type": "detectmatelibrary.detectors.event_sequence_detector.EventSequenceDetector",
        "component_config_class": "detectmatelibrary.detectors.event_sequence_detector.EventSequenceDetectorConfig",
        "component_name": "EventSequenceDetector",
        "http_host": "127.0.0.1",
        "http_port": free_port(),
        "engine_addr": f"ipc:///tmp/test_pipeline_detector_engine_{unique_id}.ipc",
        "log_level": "DEBUG",
        "log_dir": "./logs",
        "log_to_console": False,
        "log_to_file": False,
        "engine_autostart": True,
    }
    esd_config = {"detectors": {
        "EventSequenceDetector": {
            "method_type": "event_sequence_detector",
            "auto_config": True,
            "data_use_configure": train_until,
            "data_use_training": train_until,
            "use_config_data_as_training": False,
            "fixed_window_size": 10,
            "params": {}
        }}}


    parser_proc, parser_url = start_service(
        module_path, parser_settings, parser_config, tmp_path / "parser_settings.yaml",
        tmp_path / "parser_config.yaml")
    nvd_proc, nvd_url = start_service(
        module_path, nvd_settings, nvd_config, tmp_path / "nvd_settings.yaml",
        tmp_path / "nvd_config.yaml")
    ned_proc, ned_url = start_service(
        module_path, ned_settings, ned_config, tmp_path / "ned_settings.yaml",
        tmp_path / "ned_config.yaml")
    bfd_proc, bfd_url = start_service(
        module_path, bfd_settings, bfd_config, tmp_path / "bfd_settings.yaml",
        tmp_path / "bfd_config.yaml")
    esd_proc, esd_url = start_service(
        module_path, esd_settings, esd_config, tmp_path / "esd_settings.yaml",
        tmp_path / "esd_config.yaml")

    time.sleep(1.0)
    service_info = {
        "parser_process": parser_proc,
        "nvd_process": nvd_proc,
        "ned_process": ned_proc,
        "bfd_process": bfd_proc,
        "esd_process": esd_proc,
        "http_host": parser_settings["http_host"],
        "parser_http_port": parser_settings["http_port"],
        "parser_engine_addr": parser_settings["engine_addr"],
        "parser_config": parser_config,
        "nvd_http_port": nvd_settings["http_port"],
        "nvd_engine_addr": nvd_settings["engine_addr"],
        "ned_http_port": ned_settings["http_port"],
        "ned_engine_addr": ned_settings["engine_addr"],
        "bfd_http_port": bfd_settings["http_port"],
        "bfd_engine_addr": bfd_settings["engine_addr"],
        "esd_http_port": esd_settings["http_port"],
        "esd_engine_addr": esd_settings["engine_addr"]
    }

    train_buffer = TrainBuffer(ParserSchema, name="TrainBuffer", serialized=False, windows={
        "NewValueDetector": None, "NewEventDetector": None, "BigramFrequencyDetector": None,
        "EventSequenceDetector": None
    })

    start = datetime.now()
    # configuration
    # detectors = [service_info["nvd_engine_addr"], service_info["ned_engine_addr"], service_info["bfd_engine_addr"], service_info["esd_engine_addr"]]
    # for i in range(math.ceil(train_until / TRAIN_UNTIL)):
    #     for log in logs[:TRAIN_UNTIL]:
    #         for detector in detectors.values():
    #             detector.process(log)
    #         train_buffer.add(log)
    #         if len(train_buffer) == train_until:
    #             for detector in detectors.values():
    #                 assert detector.fitlogic.run() == FitLogicState.DO_TRAIN  # nosec B101
    #                 assert detector.fitlogic.finish_config() is True  # nosec B101
    #                 detector.set_configuration()
    #             break
    # # training
    # do_check = True
    # if len(train_buffer.windows.keys()) == 1:
    #     for log in train_buffer:  # type: ignore
    #         # detector.process is much slower and for fair comparison you just use the logs in train_buffer to
    #         # train the detectors anyway.
    #         for detector in detectors.values():
    #             detector.train(cast(ParserSchema, log))
    #             detector.fitlogic.run()
    #         if do_check and len(train_buffer) == train_until - 1:  # one log was already consumed.
    #             assert nvd.fitlogic.config_state.finished  # nosec B101
    #             assert ned.fitlogic.config_state.finished  # nosec B101
    #             assert bfd.fitlogic.config_state.finished  # nosec B101
    #             do_check = False
    # else:
    #     for log in train_buffer:  # type: ignore
    #         # detector.process is much slower and for fair comparison you just use the logs in train_buffer to
    #         # train the detectors anyway.
    #         for detector_name, log_value in log.items():
    #             if train_buffer.windows[detector_name] is None:
    #                 detectors[detector_name].train(cast(ParserSchema, log_value))
    #             detectors[detector_name].fitlogic.run()
    #         if do_check and len(train_buffer) == train_until - 1:  # one log was already consumed.
    #             assert nvd.fitlogic.config_state.finished  # nosec B101
    #             assert ned.fitlogic.config_state.finished  # nosec B101
    #             assert bfd.fitlogic.config_state.finished  # nosec B101
    #             do_check = False
    end = datetime.now()
    #
    # do_check = True
    # detector_ids = [set() for _ in detectors]  # type: ignore
    # for log in logs[TRAIN_UNTIL:]:
    #     for i, detector in enumerate(detectors.values()):
    #         if detector.process(log):
    #             detector_ids[i].add(log["logID"])
    #     if do_check:
    #         assert nvd.fitlogic.train_state.finished  # nosec B101
    #         assert ned.fitlogic.train_state.finished  # nosec B101
    #         assert bfd.fitlogic.train_state.finished  # nosec B101
    #         do_check = False
    # detector_ids = [sorted(list(x)) for x in detector_ids]  # type: ignore
    # results = [[str(x) for x in range(1800, 2316) if x != 1863], ['1863'],
    #            ['1859', '1860', '1861', '1862', '1864', '1865', '1866', '1867'],
    #            ['1861', '1862', '1863', '1864', '1865', '1866', '1867', '1868', '1869', '1870', '1871',
    #             '1872', '1873']]
    # assert all([detector_ids[x] == results[x] for x in range(len(detector_ids))])  # type: ignore #nosec B101
    output = f"Time needed for configuration and training with new setup {end - start} and train_until" \
             f" {train_until}."
    print(output)

    cleanup_service(module_path, parser_proc, parser_url)
    cleanup_service(module_path, nvd_proc, nvd_url)
    cleanup_service(module_path, ned_proc, ned_url)
    cleanup_service(module_path, bfd_proc, bfd_url)
    cleanup_service(module_path, esd_proc, esd_url)

    return output


def main() -> None:
    # current setup uses internal TrainBuffer with default max_records=100_000.
    # parser = MatcherParser(config=running_pipeline_services["parser_config"])
    # this is normally done within the service, but does not matter for time measurements.
    parser = MatcherParser(config=_PARSER_CONFIG)
    # logs are read from file and parsed at the same time. Do not want to rerun parsing.
    # logs are already deserialized Python objects. The training buffer must serialize the logs before
    # storage, independently of the setup.
    logs = [x.serialize() for x in From.log(parser, in_path=AUDIT_LOG, do_process=True)]  # about 2300 lines

    outputs = []

    outputs.append(run_original(logs, 10_000))
    outputs.append(run_new(logs, 10_000))
    outputs.append(run_original(logs, 99_999))
    outputs.append(run_new(logs, 99_999))
    outputs.append(run_original(logs, 100_000))
    outputs.append(run_new(logs, 100_000))
    outputs.append(run_original(logs, 500_000))
    outputs.append(run_new(logs, 500_000))
    outputs.append(run_original(logs, 3_000_000))
    outputs.append(run_new(logs, 3_000_000))

    print()
    for output in outputs:
        print(output)


if __name__ == "__main__":
    main()
