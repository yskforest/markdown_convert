#!/usr/bin/env python3
"""Option A: Lightweight Python (WeasyPrint) + Kroki Markdown to PDF converter.

Combines the minimal custom HTML/CSS Paged Media pipeline (markdown-it-py +
Pygments + WeasyPrint) with a local Kroki server for Mermaid and PlantUML
rendering, keeping the converter image small and free of JRE/Node/Chromium.

Default diagram strategy (`--kroki-format auto`):
- PlantUML -> vector SVG
- Mermaid  -> PNG (exact upstream Chromium layout without SVG post-processing)

Supports per-file mode (default) and merge mode (--mode merge), plus
OKF (Open Knowledge Format) forgiving front matter & [[wiki-link]] handling.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any

import weasyprint
import yaml
from markdown_it import MarkdownIt
from mdit_py_plugins.tasklists import tasklists_plugin
from pygments import highlight as pygments_highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.util import ClassNotFound


FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
H1_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
FENCED_BLOCK_RE = re.compile(r"(^[ \t]*```.*?^[ \t]*```[ \t]*$)", re.MULTILINE | re.DOTALL)
INLINE_CODE_OR_WIKILINK_RE = re.compile(r"(`[^`]+`|\[\[([^\]|]+?)(?:\|([^\]]+?))?\]\])")
HEADING_HTML_RE = re.compile(r"<h([1-6])>(.*?)</h\1>", re.DOTALL)
HTML_TAG_RE = re.compile(r"<[^>]+>")
IMG_SRC_RE = re.compile(r'(<img\b[^>]*\bsrc=")([^"]+)(")', re.IGNORECASE)
IGNORED_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", ".cache"}


def parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def format_date_value(val: Any) -> str:
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d")
    if isinstance(val, date):
        return val.isoformat()
    text = str(val).strip()
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    return m.group(1) if m else text


def wait_for_kroki(kroki_url: str, timeout_sec: int = 60) -> None:
    """Wait until the local Kroki service responds to /health."""
    health_url = f"{kroki_url.rstrip('/')}/health"
    deadline = time.monotonic() + timeout_sec
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=3) as resp:
                if 200 <= resp.status < 300:
                    return
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
        time.sleep(1)
    raise RuntimeError(
        f"Kroki server at {health_url} did not become ready within {timeout_sec}s: {last_err}"
    )


def convert_wikilinks(markdown_text: str) -> str:
    """Replace OKF/Obsidian [[target]] and [[target|label]] outside fenced & inline code."""
    parts = FENCED_BLOCK_RE.split(markdown_text)

    def _replace_inline(match: re.Match[str]) -> str:
        full = match.group(1)
        if full.startswith("`"):
            return full
        target = match.group(2).strip()
        label = (match.group(3) or target).strip()
        return f'<span class="okf-wikilink">{html.escape(label)}</span>'

    for i in range(0, len(parts), 2):
        parts[i] = INLINE_CODE_OR_WIKILINK_RE.sub(_replace_inline, parts[i])
    return "".join(parts)


def build_okf_metadata_html(meta: dict[str, Any]) -> str:
    """Render a compact OKF metadata box when OKF-specific fields are present."""
    okf_keys = {"type", "tags", "sources", "generated", "status", "lifecycle", "verified"}
    if not any(k in meta and meta[k] not in (None, "", []) for k in okf_keys):
        return ""

    rows: list[str] = []
    top_badges: list[str] = []
    if meta.get("type"):
        top_badges.append(f'<span class="okf-badge okf-badge-type">type: {html.escape(str(meta["type"]))}</span>')
    for extra_key in ("status", "lifecycle", "verified"):
        if meta.get(extra_key) not in (None, ""):
            top_badges.append(
                f'<span class="okf-badge">{html.escape(extra_key)}: {html.escape(str(meta[extra_key]))}</span>'
            )
    if top_badges:
        rows.append(f'<div class="okf-row"><span class="okf-label">OKF:</span>{"".join(top_badges)}</div>')

    if meta.get("description"):
        rows.append(
            f'<div class="okf-row"><span class="okf-label">概要:</span>{html.escape(str(meta["description"]))}</div>'
        )

    tags = meta.get("tags")
    if isinstance(tags, list) and tags:
        tag_html = "".join(f'<span class="okf-badge">#{html.escape(str(t))}</span>' for t in tags)
        rows.append(f'<div class="okf-row"><span class="okf-label">Tags:</span>{tag_html}</div>')

    generated = meta.get("generated")
    if isinstance(generated, dict) and generated:
        gen_parts = [f"{k}: {v}" for k, v in generated.items() if v not in (None, "")]
        if gen_parts:
            rows.append(
                f'<div class="okf-row"><span class="okf-label">Generated:</span>'
                f'{html.escape(" / ".join(gen_parts))}</div>'
            )

    sources = meta.get("sources")
    if isinstance(sources, list) and sources:
        src_str = ", ".join(str(s) for s in sources)
        rows.append(f'<div class="okf-row"><span class="okf-label">Sources:</span>{html.escape(src_str)}</div>')

    if not rows:
        return ""
    return '<div class="okf-meta-box">\n' + "\n".join(rows) + "\n</div>\n"


def inject_after_first_h1(body: str, snippet_html: str) -> str:
    if not snippet_html:
        return body
    m = H1_RE.search(body)
    if m:
        pos = m.end()
        return body[:pos] + "\n\n" + snippet_html + "\n" + body[pos:].lstrip("\n")
    return snippet_html + "\n" + body


def extract_metadata(md_path: Path, raw_text: str) -> tuple[dict[str, Any], str]:
    """Extract YAML Front Matter (standard + OKF) forgivingly and normalize Markdown."""
    meta: dict[str, Any] = {}
    body = raw_text

    m = FRONT_MATTER_RE.match(raw_text)
    if m:
        try:
            parsed = yaml.safe_load(m.group(1))
            if isinstance(parsed, dict):
                meta = parsed
        except yaml.YAMLError as exc:
            print(f"[WARN] Failed to parse front matter in {md_path.name}: {exc}", file=sys.stderr)
        body = raw_text[m.end():]

    if not meta.get("title"):
        h1_match = H1_RE.search(body)
        meta["title"] = h1_match.group(1).strip() if h1_match else md_path.stem

    if not meta.get("subtitle") and meta.get("description"):
        meta["subtitle"] = str(meta["description"])

    generated = meta.get("generated")
    if isinstance(generated, dict):
        if not meta.get("author") and generated.get("by"):
            meta["author"] = str(generated["by"])
        if not meta.get("date") and generated.get("at"):
            meta["date"] = format_date_value(generated["at"])
    elif meta.get("date"):
        meta["date"] = format_date_value(meta["date"])

    body = convert_wikilinks(body)
    okf_box = build_okf_metadata_html(meta)
    if okf_box:
        body = inject_after_first_h1(body, okf_box)

    return meta, body


def render_via_kroki(
    diagram_type: str,
    source: str,
    out_fmt: str,
    kroki_url: str,
    work_dir: Path,
    idx: int,
) -> Path:
    """Render Mermaid or PlantUML diagram via local Kroki HTTP POST API."""
    if diagram_type == "plantuml":
        stripped = source.strip()
        if not stripped.startswith("@start"):
            source = f"@startuml\n{source}\n@enduml\n"

    endpoint = f"{kroki_url.rstrip('/')}/{diagram_type}/{out_fmt}"
    payload = json.dumps({"diagram_source": source}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            content = resp.read()
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", "replace")
        raise RuntimeError(
            f"Kroki {diagram_type}/{out_fmt} failed (HTTP {exc.code}) on diagram #{idx}: {err_body}"
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Kroki request error ({endpoint}): {exc}") from exc

    out_file = work_dir / f"{diagram_type}_{idx}.{out_fmt}"
    out_file.write_bytes(content)
    return out_file


def build_markdown_renderer(
    work_dir: Path,
    kroki_url: str,
    kroki_format: str,
    diagram_counter: list[int],
) -> MarkdownIt:
    """Create markdown-it-py instance with Pygments + Kroki rendering hooks."""
    formatter = HtmlFormatter(cssclass="highlight")

    def _diagram_fmt(diagram_type: str) -> str:
        if kroki_format == "auto":
            return "png" if diagram_type == "mermaid" else "svg"
        return kroki_format

    def _highlight(code: str, lang: str, _attrs: str) -> str:
        norm_lang = (lang or "").strip().lower()
        if norm_lang == "mermaid":
            diagram_counter[0] += 1
            fmt = _diagram_fmt("mermaid")
            img_path = render_via_kroki("mermaid", code, fmt, kroki_url, work_dir, diagram_counter[0])
            return f'<figure class="diagram-block"><img src="{img_path.as_uri()}" alt="Mermaid diagram"></figure>\n'

        if norm_lang in {"plantuml", "puml"}:
            diagram_counter[0] += 1
            fmt = _diagram_fmt("plantuml")
            img_path = render_via_kroki("plantuml", code, fmt, kroki_url, work_dir, diagram_counter[0])
            return f'<figure class="diagram-block"><img src="{img_path.as_uri()}" alt="PlantUML diagram"></figure>\n'

        try:
            lexer = get_lexer_by_name(norm_lang) if norm_lang else TextLexer()
        except ClassNotFound:
            lexer = TextLexer()
        return pygments_highlight(code, lexer, formatter)

    return (
        MarkdownIt("gfm-like", {"html": True, "linkify": False, "typographer": False, "highlight": _highlight})
        .use(tasklists_plugin, enabled=False)
        .enable("strikethrough")
        .enable("table")
    )


def resolve_relative_images(html_text: str, md_dir: Path) -> str:
    """Resolve relative <img src="..."> paths against the source Markdown directory."""
    def _repl(match: re.Match[str]) -> str:
        prefix, src, suffix = match.group(1), match.group(2), match.group(3)
        if src.startswith(("http://", "https://", "file://", "data:")):
            return match.group(0)
        resolved = (md_dir / src).resolve()
        if resolved.is_file():
            return f"{prefix}{resolved.as_uri()}{suffix}"
        return match.group(0)

    return IMG_SRC_RE.sub(_repl, html_text)


def extract_toc_and_add_ids(
    html_text: str,
    doc_idx: int,
    max_level: int,
) -> tuple[str, list[tuple[int, str, str]]]:
    """Assign unique IDs to headings and collect (level, id, plain_text) entries."""
    toc_entries: list[tuple[int, str, str]] = []
    heading_seq = 0

    def _repl(match: re.Match[str]) -> str:
        nonlocal heading_seq
        level = int(match.group(1))
        inner_html = match.group(2)
        heading_seq += 1
        hid = f"sec-{doc_idx}-{heading_seq}"
        plain = html.unescape(HTML_TAG_RE.sub("", inner_html)).strip()
        if level <= max_level and plain:
            toc_entries.append((level, hid, plain))
        return f'<h{level} id="{hid}">{inner_html}</h{level}>'

    updated = HEADING_HTML_RE.sub(_repl, html_text)
    return updated, toc_entries


def build_cover_html(title: str, subtitle: str, author: str, doc_date: str) -> str:
    author_html = f'<div class="cover-author">{html.escape(author)}</div>' if author else ""
    subtitle_html = f'<p class="cover-subtitle">{html.escape(subtitle)}</p>' if subtitle else ""
    return (
        '<section class="doc-cover">\n'
        '  <div class="cover-spacer"></div>\n'
        '  <div class="cover-center">\n'
        f'    <h1 class="cover-title">{html.escape(title)}</h1>\n'
        f'    {subtitle_html}\n'
        '  </div>\n'
        '  <div class="cover-spacer"></div>\n'
        '  <div class="cover-footer">\n'
        f'    {author_html}\n'
        f'    <div class="cover-date">Generated: {html.escape(doc_date)}</div>\n'
        '  </div>\n'
        '</section>\n'
    )


def build_toc_html(toc_entries: list[tuple[int, str, str]]) -> str:
    if not toc_entries:
        return ""
    items = [
        f'<li class="toc-item toc-level-{level}">'
        f'<a class="toc-link" href="#{hid}">{html.escape(text)}</a>'
        f"</li>"
        for level, hid, text in toc_entries
    ]
    return (
        '<section class="doc-toc">\n'
        '  <h1 class="toc-heading">目次</h1>\n'
        '  <ul class="toc-list">\n'
        + "\n".join(items)
        + "\n  </ul>\n</section>\n"
    )


def build_pdf(
    md_files: list[Path],
    output_pdf: Path,
    kroki_url: str,
    kroki_format: str,
    include_cover: bool,
    include_toc: bool,
    toc_level: int,
    override_title: str | None = None,
) -> float:
    start = time.monotonic()

    with tempfile.TemporaryDirectory(prefix="opta_pdf_") as tmp:
        work_dir = Path(tmp)
        diagram_counter = [0]
        md_renderer = build_markdown_renderer(work_dir, kroki_url, kroki_format, diagram_counter)

        primary_meta: dict[str, Any] = {}
        all_toc_entries: list[tuple[int, str, str]] = []
        article_blocks: list[str] = []

        for idx, md_path in enumerate(md_files):
            raw_text = md_path.read_text(encoding="utf-8")
            meta, body = extract_metadata(md_path, raw_text)
            if idx == 0:
                primary_meta = meta

            rendered_html = md_renderer.render(body)
            rendered_html = resolve_relative_images(rendered_html, md_path.parent)
            rendered_html, toc_entries = extract_toc_and_add_ids(rendered_html, idx, toc_level)
            all_toc_entries.extend(toc_entries)
            article_blocks.append(f'<article class="doc-body">\n{rendered_html}\n</article>')

        title = override_title or str(primary_meta.get("title") or md_files[0].stem)
        subtitle_parts: list[str] = []
        if primary_meta.get("type"):
            subtitle_parts.append(f"[{primary_meta['type']}]")
        if primary_meta.get("subtitle"):
            subtitle_parts.append(str(primary_meta["subtitle"]))

        meta_line_items: list[str] = []
        if primary_meta.get("version"):
            meta_line_items.append(f"Version {primary_meta['version']}")
        doc_date = format_date_value(primary_meta.get("date") or datetime.now().strftime("%Y-%m-%d"))
        meta_line_items.append(doc_date)
        if meta_line_items:
            subtitle_parts.append(" | ".join(meta_line_items))
        subtitle = " — ".join(subtitle_parts)

        author = str(primary_meta.get("author") or "")
        copyright_text = f"Generated: {doc_date}"

        cover_html = build_cover_html(title, subtitle, author, doc_date) if include_cover else ""
        toc_html = build_toc_html(all_toc_entries) if include_toc else ""

        pygments_css = HtmlFormatter(style="default", cssclass="highlight").get_style_defs(".highlight")
        base_css = Path("/app/styles/pdf.css").read_text(encoding="utf-8")

        full_html = (
            "<!DOCTYPE html>\n"
            '<html lang="ja">\n'
            "<head>\n"
            '  <meta charset="UTF-8">\n'
            f"  <title>{html.escape(title)}</title>\n"
            f"  <style>\n{base_css}\n{pygments_css}\n  </style>\n"
            "</head>\n"
            f'<body data-copyright="{html.escape(copyright_text)}">\n'
            f"{cover_html}"
            f"{toc_html}"
            + "\n".join(article_blocks)
            + "\n</body>\n</html>\n"
        )

        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        weasyprint.HTML(string=full_html, base_url=work_dir.as_uri() + "/").write_pdf(str(output_pdf))
        output_pdf.chmod(0o644)

    return time.monotonic() - start


def collect_markdown_files(input_dir: Path, explicit_files: list[str]) -> list[Path]:
    if explicit_files:
        resolved: list[Path] = []
        for item in explicit_files:
            p = Path(item)
            if not p.is_absolute():
                p = input_dir / p
            if not p.is_file():
                raise FileNotFoundError(f"Input Markdown file not found: {p}")
            resolved.append(p)
        return resolved

    files = sorted(
        p for p in input_dir.rglob("*.md")
        if p.is_file() and not any(part in IGNORED_DIRS for part in p.relative_to(input_dir).parts[:-1])
    )
    if not files:
        raise FileNotFoundError(f"No Markdown (*.md) files found under {input_dir}")
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="Option A: Lightweight Python (WeasyPrint) + Kroki PDF converter")
    parser.add_argument("files", nargs="*", help="Optional Markdown file paths relative to input dir")
    parser.add_argument("--input-dir", default=os.environ.get("INPUT_DIR", "/input"))
    parser.add_argument("--output-dir", default=os.environ.get("OUTPUT_DIR", "/output"))
    parser.add_argument("--mode", choices=["per-file", "merge"], default=os.environ.get("CONVERT_MODE", "per-file"))
    parser.add_argument("--merged-name", default=os.environ.get("MERGED_NAME", "combined.pdf"))
    parser.add_argument("--title", default=os.environ.get("DOC_TITLE"))
    parser.add_argument("--kroki-url", default=os.environ.get("KROKI_URL", "http://kroki:8000"))
    parser.add_argument("--kroki-format", choices=["auto", "svg", "png"], default=os.environ.get("KROKI_FORMAT", "auto"))
    parser.add_argument("--no-cover", action="store_true")
    parser.add_argument("--no-toc", action="store_true")
    parser.add_argument("--toc-level", type=int, default=int(os.environ.get("TOC_LEVEL", "3")))
    parser.add_argument("--continue-on-error", action="store_true")
    args = parser.parse_args()

    include_cover = False if args.no_cover else parse_bool(os.environ.get("INCLUDE_COVER"), True)
    include_toc = False if args.no_toc else parse_bool(os.environ.get("INCLUDE_TOC"), True)
    continue_on_error = args.continue_on_error or parse_bool(os.environ.get("CONTINUE_ON_ERROR"), False)

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)

    try:
        md_files = collect_markdown_files(input_dir, args.files)
        print(f"[INFO] Waiting for Kroki at {args.kroki_url} ...")
        wait_for_kroki(args.kroki_url)
        print(f"[INFO] Option A ready. Mode={args.mode}, Format={args.kroki_format}, Files={len(md_files)}")

        total_start = time.monotonic()
        failures: list[tuple[str, str]] = []
        if args.mode == "per-file":
            for md_path in md_files:
                rel = md_path.relative_to(input_dir)
                out_pdf = (output_dir / rel).with_suffix(".pdf")
                try:
                    elapsed = build_pdf(
                        md_files=[md_path],
                        output_pdf=out_pdf,
                        kroki_url=args.kroki_url,
                        kroki_format=args.kroki_format,
                        include_cover=include_cover,
                        include_toc=include_toc,
                        toc_level=args.toc_level,
                        override_title=args.title,
                    )
                    size_kb = out_pdf.stat().st_size / 1024
                    print(f"[OK] {rel} -> {out_pdf.relative_to(output_dir)} ({size_kb:.1f} KB, {elapsed:.2f}s)")
                except Exception as exc:
                    if not continue_on_error:
                        raise
                    failures.append((str(rel), str(exc)))
                    print(f"[WARN] Skipped {rel}: {exc}", file=sys.stderr)
        else:
            out_pdf = output_dir / args.merged_name
            elapsed = build_pdf(
                md_files=md_files,
                output_pdf=out_pdf,
                kroki_url=args.kroki_url,
                kroki_format=args.kroki_format,
                include_cover=include_cover,
                include_toc=include_toc,
                toc_level=args.toc_level,
                override_title=args.title or "Combined Documentation",
            )
            size_kb = out_pdf.stat().st_size / 1024
            print(f"[OK] {len(md_files)} files -> {out_pdf.name} ({size_kb:.1f} KB, {elapsed:.2f}s)")

        if failures:
            print(f"[DONE] Completed with {len(failures)} skipped file(s) in {time.monotonic() - total_start:.2f}s", file=sys.stderr)
            return 1 if len(failures) == len(md_files) else 0

        print(f"[DONE] All conversions finished in {time.monotonic() - total_start:.2f}s")
        return 0
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
