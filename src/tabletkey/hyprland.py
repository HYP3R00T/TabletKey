"""Hyprland startup routing for one TabletKey virtual pen."""

from __future__ import annotations

import json
import math
import os
import re
import secrets
import socket
import subprocess
import time
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tabletkey.displays import Display


INVALIDATIONS = {b"configreloaded", b"monitoraddedv2", b"monitorremovedv2"}


class RouteInvalidatedError(OSError):
    """The prototype requires a driver restart after an unsafe routing change."""


def is_hyprland() -> bool:
    desktops = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
    desktops = {desktop.strip() for desktop in desktops if desktop.strip()}
    return "cosmic" not in desktops and (
        "hyprland" in desktops or (not desktops and bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")))
    )


def _query(*args: str, deadline: float = math.inf, cancelled: Event | None = None) -> str:
    deadline = min(deadline, time.monotonic() + 2)
    command = f"hyprctl {' '.join(args[:2] if args[0] == '-j' else args[:1])}"
    try:
        if cancelled is not None and cancelled.is_set():
            raise OSError("Hyprland pen setup was cancelled")
        if deadline <= time.monotonic():
            raise TimeoutError(f"{command} exceeded the Hyprland setup deadline")
        with subprocess.Popen(
            ["hyprctl", *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace"
        ) as process:
            try:
                while True:
                    if cancelled is not None and cancelled.is_set():
                        raise OSError("Hyprland pen setup was cancelled")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError(f"{command} timed out")
                    try:
                        stdout, _ = process.communicate(
                            timeout=remaining if cancelled is None else min(remaining, 0.05)
                        )
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if process.returncode:
                    raise OSError(f"{command} exited with status {process.returncode}")
                return stdout
            finally:
                if process.poll() is None:
                    process.kill()
    except FileNotFoundError as exc:
        raise OSError("hyprctl is unavailable. Start TabletKey from your Hyprland session.") from exc


def _decode_json(text: str, command: str):
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ValueError(f"Hyprland returned invalid JSON for {command}") from exc


def parse_monitors(text: str) -> list[Display]:
    from tabletkey.displays import Display

    monitors = _decode_json(text, "monitors")
    if not isinstance(monitors, list):
        raise ValueError("Hyprland monitors must be a list")
    displays = []
    seen = set()
    for monitor in monitors:
        if not isinstance(monitor, dict):
            raise ValueError("Invalid Hyprland monitor entry")
        disabled, mirror = monitor.get("disabled"), monitor.get("mirrorOf")
        if not isinstance(disabled, bool) or not isinstance(mirror, str):
            raise ValueError("Hyprland did not report whether a display is enabled or mirrored")
        if disabled or mirror != "none":
            continue
        name = monitor.get("name")
        if not isinstance(name, str) or not name or "\0" in name or name in seen:
            raise ValueError("Hyprland reported a missing or duplicate monitor name")
        x, y, width, height, transform = (monitor.get(key) for key in ("x", "y", "width", "height", "transform"))
        if not all(type(value) is int for value in (x, y, width, height, transform)):
            raise ValueError(f"Invalid Hyprland geometry for {name}")
        scale = monitor.get("scale")
        if width <= 0 or height <= 0 or transform not in range(8) or type(scale) not in (int, float) or scale <= 0:
            raise ValueError(f"Invalid Hyprland geometry for {name}")
        try:
            if transform in (1, 3, 5, 7):
                width, height = height, width
            if not math.isfinite(scale):
                raise ValueError(f"Invalid Hyprland scale for {name}")
            logical_width = max(1, math.floor(width / scale + 0.5))
            logical_height = max(1, math.floor(height / scale + 0.5))
        except (OverflowError, ValueError) as exc:
            raise ValueError(f"Invalid Hyprland logical geometry for {name}") from exc
        displays.append(Display(name, x, y, logical_width, logical_height))
        seen.add(name)
    if not displays:
        raise ValueError("Hyprland reported no independent enabled displays")
    return sorted(displays, key=lambda display: ((display.x, display.y) != (0, 0), display.y, display.x, display.name))


def detect_monitors() -> list[Display]:
    return parse_monitors(_query("-j", "monitors"))


def _lua_string(value: str) -> str:
    # Three decimal digits keep an escaped byte separate from any following digit.
    escaped = (chr(byte) if 32 <= byte <= 126 and byte not in (34, 92) else f"\\{byte:03d}" for byte in value.encode())
    return '"' + "".join(escaped) + '"'


class PenRoute:
    def __init__(self, cancelled: Event) -> None:
        self.cancelled = cancelled
        # Leave one second of the six-second setup budget for local teardown.
        self.deadline = time.monotonic() + 5
        self.pen_name = f"tabletkey-vo1060-hypr-{secrets.token_hex(16)}-0"
        self.buffer = b""
        signature = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", signature):
            raise OSError("Hyprland session is unavailable. Start TabletKey from your Hyprland session.")
        runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        self.events = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self.events.settimeout(0.5)
            self.events.connect(str(Path(runtime) / "hypr" / signature / ".socket2.sock"))
            self.events.setblocking(False)
        except OSError as exc:
            self.close()
            raise OSError("Cannot watch Hyprland display changes. Start TabletKey from your Hyprland session.") from exc

    def close(self) -> None:
        self.events.close()

    def check_events(self) -> None:
        # Stop on an overrun as well as a lost connection.
        try:
            for _ in range(8):
                chunk = self.events.recv(4096)
                if not chunk:
                    break
                lines = (self.buffer + chunk).split(b"\n")
                self.buffer = lines.pop()
                if len(self.buffer) > 4096 or any(line.partition(b">>")[0] in INVALIDATIONS for line in lines):
                    break
        except BlockingIOError:
            return
        except OSError:
            pass
        raise RouteInvalidatedError(
            "Hyprland routing changed or its event stream was lost. Stop and start the TabletKey driver."
        )

    def _json(self, command: str, deadline: float = math.inf):
        return _decode_json(
            _query("-j", command, deadline=min(deadline, self.deadline), cancelled=self.cancelled), command
        )

    def monitors(self) -> list[Display]:
        return parse_monitors(_query("-j", "monitors", deadline=self.deadline, cancelled=self.cancelled))

    def _registration_count(self, deadline: float = math.inf) -> int:
        devices = self._json("devices", deadline)
        if not isinstance(devices, dict) or not isinstance(devices.get("tablets"), list):
            raise ValueError("Hyprland did not report registered tablet devices")
        matches = 0
        for entry in devices["tablets"]:
            if not isinstance(entry, dict) or "type" in entry:
                continue
            name = entry.get("name")
            if not isinstance(name, str):
                continue
            if name.startswith(self.pen_name + "-") or (name == self.pen_name and not entry.get("address")):
                raise ValueError("Hyprland reported an ambiguous TabletKey virtual pen")
            matches += name == self.pen_name
        return matches

    def prepare(self) -> None:
        version = self._json("version")
        status = self._json("status")
        if (
            not isinstance(version, dict)
            or version.get("version") != "0.56.2"
            or not isinstance(status, dict)
            or status.get("configProvider") != "lua"
        ):
            raise ValueError("The TabletKey Hyprland pen prototype requires Hyprland 0.56.2 with Lua configuration")
        if self._registration_count():
            raise ValueError("The TabletKey virtual pen name is already registered")
        self.check_events()

    def bind(self, display: Display) -> None:
        registration_deadline = min(self.deadline, time.monotonic() + 2)
        while time.monotonic() < registration_deadline:
            if self.cancelled.is_set():
                raise OSError("Hyprland pen setup was cancelled")
            matches = self._registration_count(registration_deadline)
            if matches > 1:
                raise ValueError("Hyprland registered more than one device with the TabletKey virtual pen name")
            if matches == 1:
                break
            self.cancelled.wait(0.05)
        else:
            raise OSError("Hyprland did not register the TabletKey virtual pen")

        if display not in self.monitors():
            raise RouteInvalidatedError("The selected Hyprland monitor changed. Stop and start the TabletKey driver.")
        self.check_events()
        script = (
            f"hl.device({{ name = {_lua_string(self.pen_name)}, output = {_lua_string(display.name)} }}); "
            "hl.exec_scheduled_prop_refresh_immediately()"
        )
        try:
            reply = _query("eval", script, deadline=self.deadline, cancelled=self.cancelled)
            if reply.strip() != "ok":
                detail = " ".join(reply.split())[:200] or "empty reply"
                raise OSError(f"Hyprland did not accept the routing command ({detail})")
        except OSError as exc:
            raise RouteInvalidatedError(
                f"Hyprland pen routing failed. Stop and start the TabletKey driver. {exc}"
            ) from exc
        self.check_events()
