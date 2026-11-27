"""Verify the public GitHub Pages output."""

import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree

SITE = "https://tabletkey.hyperoot.dev"
REPOSITORY_DOCS = "https://github.com/HYP3R00T/TabletKey/blob/main/docs/"
ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "website" / "dist"
SCREENSHOTS = ("area.png", "buttons.png", "detection.png", "pressure.png")

PUBLIC_ROUTES = ("/", "/getting-started/", "/guide/", "/troubleshooting/")


class Page(HTMLParser):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.targets: set[str] = set()
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if anchor := attributes.get("id"):
            self.ids.add(anchor)
        target = attributes.get("href") or attributes.get("src")
        if target and tag in {"a", "img", "link", "script"}:
            self.targets.add(target)


def markdown_anchors(path: Path) -> set[str]:
    headings = re.findall(r"^#{1,6} (.+)$", path.read_text(encoding="utf-8"), re.MULTILINE)
    return {re.sub(r"[^\w -]", "", name.lower()).replace(" ", "-") for name in headings}


def main() -> None:
    errors = []
    pages = {path: Page(path) for path in OUTPUT.rglob("*.html")}

    errors.extend(
        f"Missing public route {route}"
        for route in PUBLIC_ROUTES
        if OUTPUT / route.lstrip("/") / "index.html" not in pages
    )

    for path, page in sorted(pages.items()):
        source = "/" + path.relative_to(OUTPUT).as_posix().removesuffix("index.html")
        for target in sorted(page.targets):
            url = urlsplit(urljoin(SITE + source, target))
            fragment = unquote(url.fragment)
            if target.startswith(REPOSITORY_DOCS):
                markdown = ROOT / unquote(url.path.split("/blob/main/", 1)[1])
                if not markdown.is_file() or (fragment and fragment not in markdown_anchors(markdown)):
                    errors.append(f"{source} links to missing repository content {target}")
            if url.netloc != urlsplit(SITE).netloc:
                continue
            destination = OUTPUT / unquote(url.path).lstrip("/")
            if destination.is_dir():
                destination /= "index.html"
            if not destination.is_file():
                errors.append(f"{source} links to missing output {target}")
            elif fragment and destination in pages and fragment not in pages[destination].ids:
                errors.append(f"{source} links to missing fragment {target}")

    cname = OUTPUT / "CNAME"
    if not cname.is_file() or cname.read_text(encoding="utf-8").strip() != urlsplit(SITE).netloc:
        errors.append("Missing or incorrect custom domain in the root CNAME")

    sitemap = OUTPUT / "sitemap.xml"
    if not sitemap.is_file():
        errors.append("Missing /sitemap.xml")
    else:
        urls = {url.text for url in ElementTree.parse(sitemap).getroot().findall(".//{*}loc")}
        expected_urls = {SITE + route for route in PUBLIC_ROUTES}
        if urls != expected_urls:
            errors.append("/sitemap.xml must list the four public routes")
    if OUTPUT / "404.html" not in pages:
        errors.append("Missing /404.html")

    for name in SCREENSHOTS:
        canonical = ROOT / "website" / "public" / "assets" / "screenshots" / name
        served = OUTPUT / "assets" / "screenshots" / name
        if not canonical.is_file() or not served.is_file() or served.read_bytes() != canonical.read_bytes():
            errors.append(f"Missing or mismatched screenshot /assets/screenshots/{name}")

    errors.extend(
        f"Maintainer content was included under /{directory}/"
        for directory in ("docs", "designs", "development")
        if (OUTPUT / directory).exists()
    )
    if any(OUTPUT.rglob("*.md")):
        errors.append("Raw Markdown was included in the Pages output")

    if errors:
        raise SystemExit("\n".join(errors))
    print(
        f"Verified {len(PUBLIC_ROUTES)} public routes, site links and section targets, {len(SCREENSHOTS)} screenshots, and CNAME."
    )


if __name__ == "__main__":
    main()
