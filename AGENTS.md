# TabletKey

Standalone Python/uv driver and settings app for the VEIKK VO1060 on COSMIC/Linux. Keep the driver scoped to USB `2feb:000b`.

- Use the [README](README.md) for user entry points, [development](docs/development.md) for commands and maintenance, [designs](docs/designs/SITEMAP.md) for design decisions, and [hardware evidence](docs/designs/vo1060.md#hardware-evidence) for protocol and physical validation.
- Keep observed evidence separate from inferred decoding, implemented behavior, and proposals.
- Driver startup explicitly initializes the target and grabs only its native input nodes. Diagnostics stay read-only. Never access other USB devices, record unrelated keyboard input, silently change input permissions, or install services.
- Refuse concurrent OpenTabletDriver (OTD) operation. The explicit `--replace-otd` option pauses its user service. Disabling or uninstalling OTD requires authorization.
- Keep raw captures under ignored `captures/`. Committing captures or proprietary Windows binaries requires explicit authorization.
- Commits, pushes, publishing, and deployment require explicit authorization.
