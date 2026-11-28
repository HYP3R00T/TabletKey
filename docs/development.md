# Development

Run commands from the repository root with Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). Versions and dependency groups live in [project metadata](../pyproject.toml), [the Python pin](../.python-version), and [the uv lockfile](../uv.lock).

| Command | Purpose and effects |
| --- | --- |
| `uv sync --locked --managed-python` | Set up the locked development environment, using uv-managed Python with build headers for evdev. Updates the local environment. |
| `uv run tabletkey` | Launch the source checkout's settings app. Starting the driver is a separate action. |
| `uv run pytest` | Run hardware-independent tests. Use `QT_QPA_PLATFORM=offscreen` without a graphical session. |
| `uv run ruff check .` | Lint Python using [ruff.toml](../ruff.toml). Add `--fix` only to apply fixes. |
| `uv run ruff format --check .` | Check Python formatting. Omit `--check` to rewrite files. |
| `uv run ty check` | Type-check Python. |
| `rumdl check AGENTS.md docs website/src/pages` | Check Markdown with [rumdl.toml](../rumdl.toml). |
| `prek run --all-files` | Run the [configured hooks](../.pre-commit-config.yaml). Some hooks can update files, including the requirements export and Python formatting. |
| `uv build` | Build the wheel and source distribution into `dist/`. CI also validates metadata with `uvx twine check --strict dist/*` and smoke-tests the wheel entry point. |

Run pytest, both Ruff checks, and ty for changes. [Mise](../mise.toml) provides local tooling and tasks. Its enter hook sets up the configured Git hooks when Prek is present. `mise run sync` upgrades dependencies as well as syncing the environment. CI runs [repository and Python checks](../.github/workflows/ci.yml) independently of device access. See [hardware evidence](designs/vo1060.md#hardware-evidence) for what still needs physical testing.

## Hyprland pen prototype

Run these commands from the checkout in the active Hyprland 0.56.2 Lua session. Use the desktop user with existing VO1060 access and stop OpenTabletDriver before starting TabletKey.

1. Run `uv run tabletkey displays` to identify the connector you want to test. With two independent displays, choose the non-default one.
2. Open `uv run tabletkey`. Stop any running TabletKey driver, then under **Pen & display**, enable the pen and choose that connector. Save the settings, start the driver, and wait for **output ready**.
3. In a drawing app on that connector, hover over each corner and make a stroke from light to firm pressure. Check where the first stroke lands. A single display can verify pen operation and pressure. Use a second independent display to verify the selected-output binding.
4. If the driver reports a blocked route, inspect `uv run tabletkey daemon status --json` for `output_error`. After a compositor reload or display change, stop and start the driver to establish a new route.

The prototype supports one selected display at a time. The [Hyprland design](designs/hyprland.md#physical-acceptance-checks) records the physical acceptance checks before full reload recovery.

## Website and screenshots

User-facing copy lives under [website/src/pages](../website/src/pages/). Install Node.js 26 and npm, then use these commands from the root. The [website lockfile](../website/package-lock.json) pins the Astro build dependencies.

```sh
npm --prefix website ci
npm --prefix website run dev
npm --prefix website run build
npm --prefix website run verify
```

`ci` installs the locked dependencies. The dev server displays local changes, and `mise run docs` starts the same server. The build writes `website/dist/`. Verification checks that build's routes, fragments, links, screenshots, sitemap, 404 page, and custom domain. `npm --prefix website run preview` serves the built output. GitHub Pages [builds and verifies](../.github/workflows/docs.yml) site changes and deploys from its configured push branches. See the [site design](designs/website.md) for the migration and rollback.

Refresh the canonical screenshots in [website/public/assets/screenshots](../website/public/assets/screenshots/) with `uv run python tools/screenshots.py`. This rewrites four PNGs from the real Qt UI using temporary settings and offscreen rendering, with no hardware access or daemon startup. Review the images after UI changes. The README links to the source files, and Astro serves them at `/assets/screenshots/`.

## Designs and evidence

Use the [design index](designs/SITEMAP.md) to find the document that owns a change. Add only real designs and keep their paths stable. Record requirements, architectural choices, alternatives, rationale, and verification in the owning design. Keep its status and index entry in sync and distinguish approved work from shipped behavior. Link related decisions from dependent designs. Keep observations and open physical checks in [hardware evidence](designs/vo1060.md#hardware-evidence). Use one source line per prose paragraph.

## Changelog

Update [CHANGELOG.md](../CHANGELOG.md) by hand for user-visible package changes. The publish workflow leaves the version and changelog untouched.

### Writing an entry

Add short bullets under `## Unreleased` in **Added**, **Changed**, **Fixed**, or **Breaking** groups. Omit empty groups, name the affected feature and its effect, and tell users what to do for breaking changes. Mark hardware and compatibility claims according to physical verification. Internal refactors, test-only changes, and routine dependency updates belong here only when users are affected. Keep released entries intact.

### Preparing a version

Replace the Unreleased heading with the release version and match `project.version` in [pyproject.toml](../pyproject.toml). Review the wording with the code and use a new version for each publish, since PyPI prevents replacement of an existing release file.

## Publish to PyPI

After the version and changelog changes are authorized and pushed, confirm CI passed on the commit to publish. Run **Publish to PyPI** manually on `main`. The [workflow](../.github/workflows/publish.yml) uses `UV_PUBLISH_TOKEN` as a PyPI API token and runs `uv build` then `uv publish` in one job. CI is separate, and the workflow leaves Git tags and GitHub releases to the maintainer.
