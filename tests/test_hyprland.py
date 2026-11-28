import json
import socket
import subprocess
import sys
from concurrent.futures import Future
from threading import Event
from types import SimpleNamespace

import pytest
from evdev import ecodes

from tabletkey import daemon, displays, hyprland, pen
from tabletkey.config import Settings
from tabletkey.device import Interface


def monitor(name, **overrides):
    return {
        "name": name,
        "x": 0,
        "y": 0,
        "width": 1920,
        "height": 1080,
        "scale": 1,
        "transform": 0,
        "focused": False,
        "disabled": False,
        "mirrorOf": "none",
    } | overrides


def test_hyprland_monitor_geometry_and_cosmic_session_precedence(monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "test-session")
    response = json.dumps([
        monitor("portrait", x=-540, height=1081, scale=2, transform=1, focused=True),
        monitor("origin"),
        monitor("mirror", mirrorOf="1"),
        monitor("disabled", disabled=True),
    ])
    monkeypatch.setattr(hyprland, "_query", lambda *args: response)
    assert displays.detect_displays() == [
        displays.Display("origin", 0, 0, 1920, 1080),
        displays.Display("portrait", -540, 0, 541, 960),
    ]
    with pytest.raises(ValueError, match="Invalid Hyprland geometry"):
        hyprland.parse_monitors(json.dumps([monitor("invalid", scale=True)]))

    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "COSMIC")
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(stdout="HDMI-A-1 (enabled)\n Position: 0,0\n Scale: 100%\n 1920x1080 (current)\n")

    monkeypatch.setattr(displays.subprocess, "run", run)
    assert displays.detect_displays()[0].name == "HDMI-A-1"
    assert commands == [["cosmic-randr", "list"]]


@pytest.mark.parametrize("behavior", ["route", "rejected", "collision", "reload_during_setup"])
def test_named_target_routing_prototype(behavior, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "test")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    endpoint = tmp_path / "hypr/test/.socket2.sock"
    endpoint.parent.mkdir(parents=True)
    settings = Settings()
    settings.pen.display = "DP-2"
    monkeypatch.setattr(daemon, "load_settings", lambda: settings)
    button_output = SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(daemon, "Output", lambda _: button_output)
    monkeypatch.setattr(pen, "apply_routes", lambda _: pytest.fail("Hyprland must not write COSMIC routes"))
    devices = []
    evaluations = []
    commands = []

    class VirtualPen:
        def __init__(self, capabilities, *, name, **kwargs):
            self.name = name
            self.events = []
            self.closed = False
            devices.append(self)

        def write(self, *event):
            self.events.append(event)

        def syn(self):
            pass

        def close(self):
            self.closed = True

    monkeypatch.setattr(pen, "UInput", VirtualPen)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(endpoint))
        server.listen()
        server.settimeout(2)

        def query(*args, **kwargs):
            commands.append(args)
            if args == ("-j", "monitors"):
                return json.dumps([monitor("HDMI-A-1"), monitor("DP-2", x=1920)])
            if args == ("-j", "version"):
                return '{"version":"0.56.2"}'
            if args == ("-j", "status"):
                return '{"configProvider":"lua"}'
            if args == ("-j", "devices"):
                names = [item.name for item in devices]
                if names and behavior == "collision":
                    names.append(names[0] + "-1")
                return json.dumps({"tablets": [{"name": name, "address": "0x1"} for name in names]})
            assert args[0] == "eval"
            evaluations.append(args[1])
            assert len(devices) == 1 and not devices[0].events
            if behavior == "rejected":
                return "error: refresh failed"
            return "ok\n"

        monkeypatch.setattr(hyprland, "_query", query)
        worker = daemon.Daemon()
        frames = iter([bytes.fromhex("0941a1359d0005400088130501")])
        handle = SimpleNamespace(read=lambda _: next(frames, b""), close=lambda: None)
        monkeypatch.setattr(worker, "handles", [(Interface("/dev/test", 2), handle)])
        try:
            worker.ensure_output()
            assert worker.output_future is not None
            with server.accept()[0] as events:
                if behavior in ("rejected", "collision"):
                    with pytest.raises((OSError, ValueError)):
                        worker.output_future.result(timeout=2)
                    worker.ensure_output()
                    assert not worker.snapshot()["pen_active"]
                    assert devices[0].closed and not devices[0].events
                    if behavior == "collision":
                        assert not evaluations
                    else:
                        assert len(evaluations) == 1
                        assert worker.output_error is not None and "Stop and start" in worker.output_error
                        worker.next_output_retry = 0
                        worker.ensure_output()
                        assert worker.output_future is None
                    return

                worker.output_future.result(timeout=2)
                if behavior == "reload_during_setup":
                    events.sendall(b"configreloaded>>\n")
                worker.ensure_output()
                assert commands.count(("-j", "monitors")) == 2
                name = devices[0].name
                assert name.startswith("tabletkey-vo1060-hypr-") and len(name.split("-")[-2]) == 32
                assert evaluations == [
                    f'hl.device({{ name = "{name}", output = "DP-2" }}); hl.exec_scheduled_prop_refresh_immediately()'
                ]
                if behavior == "reload_during_setup":
                    assert not worker.snapshot()["pen_active"]
                    assert devices[0].closed and not devices[0].events
                    return

                assert worker.snapshot()["pen_active"]
                worker.poll_input()
                assert (ecodes.EV_ABS, ecodes.ABS_PRESSURE, 5000) in devices[0].events
                events.sendall(b"configre")
                worker.poll_input()
                assert worker.snapshot()["pen_active"]
                events.sendall(b"loaded>>\n")
                previous_events = devices[0].events[:]
                worker.poll_input()
                assert not worker.snapshot()["pen_active"]
                assert devices[0].closed and devices[0].events == previous_events
                worker.next_output_retry = 0
                worker.ensure_output()
                assert worker.output_future is None
        finally:
            worker.shutdown()


def test_stale_hyprland_failure_does_not_block_new_settings(monkeypatch):
    monkeypatch.setattr(daemon, "load_settings", Settings)
    worker = daemon.Daemon()
    monkeypatch.setattr(worker, "handles", [(Interface("/dev/test", 2), SimpleNamespace(close=lambda: None))])
    try:
        obsolete = Future()
        worker.output_future = obsolete
        worker.close_output()
        worker.next_output_retry = float("inf")
        obsolete.set_exception(hyprland.RouteInvalidatedError("outdated route failure"))
        worker.ensure_output()
        assert worker.output_error is None
        assert worker.hyprland_route_error is None
        assert worker.next_output_retry == float("inf")
    finally:
        worker.shutdown()


def test_cancelled_query_reaps_the_command(monkeypatch):
    cancelled = Event()
    spawn = subprocess.Popen
    children = []

    def popen(args, **kwargs):
        child = spawn([sys.executable, "-c", "import time; time.sleep(60)"], **kwargs)
        children.append(child)
        cancelled.set()
        return child

    monkeypatch.setattr(hyprland.subprocess, "Popen", popen)
    with pytest.raises(OSError, match="setup was cancelled"):
        hyprland._query("-j", "monitors", cancelled=cancelled)
    assert children[0].poll() is not None
