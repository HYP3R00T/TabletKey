# Hyprland display and pen support

- **Author** Rajesh Das
- **Status** Startup prototype implemented. Physical validation pending.
- **Date** 2026-11-28

## Overview

Add Hyprland support for the VEIKK VO1060 so TabletKey can use the pen, buttons, and wheel on Omarchy. Use `hyprctl` for Hyprland display discovery and preserve the current display discovery and pen routing on COSMIC.

The source checkout contains a startup prototype for Hyprland 0.56.2 with Lua configuration. It supports one selected output, including a named output in a multi-monitor layout. On a detected compositor reload, topology change, or lost event stream, TabletKey closes output and requires a driver restart. The recovery design below remains proposed. [Prototype test instructions](../development.md#hyprland-pen-prototype)

## The Problem

TabletKey currently runs `cosmic-randr list` when pen output is enabled and uses COSMIC's device settings to bind each virtual pen to its monitor. On the reported Omarchy session, `cosmic-randr` was absent and `hyprctl -j monitors` reported one active monitor, `HDMI-A-1`. That confirms display discovery is available on this session. Pen routing and pressure delivery on Hyprland still need physical verification. [Current driver design](vo1060.md#desktop-integration) · [Hyprland monitor commands](https://wiki.hypr.land/configuring/core/advanced-configuration/using-hyprctl/)

The app can report that the driver started while output setup is blocked. The current setup also discards keyboard and wheel output if pen setup fails. Disabling the pen bypasses the display check and leaves the user without pen output.

## Goals

- Start TabletKey with pen output enabled on Hyprland and discover active monitors through `hyprctl` in the user's session.
- Map the pen to the selected monitor and preserve the pressure, proximity, tip, and barrel-button behavior used by drawing apps. Define the behavior of **Primary monitor** and **All enabled monitors** before claiming feature parity on Hyprland.
- Preserve COSMIC display discovery, virtual pen routing, and existing TabletKey settings.
- Tell users whether the daemon is running and whether tablet output is ready. Give an actionable error if display discovery or pen routing fails.
- Verify the Hyprland path with a physical VO1060 in a drawing app and check the COSMIC path for regressions.

## Non-Goals

- Support for other desktop environments or USB devices beyond `2feb:000b`.
- Changes to the tablet protocol, permission setup, service installation, or OpenTabletDriver handoff.
- Writes to global compositor input settings. TabletKey manages only the routes for its own virtual pens.

## Critical User Journeys

- On Hyprland with one active monitor, start TabletKey with pen enabled. The settings window reports when output is ready. A drawing app receives pen movement, tip contact, and pressure, and assigned shortcuts and wheel actions work.
- On Hyprland with multiple monitors, select a named monitor and save. Once the route is ready, pen input goes to that monitor. After TabletKey detects a disconnect or reload, it pauses output until it establishes the current route. If the selected monitor disappears, TabletKey keeps the saved target and reports that it is unavailable. A stroke interrupted by route loss must start again after the pen controls are released.
- On COSMIC, start with an existing profile. The same monitor choice, pen mapping, and button and wheel bindings continue to work through the existing COSMIC backend.

## Technical Plan

### Discover displays in the active session

Add Hyprland discovery alongside COSMIC discovery in [`displays.py`](../../src/tabletkey/displays.py). Use the daemon's graphical-session environment to select the compositor and its instance. An installed command alone does not identify the active session. Keep `cosmic-randr list` and the current COSMIC parser on the COSMIC path. On Hyprland, query `hyprctl -j monitors`, validate the response, and convert active outputs to the existing `Display` model. Bound command time and report missing tools, unreachable sessions, malformed responses, and empty output with an actionable message. [Hyprland monitor commands](https://wiki.hypr.land/configuring/core/advanced-configuration/using-hyprctl/) · [Hyprland session IPC](https://wiki.hypr.land/ipc/)

Normalize monitor position, scale, and rotation into logical desktop rectangles and account for mirrored outputs before mapping pen coordinates. Retain the saved `auto`, `all`, and connector-name settings. For `auto` on Hyprland, use a stable display order and explain the selection rule in the UI. The compositor's `focused` field changes as the user works, so using it on every scan could move the pen to a different monitor during a session. Keep the COSMIC primary-monitor rule.

### Preserve the pen and daemon lifecycle

Keep pressure, coordinate mapping, and proximity handling in [`pen.py`](../../src/tabletkey/pen.py). Separate compositor-specific routing from pen report emission. The existing mapping for **All enabled monitors** uses one virtual pen per monitor, maps across desktop bounds, and releases proximity before entering a different monitor. Carry that behavior forward where the selected Hyprland routing approach can support it. A routing failure must prevent the affected pen from emitting events under an unverified mapping.

Use the existing output worker and generation counter in [`daemon.py`](../../src/tabletkey/daemon.py) for discovery, device creation, work invalidated by settings changes, and cleanup. Keep monitor refresh and retries off the control socket thread. In [`gui.py`](../../src/tabletkey/gui.py), show the active output state independently of a successful daemon start. Retain the saved target when its monitor is offline and show which target needs attention.

```text
TabletKey settings → daemon output worker → active compositor → display geometry
VO1060 reports    → shared pen mapping   → TabletKey virtual pen → bound monitor
```

### Apply Hyprland pen routes automatically

The initial routing path targets the user's Hyprland 0.56.2 Lua session. Read-only checks confirmed that provider and one active monitor named `HDMI-A-1`. A Hyprland routing attempt creates virtual pens with names of the form `tabletkey-vo1060-hypr-<128-bit random token in lowercase hex>-<index>`. Allocate a fresh token from the operating system's random source for every attempt. Take a tablet snapshot before creation and require one exact new entry per expected name after creation. Ignore pad and tool rows. Reject a preexisting name, an absent or duplicate expected entry, or a conflicting suffixed registration. An exact match in this fresh namespace addresses accidental collisions. Hyprland's name and opaque address provide no authentication against a local process deliberately copying an allocated name. Preserve the established COSMIC virtual pen names and route writer. [Hyprland 0.56.2 tablet listing](https://github.com/hyprwm/Hyprland/blob/v0.56.2/src/debug/HyprCtl.cpp#L807-L839)

After registration and a current monitor check, submit the full route set in one fixed `hyprctl eval` request. For each owned pen, `hl.device` sets only its `output` field. After the last rule, call `hl.exec_scheduled_prop_refresh_immediately()` in the same evaluation. In Hyprland 0.56.2, `hl.device` schedules a deferred input refresh and the helper runs that pending refresh synchronously, including tablet configuration. Invoke `hyprctl` without a shell and pass names as escaped Lua strings. Require the expected version and provider, a successful exit with the exact `ok` reply, and a still-current generation before publishing output. A plain `hl.device` acknowledgment or device listing is insufficient. If the helper or route application fails, keep pen output blocked. The helper can reapply other input devices' existing settings as part of Hyprland's refresh. TabletKey writes only the owned pen rules. [Lua rule scheduling](https://github.com/hyprwm/Hyprland/blob/v0.56.2/src/config/lua/bindings/LuaBindingsConfigRules.cpp#L1088-L1098) · [Synchronous refresh](https://github.com/hyprwm/Hyprland/blob/v0.56.2/src/config/supplementary/propRefresher/PropRefresher.cpp#L30-L65) · [Hyprland 0.56 refresh documentation](https://wiki.hypr.land/0.56.0/configuring/advanced-and-cool/expanding-functionality/#prop-refresh)

Closing a virtual pen removes the device. Its in-memory Hyprland rule can remain until a subsequent compositor reload or exit, including after partial setup, disable, stop, or crash. Retire each allocation permanently when its devices close. This isolates dormant rules and any late command from subsequent virtual pens. TabletKey leaves Hyprland configuration files untouched and issues no compositor reload for cleanup. [Tablet removal](https://github.com/hyprwm/Hyprland/blob/v0.56.2/src/managers/input/InputManager.cpp#L1581-L1587) · [Hyprland runtime rule reset](https://github.com/hyprwm/Hyprland/blob/v0.56.2/src/config/lua/ConfigManager.cpp#L700-L711)

### Suspend input when a route is invalidated

Connect to the current Hyprland instance's event socket before route setup. Treat `configreloaded`, `monitoraddedv2`, `monitorremovedv2`, and loss of the event stream as invalidations. Process available invalidations before publishing setup results or emitting input. Reconcile against a fresh monitor and route snapshot after reconnect. Hyprland can change the route before TabletKey sees an event, so the suspension guarantee starts when TabletKey observes the invalidation. Input already sent to the compositor may still be processed under a changed route. [Hyprland 0.56 IPC events](https://wiki.hypr.land/0.56.0/ipc/) · [Reload notification order](https://github.com/hyprwm/Hyprland/blob/v0.56.2/src/config/lua/ConfigManager.cpp#L847-L854)

After observing invalidation, stop pen emission and remove the affected virtual pens without synthesizing a tip-up or other pen reports through the uncertain route. Hyprland can reposition the pointer even on tip-up. Device removal must end the old contact and proximity state in the drawing app. After reconciling, wait for a fresh valid physical report with the tip and both barrel buttons released before sending new pen events. This interrupts held strokes and prevents TabletKey from replaying them on a replacement virtual pen. [Hyprland tip handling](https://github.com/hyprwm/Hyprland/blob/v0.56.2/src/managers/input/Tablets.cpp#L178-L192)

### Fence setup, refresh, and shutdown

Tag setup and refresh with both the output generation and the event connection that started them. On invalidation, mark that work cancelled before processing any results. Only a current, uncancelled result on the reconciled connection can publish readiness, errors, connectors, or retry timing. Discard stale results and dispose of their devices even when a worker returns an error. Treat failed geometry verification as an invalidation while routing is active. A current successful discovery can still publish the connector list if routing fails. Failed discovery clears the current connector list and keeps the stored monitor target.

Use a six-second monotonic deadline for a Hyprland setup attempt, including registration, command I/O, cancellation, and cleanup. Reserve its last second for cleanup. Cap each command and the registration wait at two seconds, further limited by the time remaining before the cleanup reserve. Use cancellable subprocess I/O and check cancellation and the deadline before starting each command or sending another compositor request. On stop, cancel immediately, terminate or kill and reap the pending command, and close owned virtual devices before joining the worker and unlinking IPC. Fit this path within the existing ten-second stop window. Socket reconnects and display refresh use bounded, cancellable waits and do not extend a setup attempt's deadline.

A cancelled or unsuccessful mutation may already have reached Hyprland. Close the attempt's devices and retire their names, even if a late reply arrives. If the request might have partially applied or its result is unknown, block automatic route writes until TabletKey observes a subsequent compositor reload and reconciles, or the user restarts TabletKey in the active session. Report that recovery action. Retry transient failures before a write at the existing three-second interval while output remains eligible. Keep COSMIC on its existing routing, naming, and teardown path.

### Physical acceptance checks

- Prototype registration and synchronous routing on Hyprland 0.56.2 with Lua before implementing full recovery. On the user's VO1060, first verify all four corners, hover, tip contact, pressure variation in a drawing app, both barrel buttons, an assigned shortcut, and wheel scrolling on `HDMI-A-1`.
- Before building full recovery, verify first contact and pressure on a non-default monitor with two independent displays. Use a tablet position that the compositor's default mapping would place outside the chosen display. Confirm that the explicit route places that input on the chosen display. If a second display is unavailable, record the single-display evidence and keep the routing proof and full recovery pending.
- During recovery validation, hold the tip and a barrel button across a Hyprland reload on that non-default monitor. Confirm that device removal ends the contact in the drawing app, that no held stroke reappears after reconciliation, and that the first fresh stroke lands on the chosen monitor. Repeat after disconnect and reconnect and after stopping and restarting TabletKey without a compositor reload. Also verify each named target and **All enabled monitors** before claiming multi-monitor support.
- Regression-check the COSMIC discovery and routing path with existing settings, and record which COSMIC checks ran on physical hardware.

## Alternatives Considered

### User-owned persistent Hyprland rules

TabletKey would still discover monitors with `hyprctl` and create one virtual pen per target display. The user would add a Hyprland per-device `output` rule for each virtual pen. Hyprland would load the saved rules on startup and reload, so TabletKey would not need to reapply them during the session. [Hyprland per-device settings](https://wiki.hypr.land/configuring/core/devices/)

The user would need to maintain those rules when a connector or virtual pen name changes. A missing or stale rule could send pen events to a different display from the one selected in TabletKey. The author selected automatic session routing so the monitor picker can control the mapping directly. This puts reload recovery and routing errors in TabletKey, where they can be tested and reported to the user.

## Detailed Implementation Plan

1. **[`displays.py`](../../src/tabletkey/displays.py)** Identify the backend from the daemon's session. Use an explicit COSMIC or Hyprland desktop declaration first. If the desktop is unspecified, use `HYPRLAND_INSTANCE_SIGNATURE` to identify Hyprland and otherwise retain the existing COSMIC command-line behavior. A declared unsupported desktop receives an actionable pen setup error. Keep the COSMIC parser, route writer, and display data format. On Hyprland, use the instance signature from the launching session and ask the user to restart TabletKey from the active session if that instance becomes unreachable.
2. **`src/tabletkey/hyprland.py` (new)** Keep Hyprland commands, monitor parsing, tablet registration checks, and event-socket handling together. Parse `hyprctl -j monitors` with a two-second command timeout. Require unique connector names, finite positive scale, positive pixel dimensions, integer positions, and a valid transform. Skip disabled outputs and mirror followers, swap the pixel dimensions for transforms 1, 3, 5, and 7, then round each dimension after dividing by scale. A mirror source represents the shared display. For `auto`, prefer an output whose logical top-left is `(0, 0)`, then sort by `(y, x, connector name)`. Ignore cursor focus in this calculation. A saved target that names a mirror follower is unavailable until it is an independent output again. [Hyprland 0.56.2 monitor listing](https://github.com/hyprwm/Hyprland/blob/v0.56.2/src/debug/HyprCtl.cpp#L222-L290)
3. **`src/tabletkey/hyprland.py` (continued)** Before route writes, require `version == "0.56.2"` from `hyprctl -j version` and `configProvider == "lua"` from `hyprctl -j status`. Report unsupported or unconfirmed versions and providers without writing a route. Parse only tablet records with `name` and `address` and without `type` from `hyprctl -j devices`. Generate and check the expected names, run the single rule-and-refresh request, and implement cancellation and timeout handling as described above. Validate socket events and handle partial lines without logging unrelated event payloads or full device inventories. [Hyprland IPC](https://wiki.hypr.land/0.56.0/ipc/)
4. **[`pen.py`](../../src/tabletkey/pen.py)** Allow the backend to provide virtual pen names and routing steps. Keep the COSMIC names, pre-creation route write, and existing teardown. On Hyprland, create pens with the attempt's names and keep them private to setup until the route is ready. Share coordinate mapping, capabilities, and pressure handling. Provide device removal without pen reports for route invalidation and gate resumption on a fresh neutral pen report.
5. **[`daemon.py`](../../src/tabletkey/daemon.py)** Use the selected backend for setup and refresh. Drive the Hyprland event connection without blocking the control socket. Invalidate the generation before a stale result can publish, and service available events before input. Coalesce repeated events, rebuild through the existing single output worker, and keep the five-second display scan. Apply the setup deadline, cancellation, and recovery rules above. Preserve the current all-or-nothing output policy while pen output is enabled. During Hyprland route recovery, release keyboard and wheel output through the existing path and retire affected pen devices without pen reports. Pen-disabled startup continues to support buttons and wheel without querying the compositor. Keep `--no-device` and output-disabled mode free of compositor routing calls.
6. **[`gui.py`](../../src/tabletkey/gui.py)** Label the immediate start confirmation as daemon startup. Use polled state to report whether output is ready, starting, or blocked, and show the compositor-specific failure and recovery action. Use **Automatic monitor** for Hyprland's `auto` label and explain its stable selection rule. Keep the COSMIC **Primary monitor** label. Refresh the connector picker from the daemon's display state and retain the saved connector as an unavailable choice if it disappears. Keep the settings schema and stored values.
7. **[`tests/test_displays.py`](../../tests/test_displays.py), `tests/test_hyprland.py` (new), [`tests/test_pen.py`](../../tests/test_pen.py)** Cover compositor selection, unchanged COSMIC parsing and routing, valid and malformed Hyprland responses, scale and all transform values, offsets, mirrors, and focus independence. Use fake commands and sockets for competing registration, duplicate or suffixed names, fragmented events, and a successful rule reply without a completed refresh. Assert one combined route-and-refresh request, withheld emission until it completes, and use of fresh names after partial application or teardown. Verify that invalidation closes Hyprland pens without sending a tip-up and that held controls cannot enter the new virtual device.
8. **[`tests/test_daemon.py`](../../tests/test_daemon.py), [`tests/test_gui.py`](../../tests/test_gui.py)** Cover reload with identical geometry, buffered invalidation before publication, failed refresh, event-socket loss and failed reconnect, and stale setup or refresh successes and failures. Verify that stale work cannot replace readiness, connectors, errors, or retry timing. Stop during a stalled request after a simulated partial write, verify cleanup within the stop budget, and confirm that recovery cannot reuse the retired route names. Also cover pen-disabled startup, the no-device path, and the UI's startup, recovery, and unavailable-target status. Keep all automated tests independent of live input devices and compositor state.
9. **[`README.md`](../../README.md), [`pyproject.toml`](../../pyproject.toml), [`CHANGELOG.md`](../../CHANGELOG.md), and the website pages [`index.astro`](../../website/src/pages/index.astro), [`getting-started.md`](../../website/src/pages/getting-started.md), [`guide.md`](../../website/src/pages/guide.md), and [`troubleshooting.md`](../../website/src/pages/troubleshooting.md)** Document the desktop paths, supported Hyprland provider, `hyprctl` requirement, monitor selection, and status diagnostics. Describe support according to verification results. Add the user-visible change under **Unreleased** in the changelog.
10. **[`vo1060.md`](vo1060.md) and this design** Link the implemented compositor behavior and record physical observations in the driver design's hardware evidence section. Retain pending checks for combinations that were unavailable. Keep observed registration, routing, and pressure behavior separate from intended behavior and automated coverage.

### Verification Plan

- Run `QT_QPA_PLATFORM=offscreen uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, and `uv run ty check`. Build and verify the website after updating its public documentation.
- Run the physical acceptance checks above on the user's Omarchy session. Record the Hyprland version and provider, TabletKey target, number of independent displays, drawing app, and outcomes. Verify named multi-monitor routing separately when a second display is available.
- Run COSMIC parser, routing, daemon, and GUI regressions as part of the automated suite. Where a COSMIC session and VO1060 are available, check startup, pen mapping and pressure, and shortcuts and wheel against an existing profile.

## Validation still needed

- Verify the immediate refresh on the installed Lua provider, including first contact on a non-default output and the effect of the input refresh on other existing device settings.
- Verify that removal of an invalidated virtual pen ends contact in the drawing app without a synthetic tip-up.
- Decide which legacy Hyprland providers and versions to support after the initial Omarchy validation.
- Verify geometry on physical scaled, rotated, mirrored, and offset displays when those setups are available.

*Drafted with EGM*
