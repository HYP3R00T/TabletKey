# Public website

**Status** Implemented locally. The public cutover is pending.

The public website supports setup, daily use, and troubleshooting for the VEIKK VO1060. Astro builds from `website/`. The [development guide](../development.md) and other maintainer Markdown stay in the source repository.

## Decisions

- Use a static Astro site and the layout, metadata, fonts, and Tailwind Vite integration from the [owner's Astro template](https://github.com/HYP3R00T/astro-project-template) as a reference. The site needs no client framework or server runtime. Tailwind maps the slate and blue palette to semantic utilities and follows the system light/dark setting. Its Node dependencies and version live in [website/package.json](../../website/package.json).
- Publish four user pages at `/`, `/getting-started/`, `/guide/`, and `/troubleshooting/`. The homepage links directly to the hardware evidence in the repository.
- Keep the four screenshots in [Astro’s public assets](../../website/public/assets/screenshots/). Astro serves them at the existing `/assets/screenshots/` URLs, and the [README](../../README.md) links to the same source files. A single set avoids mismatches.
- Keep GitHub Pages and the existing custom domain. The workflow builds with locked dependencies, checks the exact output, and uploads only the Astro distribution. Pull requests build without deployment.

Keeping the old site generator would keep the public build coupled to the maintainer tree. A full starter import would add tools and integrations the static site does not need.

## Verification and rollback

The [website check](../../website/scripts/verify.py) verifies the four public routes, site links and their section targets, screenshot bytes, sitemap, 404 page, and custom domain. The package build remains independent of Node. If an authorized Pages cutover fails, restore the last working Pages artifact or revert the whole migration and rebuild the previous source with its workflow. Keep DNS unchanged.
