"""Generate a deterministic terminal image from the real CLI output of the bundled examples."""

import argparse
import math
import os
import subprocess
import sys
import textwrap
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "docs" / "images" / "examples.svg"
FONT_SIZE = 14
LINE_HEIGHT = 22
CHAR_WIDTH = 8.4
PADDING = 24
TEXT_TOP = 62
OUTPUT_COLOR = "#ffffff"
COMMAND_COLOR = "#d1d5db"
PROMPT_COLOR = "#86a88a"
ERROR_COLOR = "#f09999"
WARNING_COLOR = "#e9bd75"


def run_step(args: list[str]) -> list[str]:
    """Capture the real CLI judging the violation examples."""
    result = subprocess.run(
        [sys.executable, "-m", "pipeline_ue_import_validator", *args],
        cwd=ROOT,
        env={**os.environ, "PIPELINE_INIT_LANG": "en", "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    if result.returncode != 1:
        raise SystemExit(f"expected violations, got {result.returncode}: {result.stderr}")
    return result.stdout.splitlines()


def render_svg(lines: list[str]) -> bytes:
    """Render escaped transcript lines in a self-contained terminal window."""
    width = math.ceil((max(map(len, lines)) * CHAR_WIDTH + 2 * PADDING) / 10) * 10
    height = TEXT_TOP + (len(lines) - 1) * LINE_HEIGHT + PADDING
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        "<title>Judging the violation examples</title>",
        "<desc>Terminal output of check-facts, captured by running the real command: one line for "
        "each violation with the measured value, the limit and the remedy, then a summary.</desc>",
        f'<rect width="{width}" height="{height}" rx="12" fill="#161b22"/>',
        '<circle cx="24" cy="22" r="6" fill="#ff5f57"/>',
        '<circle cx="44" cy="22" r="6" fill="#febc2e"/>',
        '<circle cx="64" cy="22" r="6" fill="#28c840"/>',
    ]
    text = (
        f'<text xml:space="preserve" x="{PADDING}" y="{TEXT_TOP}" '
        'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, '
        '&quot;Liberation Mono&quot;, monospace" '
        f'font-size="{FONT_SIZE}" fill="{OUTPUT_COLOR}">'
    )
    spans = []
    color = OUTPUT_COLOR
    for index, line in enumerate(lines):
        if not line.startswith(" "):  # a continued line keeps the color of its first part
            color = OUTPUT_COLOR
        content = escape(line, quote=True)
        if line.startswith("$ "):
            color = COMMAND_COLOR
            content = f'<tspan fill="{PROMPT_COLOR}">$ </tspan>{escape(line[2:], quote=True)}'
        elif line.startswith("ERROR"):
            color = ERROR_COLOR
        elif line.startswith("WARNING"):
            color = WARNING_COLOR
        dy = 0 if index == 0 else LINE_HEIGHT
        spans.append(f'<tspan x="{PADDING}" dy="{dy}" fill="{color}">{content}</tspan>')
    parts.extend((text + "".join(spans) + "</text>", "</svg>", ""))
    return "\n".join(parts).encode("utf-8")


def generate_svg() -> bytes:
    """Return stable SVG bytes for the violation examples."""
    args = ["check-facts", "examples/violations.json", "--project", "examples"]
    lines = ["$ pipeline-ue-import-validator " + " ".join(args)]
    for line in run_step(args):
        # Continue long lines with an indent, because the image cannot scroll.
        lines.extend(textwrap.wrap(line, 100, subsequent_indent="    "))
    return render_svg(lines)


def main(argv: list[str] | None = None) -> int:
    """Write the image or check that the existing image matches real output."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check the image without writing")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="SVG output path")
    args = parser.parse_args(argv)
    output: Path = args.output
    content = generate_svg()
    if args.check:
        if not output.is_file() or output.read_bytes() != content:
            print(
                f"Image differs or is missing: {output}; "
                "regenerate with python scripts/make_demo_svg.py",
                file=sys.stderr,
            )
            return 1
        return 0
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
