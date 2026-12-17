#!/usr/bin/env python3
"""Option B: Material for MkDocs + mkdocs-to-pdf + Kroki PDF converter.

Default behavior converts each Markdown file into its own PDF (<stem>.pdf).
Also supports `--mode merge` (or CONVERT_MODE=merge) for future multi-file
concatenation into a single PDF.

Supports OKF (Open Knowledge Format) Markdown files with forgiving consumption:
- YAML Front Matter fields: type, title, description, tags, generated (at/by),
  sources, status/lifecycle, plus arbitrary unknown fields.
- Wiki-links (`[[target]]`, `[[target|label]]`) outside code blocks.
- Forgiving handling of unresolved relative cross-links.
"""

from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml


FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
H1_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
PUML_FENCE_RE = re.compile(r"^([ \t]*```)puml\b", re.MULTILINE)
MERMAID_FENCE_RE = re.compile(r"^([ \t]*```mermaid[ \t]*\n)(.*?)(^[ \t]*```)", re.MULTILINE | re.DOTALL)
FENCED_BLOCK_RE = re.compile(r"(^[ \t]*```.*?^[ \t]*```[ \t]*$)", re.MULTILINE | re.DOTALL)
INLINE_CODE_OR_WIKILINK_RE = re.compile(r"(`[^`]+`|\[\[([^\]|]+?)(?:\|([^\]]+?))?\]\])")
IGNORED_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", ".cache"}
ASSET_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp"}

MERMAID_SVG_INIT = (
    '%%{init: {"htmlLabels": false, '
    '"flowchart": {"htmlLabels": false}, '
    '"class": {"htmlLabels": false}, '
    '"state": {"htmlLabels": false}, '
    '"er": {"htmlLabels": false}}}%%\n'
)


def parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def format_date_value(val: Any) -> str:
    """Normalize YAML date/datetime/ISO strings into a readable YYYY-MM-DD string."""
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

    for i in range(0, len(parts), 2):  # Even indices are outside fenced code blocks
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
        rows.append(
            f'<div class="okf-row"><span class="okf-label">Sources:</span>{html.escape(src_str)}</div>'
        )

    if not rows:
        return ""
    return '<div class="okf-meta-box">\n' + "\n".join(rows) + "\n</div>\n"


def inject_after_first_h1(body: str, snippet_html: str) -> str:
    """Insert an HTML snippet right after the first H1 heading, or at top if none."""
    if not snippet_html:
        return body
    m = H1_RE.search(body)
    if m:
        pos = m.end()
        return body[:pos] + "\n\n" + snippet_html + "\n" + body[pos:].lstrip("\n")
    return snippet_html + "\n" + body


def inject_mermaid_svg_init(markdown_text: str) -> str:
    """Disable Mermaid htmlLabels so Kroki emits pure SVG <text> without <foreignObject>."""
    def _repl(match: re.Match[str]) -> str:
        header, content, footer = match.group(1), match.group(2), match.group(3)
        if "htmlLabels" in content or content.lstrip().startswith("%%{init:"):
            return match.group(0)
        return f"{header}{MERMAID_SVG_INIT}{content}{footer}"

    return MERMAID_FENCE_RE.sub(_repl, markdown_text)


def extract_metadata(md_path: Path, raw_text: str, svg_mermaid: bool = True) -> tuple[dict[str, Any], str]:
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
            # OKF Forgiving Consumer: warn and continue without aborting
            print(f"[WARN] Failed to parse front matter in {md_path.name}: {exc}", file=sys.stderr)
        body = raw_text[m.end():]

    if not meta.get("title"):
        h1_match = H1_RE.search(body)
        meta["title"] = h1_match.group(1).strip() if h1_match else md_path.stem

    # Map OKF fields to standard cover fields if not explicitly provided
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

    # Normalize ```puml fence alias to ```plantuml for mkdocs-kroki-plugin
    body = PUML_FENCE_RE.sub(r"\1plantuml", body)
    # Convert Mermaid htmlLabels to pure SVG <text> when rendering as SVG
    if svg_mermaid:
        body = inject_mermaid_svg_init(body)
    # Convert OKF/Obsidian [[wiki-links]] safely outside code blocks
    body = convert_wikilinks(body)
    # Inject compact OKF metadata summary block when OKF front matter fields exist
    okf_box = build_okf_metadata_html(meta)
    if okf_box:
        body = inject_after_first_h1(body, okf_box)

    return meta, body


def copy_non_markdown_assets(src_dir: Path, dst_dir: Path) -> None:
    """Copy image assets only (skipping .git/code files) to keep CI repository builds fast."""
    for item in src_dir.rglob("*"):
        if not item.is_file():
            continue
        rel = item.relative_to(src_dir)
        if any(part in IGNORED_DIRS for part in rel.parts[:-1]):
            continue
        if item.suffix.lower() in ASSET_EXTENSIONS:
            target = dst_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)


def build_mkdocs_config(
    site_name: str,
    subtitle: str,
    author: str,
    copyright_text: str,
    nav_entries: list[dict[str, str]],
    kroki_url: str,
    include_cover: bool,
    include_toc: bool,
    toc_level: int,
    kroki_file_type: str,
) -> dict[str, Any]:
    """Construct mkdocs.yml dictionary for Material + Kroki + mkdocs-to-pdf."""
    to_pdf_cfg: dict[str, Any] = {
        "author": author,
        "copyright": copyright_text,
        "cover": include_cover,
        "cover_title": site_name,
        "cover_subtitle": subtitle,
        "toc_title": "目次",
        "toc_level": toc_level if include_toc else 0,
        "ordered_chapter_level": 0,
        "custom_template_path": "/app/styles",
        "output_path": "pdf/document.pdf",
        "enabled_if_env": "ENABLE_PDF_EXPORT",
    }

    kroki_cfg: dict[str, Any] = {
        "server_url": kroki_url,
        "fence_prefix": "",
        "http_method": "POST",
        "enable_mermaid": True,
        "tag_format": "img",
        "file_types": [kroki_file_type],
        "fail_fast": True,
    }

    return {
        "site_name": site_name,
        "site_author": author,
        "docs_dir": "docs",
        "site_dir": "site",
        "use_directory_urls": False,
        "theme": {
            "name": "material",
            "language": "ja",
            "font": False,  # Fully offline: do not load Google Fonts
        },
        "extra_css": [],
        "hooks": ["hooks.py"],
        "nav": nav_entries,
        "markdown_extensions": [
            "tables",
            "fenced_code",
            "admonition",
            "attr_list",
            "def_list",
            "footnotes",
            {"toc": {"permalink": False}},
            {"codehilite": {"guess_lang": False}},
            {"pymdownx.superfences": {}},
            {"pymdownx.tasklist": {"custom_checkbox": True}},
            "pymdownx.tilde",
        ],
        "plugins": [
            {"kroki": kroki_cfg},
            {"to-pdf": to_pdf_cfg},
        ],
    }


def run_mkdocs_pdf_build(
    md_files: list[Path],
    input_root: Path,
    output_pdf: Path,
    kroki_url: str,
    include_cover: bool,
    include_toc: bool,
    toc_level: int,
    kroki_file_type: str,
    override_title: str | None = None,
) -> float:
    """Build a single PDF via MkDocs from one or more Markdown files."""
    start = time.monotonic()

    with tempfile.TemporaryDirectory(prefix="mkdocs_pdf_") as tmp:
        work_dir = Path(tmp)
        docs_dir = work_dir / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)

        # Copy MkDocs hooks script for SVG diagram post-processing
        shutil.copy2(Path("/app/hooks.py"), work_dir / "hooks.py")

        # Copy any non-markdown assets (images, etc.) from input root
        copy_non_markdown_assets(input_root, docs_dir)

        nav_entries: list[dict[str, str]] = []
        primary_meta: dict[str, Any] = {}

        for idx, md_path in enumerate(md_files):
            raw_text = md_path.read_text(encoding="utf-8")
            meta, body = extract_metadata(md_path, raw_text, svg_mermaid=(kroki_file_type == "svg"))
            if idx == 0:
                primary_meta = meta

            try:
                rel_path = md_path.relative_to(input_root)
            except ValueError:
                rel_path = Path(f"page_{idx:03d}_{md_path.stem}.md")
            target_md = docs_dir / rel_path
            target_md.parent.mkdir(parents=True, exist_ok=True)
            target_md.write_text(body, encoding="utf-8")
            nav_entries.append({str(meta["title"]): rel_path.as_posix()})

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

        config = build_mkdocs_config(
            site_name=title,
            subtitle=subtitle,
            author=author,
            copyright_text=copyright_text,
            nav_entries=nav_entries,
            kroki_url=kroki_url,
            include_cover=include_cover,
            include_toc=include_toc,
            toc_level=toc_level,
            kroki_file_type=kroki_file_type,
        )
        (work_dir / "mkdocs.yml").write_text(
            yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )

        env = os.environ.copy()
        env["ENABLE_PDF_EXPORT"] = "1"
        env["NO_MKDOCS_2_WARNING"] = "1"
        env["DISABLE_MKDOCS_2_WARNING"] = "true"

        proc = subprocess.run(
            ["mkdocs", "build"],
            cwd=work_dir,
            env=env,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            sys.stderr.write(proc.stdout)
            sys.stderr.write(proc.stderr)
            raise RuntimeError(f"mkdocs build failed (exit={proc.returncode}) for {[p.name for p in md_files]}")

        generated_pdf = work_dir / "site" / "pdf" / "document.pdf"
        if not generated_pdf.is_file():
            raise RuntimeError(f"Expected PDF was not generated at {generated_pdf}")

        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(generated_pdf, output_pdf)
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
    parser = argparse.ArgumentParser(description="Convert Markdown files to PDF via Material for MkDocs + Kroki")
    parser.add_argument("files", nargs="*", help="Optional Markdown file paths relative to input dir")
    parser.add_argument("--input-dir", default=os.environ.get("INPUT_DIR", "/input"))
    parser.add_argument("--output-dir", default=os.environ.get("OUTPUT_DIR", "/output"))
    parser.add_argument("--mode", choices=["per-file", "merge"], default=os.environ.get("CONVERT_MODE", "per-file"))
    parser.add_argument("--merged-name", default=os.environ.get("MERGED_NAME", "combined.pdf"))
    parser.add_argument("--title", default=os.environ.get("DOC_TITLE"))
    parser.add_argument("--kroki-url", default=os.environ.get("KROKI_URL", "http://kroki:8000"))
    parser.add_argument("--kroki-format", choices=["svg", "png"], default=os.environ.get("KROKI_FORMAT", "svg"))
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
        print(f"[INFO] Kroki is ready. Mode={args.mode}, Format={args.kroki_format}, Files={len(md_files)}")

        total_start = time.monotonic()
        failures: list[tuple[str, str]] = []
        if args.mode == "per-file":
            for md_path in md_files:
                rel = md_path.relative_to(input_dir)
                out_pdf = (output_dir / rel).with_suffix(".pdf")
                try:
                    elapsed = run_mkdocs_pdf_build(
                        md_files=[md_path],
                        input_root=input_dir,
                        output_pdf=out_pdf,
                        kroki_url=args.kroki_url,
                        include_cover=include_cover,
                        include_toc=include_toc,
                        toc_level=args.toc_level,
                        kroki_file_type=args.kroki_format,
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
            elapsed = run_mkdocs_pdf_build(
                md_files=md_files,
                input_root=input_dir,
                output_pdf=out_pdf,
                kroki_url=args.kroki_url,
                include_cover=include_cover,
                include_toc=include_toc,
                toc_level=args.toc_level,
                kroki_file_type=args.kroki_format,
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
