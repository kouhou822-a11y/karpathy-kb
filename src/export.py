"""Export wiki to various formats: HTML, PDF, Markdown bundle.

Supports:
  - HTML: single-page or multi-page with navigation
  - PDF: via weasyprint or markdown-to-pdf
  - Markdown: bundled single-file export
"""

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from src.config import Config


def _collect_pages(config: Config) -> list[dict]:
    """Collect all wiki pages with metadata."""
    pages = []
    for directory, ptype in [(config.concepts_dir, "concept"),
                              (config.people_dir, "person")]:
        if not directory.exists():
            continue
        for md_file in sorted(directory.glob("*.md")):
            text = md_file.read_text(encoding="utf-8")
            frontmatter, body = _parse_frontmatter(text)
            pages.append({
                "name": md_file.stem,
                "filename": md_file.name,
                "type": ptype,
                "frontmatter": frontmatter,
                "body": body,
                "full_text": text,
            })
    return pages


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse YAML frontmatter from a wiki page."""
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.DOTALL)
    if not match:
        return {}, text
    frontmatter = {}
    for line in match.group(1).strip().split("\n"):
        if ":" in line:
            key, val = line.split(":", 1)
            frontmatter[key.strip()] = val.strip().strip('"').strip("'")
    return frontmatter, text[match.end():]


def _md_to_html(md_text: str) -> str:
    """Convert Markdown to HTML. Uses a simple converter; install markdown for better results."""
    try:
        import markdown
        return markdown.markdown(md_text, extensions=["extra", "toc", "wikilinks"])
    except ImportError:
        pass
    # Fallback: basic conversion
    html = _basic_md_to_html(md_text)
    return html


def _basic_md_to_html(text: str) -> str:
    """Minimal Markdown→HTML converter for when markdown package isn't available."""
    lines = text.split("\n")
    out = []
    in_list = False
    in_code = False
    for line in lines:
        if line.startswith("```"):
            in_code = not in_code
            out.append("</pre>" if not in_code else "<pre>")
            continue
        if in_code:
            out.append(line)
            continue

        # Headers
        if line.startswith("#### "):
            out.append(f"<h4>{line[5:]}</h4>")
            continue
        if line.startswith("### "):
            out.append(f"<h3>{line[4:]}</h3>")
            continue
        if line.startswith("## "):
            out.append(f"<h2>{line[3:]}</h2>")
            continue
        if line.startswith("# "):
            out.append(f"<h1>{line[2:]}</h1>")
            continue

        # Wikilinks
        line = re.sub(r"\[\[([^\]]+)\]\]", r'<a href="\1.html">\1</a>', line)
        # Markdown links
        line = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', line)
        # Bold/italic
        line = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", line)
        line = re.sub(r"\*(.+?)\*", r"<em>\1</em>", line)

        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{line[2:]}</li>")
        else:
            if in_list:
                out.append("</ul>")
                in_list = False
            if line.strip():
                out.append(f"<p>{line}</p>")
            else:
                out.append("<br>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def export_html(config: Config, output_dir: str | None = None) -> Path:
    """Export the entire wiki as HTML files.

    Creates a self-contained HTML site in outputs/export_html/
    with an index page and individual pages.
    """
    out = Path(output_dir) if output_dir else config.outputs_dir / "export_html"
    out.mkdir(parents=True, exist_ok=True)

    pages = _collect_pages(config)
    nav_links = "\n".join(
        f'<li><a href="{p["filename"].replace(".md", ".html")}">{p["name"]}</a></li>'
        for p in pages
    )

    # Write individual pages
    for page in pages:
        body_html = _md_to_html(page["body"])
        html_content = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{page['name']}</title>
<style>
  body {{ font-family: -apple-system, sans-serif; max-width: 800px; margin: 0 auto; padding: 2em; }}
  nav {{ background: #f5f5f5; padding: 1em; border-radius: 8px; margin-bottom: 2em; }}
  nav ul {{ list-style: none; padding: 0; }}
  nav li {{ display: inline; margin-right: 1em; }}
  a {{ color: #0366d6; text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  pre {{ background: #f5f5f5; padding: 1em; border-radius: 4px; overflow-x: auto; }}
  .frontmatter {{ background: #fff8e1; padding: 0.5em 1em; border-radius: 4px; margin-bottom: 1em; font-size: 0.9em; }}
</style>
</head>
<body>
<nav>
  <a href="index.html"><strong>知识库</strong></a>
  <ul>{nav_links}</ul>
</nav>
<article>
{body_html}
</article>
</body>
</html>"""
        html_path = out / page["filename"].replace(".md", ".html")
        html_path.write_text(html_content, encoding="utf-8")

    # Write index page
    concept_items = "\n".join(
        f'<li><a href="{p["filename"].replace(".md", ".html")}">{p["name"]}</a> — {p.get("frontmatter", {}).get("summary", "")}</li>'
        for p in pages if p["type"] == "concept"
    )
    person_items = "\n".join(
        f'<li><a href="{p["filename"].replace(".md", ".html")}">{p["name"]}</a></li>'
        for p in pages if p["type"] == "person"
    )
    index_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>知识库索引</title>
<style>
  body {{ font-family: -apple-system, sans-serif; max-width: 800px; margin: 0 auto; padding: 2em; }}
  a {{ color: #0366d6; text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
</style>
</head>
<body>
<h1>知识库索引</h1>
<p>导出时间：{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}</p>
<h2>概念（{len([p for p in pages if p['type'] == 'concept'])}）</h2>
<ul>{concept_items}</ul>
<h2>人物（{len([p for p in pages if p['type'] == 'person'])}）</h2>
<ul>{person_items}</ul>
</body>
</html>"""
    (out / "index.html").write_text(index_html, encoding="utf-8")
    return out


def export_pdf(config: Config, output_file: str | None = None) -> Path:
    """Export the entire wiki as a single PDF.

    Requires weasyprint or pdfkit. Falls back to combined Markdown if unavailable.
    """
    out = Path(output_file) if output_file else config.outputs_dir / "export" / "knowledge_base.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)

    pages = _collect_pages(config)

    # Build combined Markdown
    md_lines = ["# 知识库", "", f"导出时间：{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", "", "---", ""]
    for page in pages:
        md_lines.append(page["full_text"])
        md_lines.append("")
        md_lines.append("---")
        md_lines.append("")

    combined_md = "\n".join(md_lines)

    # Try weasyprint
    try:
        import markdown
        from weasyprint import HTML
        html = markdown.markdown(combined_md, extensions=["extra"])
        styled = f"<html><head><meta charset='utf-8'><style>body{{font-family:sans-serif;max-width:800px;margin:0 auto;padding:2em}}</style></head><body>{html}</body></html>"
        HTML(string=styled).write_pdf(str(out))
        return out
    except ImportError:
        pass

    # Try pdfkit
    try:
        import markdown
        import pdfkit
        html = markdown.markdown(combined_md, extensions=["extra"])
        pdfkit.from_string(html, str(out))
        return out
    except ImportError:
        pass

    # Fallback: save as combined Markdown
    md_path = out.with_suffix(".md")
    md_path.write_text(combined_md, encoding="utf-8")
    print(f"  [提示] 安装 weasyprint 或 pdfkit 以支持PDF导出。已保存为 {md_path}")
    return md_path


def export_markdown_bundle(config: Config, output_file: str | None = None) -> Path:
    """Export all wiki pages as a single combined Markdown file."""
    out = Path(output_file) if output_file else config.outputs_dir / "export" / "knowledge_base.md"
    out.parent.mkdir(parents=True, exist_ok=True)

    pages = _collect_pages(config)
    lines = [
        "# 知识库",
        "",
        f"导出时间：{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"页面总数：{len(pages)}",
        "",
        "## 目录",
        "",
    ]
    for page in pages:
        lines.append(f"- [{page['name']}](#{page['name'].replace(' ', '-').lower()})")
    lines.append("")
    lines.append("---")
    lines.append("")

    for page in pages:
        lines.append(page["full_text"])
        lines.append("")
        lines.append("---")
        lines.append("")

    out.write_text("\n".join(lines), encoding="utf-8")
    return out
