#!/usr/bin/env python3
"""Minimal static site generator: Markdown + YAML front matter + Jinja2 -> static HTML.

    uv run build.py                  # production build into ./public
    uv run build.py serve            # dev server: drafts + future pages + live reload
    uv run build.py --drafts         # production build including drafts

Conventions (see CLAUDE.md for the full reference):
    content/_index.md                -> /                (home.html)
    content/<section>/_index.md      -> /<section>/      (section/<section>.html | section.html)
    content/<section>/<slug>.md      -> /<section>/<slug>/   (page/<section>.html | page.html)
    content/<section>/<slug>/index.md -> page bundle; sibling files are copied next to the page
    tags / categories                -> /tags/, /tags/<term>/ (taxonomy.html, term.html)
    static/**                        -> copied verbatim to the output root
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import re
import shutil
import sys
import threading
import time
import traceback
from email.utils import format_datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup
from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.tasklists import tasklists_plugin

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
TEMPLATES = ROOT / "templates"
STATIC = ROOT / "static"
CONFIG = ROOT / "site.yaml"
WATCH = [CONTENT, TEMPLATES, STATIC, CONFIG]

TAXONOMIES = {"tags": "Tags", "categories": "Categories"}
MORE = "<!--more-->"
FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
EPOCH = dt.datetime.min.replace(tzinfo=dt.timezone.utc)

markdown = (
    MarkdownIt("commonmark", {"html": True, "typographer": True})
    .enable(["table", "strikethrough", "replacements", "smartquotes"])
    .use(footnote_plugin)
    .use(tasklists_plugin)
    .use(anchors_plugin, min_level=1, max_level=3)
)


# --------------------------------------------------------------------------- helpers


def urlize(text: str) -> str:
    """Hugo-compatible path segment: lowercase, whitespace -> '-', keep word chars and -.+~"""
    text = re.sub(r"\s+", "-", str(text).strip().lower())
    return re.sub(r"[^\w\-.+~]", "", text)


def to_datetime(value: Any) -> dt.datetime | None:
    """YAML dates/datetimes/strings -> timezone-aware datetime (naive values are UTC, like Hugo)."""
    if value in (None, ""):
        return None
    if isinstance(value, dt.datetime):
        d = value
    elif isinstance(value, dt.date):
        d = dt.datetime(value.year, value.month, value.day)
    else:
        d = dt.datetime.fromisoformat(str(value).strip())
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def as_list(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


def read_markdown(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    if text.startswith("+++"):
        raise SystemExit(f"{path}: TOML front matter is not supported, use YAML (---)")
    match = FRONT_MATTER.match(text)
    if not match:
        return {}, text
    meta = yaml.safe_load(match.group(1)) or {}
    if not isinstance(meta, dict):
        raise SystemExit(f"{path}: front matter must be a YAML mapping")
    return meta, text[match.end():]


def plain_summary(html: str, words: int) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    tokens = re.sub(r"\s+", " ", text).strip().split(" ")
    return " ".join(tokens[:words]) + ("…" if len(tokens) > words else "")


# --------------------------------------------------------------------------- model


class Node:
    """A renderable thing (page, section, taxonomy, term). Unknown attributes fall back to
    front matter, so templates can use `page.download_link` for any custom field."""

    def __init__(self, url: str, meta: dict | None = None):
        self.url = url
        self.params = meta or {}
        self.title = str(self.params.get("title", ""))
        self.description = self.params.get("description")
        self.content = Markup("")
        self.permalink = ""

    def __getattr__(self, name: str) -> Any:
        params = self.__dict__.get("params", {})
        if name in params:
            return params[name]
        raise AttributeError(name)


class Page(Node):
    def __init__(self, url: str, meta: dict, source: Path, section: str):
        super().__init__(url, meta)
        self.source = source
        self.section_name = section
        self.date = to_datetime(meta.get("date"))
        self.publish_date = to_datetime(meta.get("publishDate")) or self.date
        self.lastmod = to_datetime(meta.get("lastmod")) or self.date
        self.draft = bool(meta.get("draft", False))
        self.summary = ""
        self.bundle_dir: Path | None = None
        self.section: Node | None = None
        self.taxonomy_names = {
            "tags": as_list(meta.get("tags")),
            # `category` (singular) is accepted as an alias: older activity files use it.
            "categories": as_list(meta.get("categories")) + as_list(meta.get("category")),
        }
        self.tags: list[Node] = []
        self.categories: list[Node] = []

    @property
    def sort_key(self) -> tuple:
        return (self.date or EPOCH, self.title)


# --------------------------------------------------------------------------- build


class Site:
    def __init__(self, out: Path, drafts: bool, future: bool, dev: bool):
        self.out = out
        self.drafts = drafts
        self.future = future
        self.dev = dev
        self.now = dt.datetime.now(dt.timezone.utc)
        self.config = yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}
        self.config["base_url"] = str(self.config.get("base_url", "")).rstrip("/")
        self.summary_words = int(self.config.get("summary_words", 30))
        self.pages: list[Page] = []
        self.home = Node("/")
        self.sections: dict[str, Node] = {}
        self.taxonomies: dict[str, Node] = {}
        self.rendered_urls: list[tuple[str, dt.datetime | None]] = []
        self.env = Environment(
            loader=FileSystemLoader(TEMPLATES),
            autoescape=select_autoescape(["html", "xml"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.env.filters.update(datefmt=self.datefmt, rfc822=format_datetime)
        # globals are visible inside imported macros too (render context is not)
        self.env.globals.update(asset=self.asset, now=self.now, site=self.config)
        self._asset_hashes: dict[str, str] = {}

    # ---- template helpers

    @staticmethod
    def datefmt(value: dt.datetime | None, fmt: str = "long") -> str:
        if not value:
            return ""
        if fmt == "long":
            return f"{value:%B} {value.day}, {value.year}"
        if fmt == "short":
            return f"{value:%b} {value.year}"
        return value.strftime(fmt)

    def asset(self, path: str) -> str:
        """URL for a file in static/ with a content hash for cache busting."""
        if path not in self._asset_hashes:
            file = STATIC / path.lstrip("/")
            digest = hashlib.sha256(file.read_bytes()).hexdigest()[:10] if file.exists() else "missing"
            self._asset_hashes[path] = digest
        return f"{path}?v={self._asset_hashes[path]}"

    # ---- loading

    def permalink(self, url: str) -> str:
        return self.config["base_url"] + url

    def visible(self, page: Page) -> bool:
        if page.draft and not self.drafts:
            return False
        if page.publish_date and page.publish_date > self.now and not self.future:
            return False
        return True

    def render_markdown(self, node: Node, body: str) -> None:
        node.content = Markup(markdown.render(body))
        if isinstance(node, Page):
            if MORE in body:
                node.summary = Markup(markdown.render(body.split(MORE, 1)[0]))
            else:
                node.summary = plain_summary(node.content, self.summary_words)

    def load(self) -> None:
        list_meta: dict[tuple[str, ...], tuple[dict, str]] = {}
        files = sorted(CONTENT.rglob("*.md"))
        bundles = {f.parent for f in files if f.name == "index.md"}

        for path in files:
            rel = path.relative_to(CONTENT)
            if path.name == "_index.md":
                list_meta[rel.parent.parts] = read_markdown(path)
                continue
            if any(parent in bundles for parent in path.parents if parent != path.parent) or (
                path.parent in bundles and path.name != "index.md"
            ):
                continue  # extra .md files inside a page bundle are resources, not pages
            parts = rel.parent.parts if path.name == "index.md" else rel.with_suffix("").parts
            meta, body = read_markdown(path)
            slug = urlize(meta.get("slug") or parts[-1])
            url = "/" + "/".join([urlize(p) for p in parts[:-1]] + [slug]) + "/"
            section = parts[0] if len(parts) > 1 else ""
            page = Page(url, meta, path, section)
            if not self.visible(page):
                continue
            page.permalink = self.permalink(url)
            if path.name == "index.md":
                page.bundle_dir = path.parent
            self.render_markdown(page, body)
            self.pages.append(page)

        self.pages.sort(key=lambda p: p.sort_key, reverse=True)

        # home
        meta, body = list_meta.get((), ({}, ""))
        self.home = Node("/", meta)
        self.home.permalink = self.permalink("/")
        self.render_markdown(self.home, body)

        # sections: every top-level content dir that isn't a taxonomy
        names = {p.section_name for p in self.pages if p.section_name}
        names |= {k[0] for k in list_meta if len(k) == 1 and k[0] not in TAXONOMIES}
        for name in sorted(names):
            meta, body = list_meta.get((name,), ({"title": name.title()}, ""))
            if meta.get("draft") and not self.drafts:
                continue
            section = Node(f"/{urlize(name)}/", meta)
            section.name = name
            section.permalink = self.permalink(section.url)
            section.pages = [p for p in self.pages if p.section_name == name]
            self.render_markdown(section, body)
            self.sections[name] = section
        for page in self.pages:
            page.section = self.sections.get(page.section_name)

        # taxonomies
        for tax, default_title in TAXONOMIES.items():
            meta, body = list_meta.get((tax,), ({"title": default_title}, ""))
            taxonomy = Node(f"/{tax}/", meta)
            taxonomy.name = tax
            taxonomy.permalink = self.permalink(taxonomy.url)
            self.render_markdown(taxonomy, body)
            terms: dict[str, Node] = {}
            for page in self.pages:
                for term_name in page.taxonomy_names[tax]:
                    slug = urlize(term_name)
                    if slug not in terms:
                        term_meta, term_body = list_meta.get((tax, slug), ({"title": term_name}, ""))
                        term = Node(f"/{tax}/{slug}/", term_meta)
                        term.name = term_name
                        term.taxonomy = taxonomy
                        term.permalink = self.permalink(term.url)
                        term.pages = []
                        self.render_markdown(term, term_body)
                        terms[slug] = term
                    if page not in terms[slug].pages:
                        terms[slug].pages.append(page)
                        getattr(page, tax).append(terms[slug])
            taxonomy.terms = sorted(terms.values(), key=lambda t: t.name.lower())
            self.taxonomies[tax] = taxonomy

    # ---- writing

    def write(self, url: str, text: str) -> None:
        target = self.out / url.lstrip("/")
        if url.endswith("/"):
            target = target / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def pick(self, *names: str) -> str:
        for name in names:
            if name and (TEMPLATES / name).is_file():
                return name
        raise SystemExit(f"No template found among: {', '.join(n for n in names if n)}")

    def render(self, template: str, url: str, lastmod: dt.datetime | None = None, **ctx: Any) -> None:
        context = {
            "site": self.config,
            "sections": self.sections,
            "taxonomies": self.taxonomies,
            "pages": self.pages,
            "home": self.home,
            "now": self.now,
            "dev": self.dev,
            "url": url,
            **ctx,
        }
        self.write(url, self.env.get_template(template).render(context))
        if url.endswith("/"):
            self.rendered_urls.append((url, lastmod))

    def build(self) -> None:
        if self.out.resolve() == ROOT or ROOT not in self.out.resolve().parents:
            raise SystemExit(f"Refusing to clean output dir outside the project: {self.out}")
        shutil.rmtree(self.out, ignore_errors=True)
        self.out.mkdir(parents=True)
        if STATIC.is_dir():
            shutil.copytree(STATIC, self.out, dirs_exist_ok=True)

        self.load()

        recent = self.pages[: int(self.config.get("home_recent", 5))]
        self.render("home.html", "/", page=self.home, recent=recent)

        for name, section in self.sections.items():
            template = self.pick(section.params.get("template"), f"section/{name}.html", "section.html")
            self.render(template, section.url, section=section, page=section)

        for page in self.pages:
            template = self.pick(page.params.get("template"), f"page/{page.section_name}.html", "page.html")
            self.render(template, page.url, page.lastmod, page=page, section=page.section)
            if page.bundle_dir:
                for resource in page.bundle_dir.rglob("*"):
                    if resource.is_file() and resource.suffix != ".md":
                        dest = self.out / page.url.lstrip("/") / resource.relative_to(page.bundle_dir)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(resource, dest)

        for taxonomy in self.taxonomies.values():
            if not taxonomy.terms:
                continue
            self.render("taxonomy.html", taxonomy.url, taxonomy=taxonomy, page=taxonomy)
            for term in taxonomy.terms:
                self.render("term.html", term.url, term=term, taxonomy=taxonomy, page=term)

        if (TEMPLATES / "404.html").is_file():
            self.render("404.html", "/404.html", page=Node("/404.html", {"title": "Not found"}))
        self.render("feed.xml", "/index.xml", feed_pages=self.pages[:20])
        self.render("sitemap.xml", "/sitemap.xml", entries=self.rendered_urls)
        self.write("/robots.txt", f"User-agent: *\nAllow: /\nSitemap: {self.permalink('/sitemap.xml')}\n")
        if self.dev:
            self.write("/__reload", str(time.time_ns()))


def build(out: Path, drafts: bool = False, future: bool = False, dev: bool = False) -> Site:
    started = time.perf_counter()
    site = Site(out, drafts=drafts, future=future, dev=dev)
    site.build()
    elapsed = (time.perf_counter() - started) * 1000
    print(f"Built {len(site.pages)} pages, {len(site.sections)} sections in {elapsed:.0f} ms -> {out.relative_to(ROOT)}/", flush=True)
    return site


# --------------------------------------------------------------------------- dev server


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        if "/__reload" not in self.path:
            super().log_message(format, *args)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def snapshot() -> tuple[int, float]:
    files = [CONFIG] + [f for d in WATCH[:-1] if d.is_dir() for f in d.rglob("*") if f.is_file()]
    return len(files), max((f.stat().st_mtime for f in files if f.exists()), default=0.0)


def serve(out: Path, host: str, port: int) -> None:
    build(out, drafts=True, future=True, dev=True)
    server = ThreadingHTTPServer((host, port), partial(QuietHandler, directory=str(out)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Serving on http://{host}:{port}  (drafts + future pages, live reload; Ctrl+C to stop)", flush=True)
    last = snapshot()
    try:
        while True:
            time.sleep(0.4)
            current = snapshot()
            if current != last:
                last = current
                try:
                    build(out, drafts=True, future=True, dev=True)
                except (Exception, SystemExit):  # keep serving on template/content errors
                    traceback.print_exc()
    except KeyboardInterrupt:
        server.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=["build", "serve"], default="build")
    parser.add_argument("--out", type=Path, default=ROOT / "public", help="output directory (default: public/)")
    parser.add_argument("--drafts", action="store_true", help="include draft pages")
    parser.add_argument("--future", action="store_true", help="include pages with a future publishDate")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    out = args.out.resolve()
    if args.command == "serve":
        serve(out, args.host, args.port)
    else:
        build(out, drafts=args.drafts, future=args.future)


if __name__ == "__main__":
    sys.exit(main())
