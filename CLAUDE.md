# CLAUDE.md

Personal website of Javier de la Rúa Martínez: **bio, portfolio (research, talks, projects) and blog**. It is live at https://javierdlrm.site.

The site is built by a **small custom static site generator** (`build.py`, Python + Jinja2) that we own end to end. The goals are full design flexibility, minimal dependencies, and pre-built HTML served by GitHub Pages. There is no runtime server.

## Stack

- **`build.py`** (~440 lines) handles Markdown + YAML front matter → Jinja2 templates → `public/`. It also includes the dev server.
- Dependencies (see `pyproject.toml`, locked in `uv.lock`): `jinja2`, `markdown-it-py`, `mdit-py-plugins` (footnotes, task lists, heading anchors), `pyyaml`. Keep this list short. Ask before adding a dependency.
- **uv** manages Python and the dependencies. Python ≥ 3.11.
- Plain hand-written CSS: `static/css/style.css`. There is no Node, Tailwind or other build step for CSS.
- **Hosting:** GitHub Pages. Custom domain `javierdlrm.site`, configured in the repo's Pages settings.

## Commands

```bash
uv sync                          # install deps into .venv
uv run build.py                  # production build -> public/ (drafts and future pages excluded)
uv run build.py serve            # dev server on http://127.0.0.1:8000 with drafts, future pages and live reload
uv run build.py serve --port 8765
uv run build.py --drafts --future   # production build including drafts and future pages
```

`serve` rebuilds when anything in `content/`, `templates/`, `static/` or `site.yaml` changes, and reloads the browser. It does **not** watch `build.py` itself, so restart it after editing the generator.

There are no tests. To verify a change:

1. Run `uv run build.py`. It must finish with no traceback.
2. Check the result in `serve`.
3. After any change to URL generation, compare `public/sitemap.xml` against the live https://javierdlrm.site/sitemap.xml. Existing URLs must not change.

## Deployment (important)

Every **push to `main` deploys to production** through `.github/workflows/deploy.yml`:

1. `uv sync --locked`
2. `uv run build.py`
3. Upload `public/`
4. `deploy-pages`

- **Never push without the user's explicit request.** Committing locally is fine when asked.
- Run a local build before proposing a push. If you change dependencies, run `uv lock` and commit `uv.lock`, or CI's `--locked` check fails.

## Repository layout

```
build.py           # the generator + dev server (single file)
site.yaml          # site config: title, author, base_url, description, avatar, menu, social → `site` in templates
content/           # Markdown content (see "Content model")
templates/         # Jinja2 templates (see "Templates")
static/            # copied verbatim to the output root (css/, img/, …)
public/            # build output (gitignored)
```

To publish a file (an image or a PDF), put it in `static/`. The repo holds only what the site needs. Source files that aren't published (the original high-res photo, the CV PDF) were removed. Recover them from git history if needed: `git show 7893582:assets/pdf/cv-english.pdf > cv.pdf`.

Keep the output lean. Resize images before committing them (the avatar is 320 px) and compress PNGs losslessly. The only JavaScript on the site is the inline theme switch in `base.html` (plus the dev-only reload script).

## Content model (how files map to URLs)

| Source | URL | Template |
|---|---|---|
| `content/_index.md` | `/` | `home.html` (bio + latest entries) |
| `content/<section>/_index.md` | `/<section>/` | `section/<section>.html` → `section.html` |
| `content/<section>/<name>.md` | `/<section>/<name>/` | front matter `template:` → `page/<section>.html` → `page.html` |
| `content/<section>/<name>/index.md` | `/<section>/<name>/` | same; a **page bundle**: sibling files (images) are copied next to it |
| `content/<name>.md` | `/<name>/` | standalone page (e.g. an About page) |
| tags / categories in front matter | `/tags/`, `/tags/<term>/` | `taxonomy.html`, `term.html` |
| `content/tags/_index.md`, `content/categories/_index.md` | | title/intro for the taxonomy page |

- URL segments use `urlize()`. It is **Hugo-compatible** (lowercase, whitespace → `-`, keeps `+ . ~ _ -`) because the site used to be Hugo. Don't change it: that would break existing links. Front matter `slug:` overrides the last segment.
- A section `_index.md` with `draft: true` hides the whole section listing.
- Visibility: a page is skipped if `draft: true`, or if its `publishDate` (falling back to `date`) is in the future. `serve` shows both. A scheduled post only appears at the next build after its date, because nothing rebuilds automatically.
- Lists are sorted by `date`, newest first. A page whose `date` is in the future gets an "Upcoming" badge (used for talks announced in advance).
- Summary: the `description` front matter, else the content before `<!--more-->`, else the first `summary_words` words.
- Markdown: CommonMark + tables, strikethrough, footnotes, task lists, smart quotes, heading `id`s (h1–h3). Raw HTML is allowed. There is no syntax highlighting yet (Pygments would be the natural addition).

## Templates

- `base.html`: page shell (head, header/nav from `site.menu`, theme button, footer from `site.social`, dev-only live-reload script). Blocks: `title`, `description`, `head`, `main`.
- `macros.html`: `page_list(pages, show_section, show_summary, show_covers)`, `page_meta(page)`, `tag_list(terms)`.
- `home.html`, `section.html`, `page.html`, `taxonomy.html`, `term.html`, `404.html`, `feed.xml` (RSS at `/index.xml`), `sitemap.xml`.
- To give a section its own look, create `templates/section/<name>.html` or `templates/page/<name>.html`. They are picked up automatically. For a single page, set `template: something.html` in its front matter.

Template context:

- **Always available (globals):** `site`, `now`, `asset(path)`. `asset()` returns a cache-busted URL for a file in `static/`.
- **Render context:** `url` (path of the page being rendered), `pages` (all visible pages), `sections`, `taxonomies`, `home`, `dev`, plus the page-specific objects: `page`, `section`, `taxonomy`, `term`, `recent`.
- Imported macros only see globals. Pass anything else to them as arguments, or import `with context`.

Page fields: `title`, `date`, `publish_date`, `lastmod`, `draft`, `url`, `permalink`, `content` (HTML, already safe), `summary`, `description`, `section`, `tags`/`categories` (term objects with `.name`, `.url`, `.pages`), `params` (raw front matter). **Any other front matter key is available directly**, e.g. `page.download_link`.

Filters: `datefmt` (`"long"` → "June 9, 2024", `"short"` → "Jun 2024", or any strftime format), `rfc822`.

## Design

- All styling is in `static/css/style.css`. Design tokens are CSS custom properties at the top. Three themes: light, dark, sepia. The site follows `prefers-color-scheme` until the visitor uses the header button, which sets `data-theme` on `<html>` and saves it in `localStorage`. Light and dark values sit together in `light-dark()`; sepia overrides the same tokens. Use tokens, never hard-coded colours, so every theme works.
- Classes in use: `.site-header`, `.theme-toggle`, `.site-footer`, `.page-header`, `.kicker`, `.label`, `.meta`, `.badge`, `.entries` (list rows), `.cover` (book thumbnail in a list row), `.tags`, `.prose` (wraps rendered Markdown).
- Link icons are pure CSS: links starting with `http` get ↗; `.download` links (from `download_link`) and links to `.pdf` files get ↓. Footer links get none. Inside page content, links in sentences and lists get no icon; only label lines do (`**Event:** [link](…) | …` or `[link](…) | **Date:** …`). Write links to our own pages as `/path/`, not with the full domain, so they don't get ↗.
- Keep it dependency-free: no CSS frameworks or JS libraries unless the user asks. A system font stack is used. If you add web fonts, self-host them in `static/fonts/`.

## Front matter by section

All content uses **YAML** front matter (`---`). TOML (`+++`) is rejected. **Filenames:** `YYYY-MM-DD-short-slug.md`, or a bundle directory `YYYY-MM-DD-slug/index.md` with its images next to it. **Taxonomies:** `tags` and `categories`, as lowercase hyphenated terms. `keywords` is free-form metadata and is not used by the templates.

### Research (`content/research/`)

Profile links under the section title (ORCID, Google Scholar) come from `links:` in `_index.md`, a list of `{ name, url }`. Any section's `_index.md` can use it.

```yaml
---
title: The Hopsworks Feature Store for Machine Learning
date: 2024-06-09 00:00:00          # publication date
download_link: https://dl.acm.org/doi/...   # shows a "Download" link in the page meta
tags: [feature-store, ml-systems]
categories: [ml-systems, data-management-systems]
draft: false
---

[Venue - Track](https://venue-url) | **Date:** Wednesday, June 12th 2024

### Abstract
...
```

### Activities (`content/activities/`): talks, webinars, meetups

```yaml
---
title: 'Talk title'
publishDate: 2024-11-07 00:00:00   # when it appears on the site (can precede the event)
date: 2024-11-08T10:55:00-05:00    # the actual event date/time: used for sorting and display
tags: [hopsworks, python]
category: event                    # singular alias of `categories` (event | webinar), still supported
draft: false
---

**Event:** [PyData NYC](https://...) | **Date:** Friday, November 8th 2024

**Talk:** [Link](https://...)

# Abstract
...
```

### Projects (`content/projects/`)

Filenames have no date prefix (`garmin-companion.md`).

```yaml
---
title: Model Monitoring Framework
date: 2020-03-10 00:00:00          # when the project started: used for sorting and display
repo_link: https://github.com/javierdlrm/model-monitoring   # shows a "Code" link in the page meta
description: One-liner shown in the project list
tags: [model-monitoring, spark]
draft: false
---
```

### Writings / blog (`content/writings/`)

```yaml
---
title: Post Title
date: 2023-06-13 08:00:00
tags: [productivity]
categories: [thought]
description: Optional one-liner for lists and the meta description
draft: true            # start as draft; flip to false to publish
---
```

### Readings (`content/readings/`)

On the Readings page, entries in the `book` category show their cover instead of the date (a blank cover if `cover` is missing). Other entries keep the date. Covers go in `static/img/books/`, about 180 px wide.

```yaml
---
title: Thinking, Fast and Slow
date: 2021-06-10 08:00:00
goodreads_link: "https://www.goodreads.com/book/show/..."   # shows a "Goodreads" link
cover: /img/books/thinking-fast-and-slow.jpg   # thumbnail in the Readings list
tags: [psychology]
categories: [book]
draft: false
---

**Author:** Daniel Kahneman

# Quotes

> *Quote…*
```

### Homepage bio (`content/_index.md`)

The body is the bio. The homepage also lists the `home_recent` latest entries (set in `site.yaml`). Keep the bio factual and in the first person. Check any change to roles, affiliations or degrees with the user.

## Known quirks (don't "fix" silently; mention them to the user)

- `content/activities/2024-04-23-pydata-berlin-bitcoin-function-calling copy.md` has `copy` and a space in its filename. It is published at `…-copy/`.
- Some activity filenames use `YYYY-DD-MM` (`2021-22-06-…`, `2021-26-05-…`).

Renaming content files changes public URLs. Ask before renaming anything already published (`draft: false`). If a rename is wanted, consider a redirect page.

## Working style for this repo

- Keep changes small. Prefer adding a template or a few lines in `build.py` over new dependencies or tooling.
- `build.py` is meant to stay readable in one sitting. Keep new features small and generic (conventions over configuration), and update this file when you add one.
- For new content, ask the user for any facts you don't know (dates, venues, links, abstracts). Never invent them.
- Write in English. Match the existing tone: concise and professional for research and talks, personal and reflective for writings.
