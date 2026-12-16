"""MkDocs build hooks for post-processing Kroki-generated SVG diagrams."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path


SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

_PROCESSED_FILES: set[Path] = set()

MERMAID_FONT_RE = re.compile(
    r'font-family\s*:\s*"trebuchet ms"\s*,\s*verdana\s*,\s*arial\s*,\s*sans-serif',
    re.IGNORECASE,
)
SAFE_MERMAID_FONT = 'font-family:"Liberation Sans","M PLUS 1","VL Gothic",sans-serif'


def _patch_mermaid_svg(svg_path: Path) -> None:
    raw = svg_path.read_text(encoding="utf-8")
    if 'aria-roledescription="' not in raw:
        return

    updated = MERMAID_FONT_RE.sub(SAFE_MERMAID_FONT, raw)

    try:
        root = ET.fromstring(updated)
    except ET.ParseError:
        if updated != raw:
            svg_path.write_text(updated, encoding="utf-8")
        return

    role = root.attrib.get("aria-roledescription", "")

    # 1. Pie chart: expand horizontal viewBox & slightly tighten title font-size to prevent clipping
    if role == "pie":
        vb = root.attrib.get("viewBox", "")
        parts = vb.split()
        if len(parts) == 4:
            try:
                x, y, w, h = (float(p) for p in parts)
                pad_x = 55.0
                root.attrib["viewBox"] = f"{x - pad_x} {y} {w + pad_x * 2} {h}"
                if "style" in root.attrib and "max-width" in root.attrib["style"]:
                    root.attrib["style"] = f"max-width: {w + pad_x * 2}px;"
            except ValueError:
                pass
        for style_el in root.findall(f".//{{{SVG_NS}}}style"):
            if style_el.text:
                style_el.text = style_el.text.replace("font-size:25px", "font-size:20px")

    # 2. GitGraph: ensure branch label text fits cleanly inside its background rect
    elif role == "gitGraph":
        for rect_el in root.iter(f"{{{SVG_NS}}}rect"):
            if "branchLabelBkg" in rect_el.attrib.get("class", "").split():
                try:
                    rx = float(rect_el.attrib.get("x", "0"))
                    rw = float(rect_el.attrib.get("width", "0"))
                    pad = 16.0
                    rect_el.attrib["x"] = str(rx - pad)
                    rect_el.attrib["width"] = str(rw + pad)
                except ValueError:
                    pass
        for g_el in root.iter(f"{{{SVG_NS}}}g"):
            if "branchLabel" in g_el.attrib.get("class", "").split():
                for t_el in g_el.iter():
                    if t_el.tag in (f"{{{SVG_NS}}}text", f"{{{SVG_NS}}}tspan"):
                        t_el.attrib["font-size"] = "13"
        # Expand left side of viewBox slightly to accommodate widened branchLabelBkg
        vb = root.attrib.get("viewBox", "")
        parts = vb.split()
        if len(parts) == 4:
            try:
                x, y, w, h = (float(p) for p in parts)
                root.attrib["viewBox"] = f"{x - 16.0} {y} {w + 16.0} {h}"
                if "style" in root.attrib and "max-width" in root.attrib["style"]:
                    root.attrib["style"] = f"max-width: {w + 16.0}px;"
            except ValueError:
                pass

    # 3. StateDiagram-v2: center-align text inside state boxes when htmlLabels=false
    elif role == "stateDiagram":
        for g in root.iter(f"{{{SVG_NS}}}g"):
            cls = g.attrib.get("class", "")
            if "statediagram-state" not in cls.split():
                continue
            for child in g:
                if child.tag == f"{{{SVG_NS}}}g" and "label" in child.attrib.get("class", "").split():
                    tf = child.attrib.get("transform", "")
                    m = re.match(r"translate\([^,]+,\s*([^)]+)\)", tf)
                    if m:
                        child.attrib["transform"] = f"translate(0, {m.group(1)})"
                    for text_el in child.iter(f"{{{SVG_NS}}}text"):
                        text_el.attrib["text-anchor"] = "middle"

    svg_path.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")


def on_post_page(output: str, page: object, config: dict) -> str:
    site_dir = Path(config["site_dir"])
    kroki_dir = site_dir / "images" / "kroki_generated"
    if kroki_dir.is_dir():
        for svg_file in kroki_dir.glob("*.svg"):
            if svg_file not in _PROCESSED_FILES:
                _patch_mermaid_svg(svg_file)
                _PROCESSED_FILES.add(svg_file)
    return output
