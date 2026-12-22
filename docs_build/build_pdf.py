#!/usr/bin/env python3
"""Build script for AmizoneAuditor Complete Technical Manual.

Stitches modular HTML chapters and print CSS, renders publication-grade PDF
via Playwright Chromium, and takes verification screenshots.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

DOCS_DIR = Path(__file__).resolve().parent
PROJECT_DIR = DOCS_DIR.parent
OUTPUT_PDF = PROJECT_DIR / "AmizoneAuditor_Complete_Technical_Manual.pdf"
FULL_HTML = DOCS_DIR / "full_manual.html"
CSS_FILE = DOCS_DIR / "style.css"

CHAPTERS = [
    "01_overview.html",
    "02_build_journey.html",
    "03_tradeoffs.html",
    "04_edge_cases.html",
    "05_api_reference.html",
    "06_code_deep_dives.html",
    "07_tests_and_maintenance.html",
]


def assemble_html() -> Path:
    """Combine CSS and chapter HTML files into a single master document."""
    print("[1/4] Assembling technical manual chapters...")
    
    css_content = ""
    if CSS_FILE.exists():
        with open(CSS_FILE, "r", encoding="utf-8") as f:
            css_content = f.read()

    body_parts = []
    for chapter in CHAPTERS:
        chap_path = DOCS_DIR / chapter
        if not chap_path.exists():
            raise FileNotFoundError(f"Missing chapter file: {chap_path}")
        with open(chap_path, "r", encoding="utf-8") as f:
            body_parts.append(f"<!-- START: {chapter} -->\n" + f.read() + f"\n<!-- END: {chapter} -->\n")

    master_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>AmizoneAuditor Complete Technical Manual</title>
  <style>
{css_content}
  </style>
</head>
<body>
{"".join(body_parts)}
</body>
</html>
"""
    with open(FULL_HTML, "w", encoding="utf-8") as f:
        f.write(master_html)

    print(f"      Master HTML compiled: {FULL_HTML} ({len(master_html):,} bytes)")
    return FULL_HTML


def render_pdf(html_path: Path) -> Path:
    """Render master HTML document into publication-grade PDF using Playwright Chromium."""
    print("[2/4] Launching Playwright Chromium for PDF rendering...")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()

        file_url = f"file://{html_path.resolve()}"
        print(f"      Navigating to: {file_url}")
        page.goto(file_url, wait_until="networkidle")

        print("[3/4] Generating PDF...")
        page.pdf(
            path=str(OUTPUT_PDF),
            format="A4",
            print_background=True,
            prefer_css_page_size=True,
            margin={"top": "0mm", "bottom": "0mm", "left": "0mm", "right": "0mm"},
        )
        print(f"      PDF generated successfully: {OUTPUT_PDF}")

        # Capture verification screenshots
        print("[4/4] Capturing verification screenshots...")
        shots_dir = DOCS_DIR / "verification_shots"
        shots_dir.mkdir(exist_ok=True)

        # Full page top
        page.screenshot(path=str(shots_dir / "01_cover_preview.png"))
        
        # Scroll down to architecture diagram
        page.evaluate("window.scrollTo(0, 1600);")
        page.wait_for_timeout(300)
        page.screenshot(path=str(shots_dir / "02_architecture_preview.png"))

        # Scroll down to code deep dive
        page.evaluate("window.scrollTo(0, 5200);")
        page.wait_for_timeout(300)
        page.screenshot(path=str(shots_dir / "03_code_preview.png"))

        browser.close()

    # Report metrics
    pdf_size_kb = OUTPUT_PDF.stat().st_size / 1024
    
    # Also copy to Artifact directory if it exists
    artifact_dir = Path("/Users/aryan/.gemini/antigravity/brain/c7e714e4-dbbc-4d9d-8762-e550871c3885")
    if artifact_dir.exists():
        import shutil
        target_art = artifact_dir / OUTPUT_PDF.name
        shutil.copy2(OUTPUT_PDF, target_art)
        print(f"      Updated Artifact: {target_art}")

    print("\n" + "="*60)
    print("  AMIZONEAUDITOR TECHNICAL MANUAL GENERATION COMPLETE")
    print(f"  Target File: {OUTPUT_PDF.name}")
    print(f"  Size:        {pdf_size_kb:.1f} KB")
    print(f"  Path:        {OUTPUT_PDF}")
    print("="*60)
    return OUTPUT_PDF


if __name__ == "__main__":
    html_file = assemble_html()
    render_pdf(html_file)
