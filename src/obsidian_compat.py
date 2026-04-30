"""Obsidian compatibility layer.

Handles:
  - [[wikilink]] ↔ [title](title.md) conversion
  - YAML frontmatter parsing/generation
  - #tag extraction
  - .obsidian/ config scaffolding
"""

import re
from pathlib import Path

from src.config import Config


WIKILINK_RE = re.compile(r"\[\[([^\]#|]+)(?:#[^\]|]*)?(?:\|[^\]]+)?\]\]")
FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def wikilinks_to_md(text: str) -> str:
    """Convert [[Page Name]] to [Page Name](Page_Name.md)."""
    def _replacer(m: re.Match) -> str:
        name = m.group(1).strip()
        slug = name.replace(" ", "_")
        return f"[{name}]({slug}.md)"
    return WIKILINK_RE.sub(_replacer, text)


def md_to_wikilinks(text: str) -> str:
    """Convert [title](title.md) to [[title]]."""
    return re.sub(
        r"\[([^\]]+)\]\(([^)]+\.md)\)",
        lambda m: f"[[{m.group(1)}]]" if m.group(1).replace(" ", "_") == Path(m.group(2)).stem else m.group(0),
        text,
    )


def extract_frontmatter(text: str) -> tuple[dict, str]:
    """Extract YAML frontmatter from Markdown. Returns (dict, body)."""
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    try:
        import yaml
        data = yaml.safe_load(match.group(1))
        body = text[match.end():]
        return data or {}, body
    except ImportError:
        # Minimal YAML parser for common Obsidian fields
        data = {}
        for line in match.group(1).strip().split("\n"):
            if ":" in line:
                key, val = line.split(":", 1)
                data[key.strip()] = val.strip().strip('"').strip("'")
        body = text[match.end():]
        return data, body


def add_frontmatter(text: str, metadata: dict) -> str:
    """Prepend YAML frontmatter to Markdown."""
    lines = ["---"]
    for k, v in metadata.items():
        lines.append(f"{k}: {v}")
    lines.append("---\n")
    return "\n".join(lines) + "\n" + text


def setup_obsidian_vault(config: Config):
    """Create .obsidian/ config directory for Obsidian compatibility."""
    obsidian_dir = config.wiki_dir / ".obsidian"
    obsidian_dir.mkdir(exist_ok=True)

    (obsidian_dir / "app.json").write_text(
        '{"showLineNumber":false,"defaultViewMode":"source","spellcheck":true}', encoding="utf-8"
    )
    (obsidian_dir / "appearance.json").write_text(
        '{"baseFontSize":16,"theme":"obsidian"}', encoding="utf-8"
    )
    (obsidian_dir / "core-plugins.json").write_text('["backlink","tag-pane","page-preview","graph-view"]', encoding="utf-8")


def convert_all_to_obsidian(config: Config):
    """Convert all Markdown links in wiki/ to Obsidian [[wikilink]] format."""
    for directory in [config.concepts_dir, config.people_dir]:
        if not directory.exists():
            continue
        for md_file in sorted(directory.glob("*.md")):
            text = md_file.read_text(encoding="utf-8")
            converted = md_to_wikilinks(text)
            if converted != text:
                md_file.write_text(converted, encoding="utf-8")


def convert_all_to_md(config: Config):
    """Convert all [[wikilinks]] in wiki/ to standard Markdown links."""
    for directory in [config.concepts_dir, config.people_dir]:
        if not directory.exists():
            continue
        for md_file in sorted(directory.glob("*.md")):
            text = md_file.read_text(encoding="utf-8")
            converted = wikilinks_to_md(text)
            if converted != text:
                md_file.write_text(converted, encoding="utf-8")
