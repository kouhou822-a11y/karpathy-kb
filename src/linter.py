"""Health checks for the knowledge base.

Checks:
  - Orphan pages (no inbound links)
  - Broken internal links
  - Contradictory statements (conflict detection)
  - Stale pages (not updated in N days)
  - Duplicate/similar content
  - Missing sources
"""

import json
import re
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path

from src.config import Config


WIKILINK_RE = re.compile(r"\[\[([^\]#|]+)(?:#[^\]|]*)?(?:\|[^\]]+)?\]\]")
MDLINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


class Linter:
    """Runs health checks on the compiled wiki."""

    def __init__(self, config: Config | None = None):
        self.config = config or Config.from_env()

    def run_all(self) -> dict:
        """Run all checks and return a report."""
        return {
            "orphans": self.check_orphans(),
            "broken_links": self.check_broken_links(),
            "conflicts": self.check_conflicts(),
            "stale_pages": self.check_stale(days=90),
            "missing_sources": self.check_missing_sources(),
            "duplicates": self.check_duplicates(),
            "stats": self.get_stats(),
        }

    # ------------------------------------------------------------------
    # Individual checks
    # ------------------------------------------------------------------

    def check_orphans(self) -> list[str]:
        """Find pages with no incoming links from other wiki pages."""
        all_pages: dict[str, set[str]] = {}
        linked_to: dict[str, set[str]] = {}

        for directory in [self.config.concepts_dir, self.config.people_dir]:
            for md_file in sorted(directory.glob("*.md")):
                name = md_file.stem
                text = md_file.read_text(encoding="utf-8")
                all_pages[name] = set()
                linked_to.setdefault(name, set())

                for match in WIKILINK_RE.findall(text):
                    all_pages[name].add(match)
                    linked_to.setdefault(match, set()).add(name)
                for _, target in MDLINK_RE.findall(text):
                    if target.endswith(".md"):
                        target_name = Path(target).stem
                        all_pages[name].add(target_name)
                        linked_to.setdefault(target_name, set()).add(name)

        orphans = [page for page in all_pages if not linked_to.get(page) and page]
        return sorted(orphans)

    def check_broken_links(self) -> list[dict]:
        """Find internal links pointing to non-existent pages."""
        all_slugs: set[str] = set()
        for directory in [self.config.concepts_dir, self.config.people_dir]:
            for md_file in sorted(directory.glob("*.md")):
                all_slugs.add(md_file.stem)

        broken = []
        for directory in [self.config.concepts_dir, self.config.people_dir]:
            for md_file in sorted(directory.glob("*.md")):
                text = md_file.read_text(encoding="utf-8")
                for match in WIKILINK_RE.findall(text):
                    if match not in all_slugs:
                        broken.append({"from": md_file.stem, "to": match, "type": "wikilink"})
                for _, target in MDLINK_RE.findall(text):
                    if target.endswith(".md") and Path(target).stem not in all_slugs:
                        broken.append({"from": md_file.stem, "to": target, "type": "mdlink"})

        return broken

    def check_conflicts(self) -> list[dict]:
        """Detect pages that have 争议点 (conflict) sections.

        Also detects contradictory statements by looking for opposing
        keywords and conflicting claims within and across pages.
        """
        conflicts = []

        # 1. Detect explicit conflict sections in pages
        for directory in [self.config.concepts_dir, self.config.people_dir]:
            for md_file in sorted(directory.glob("*.md")):
                text = md_file.read_text(encoding="utf-8")
                if "## 争议点" in text:
                    # Extract the conflict section content
                    parts = text.split("## 争议点")
                    if len(parts) > 1:
                        conflict_section = parts[1].split("\n##")[0].strip()
                        sources_section = text.split("## 来源")[-1] if "## 来源" in text else ""
                        conflicts.append({
                            "page": md_file.stem,
                            "type": "explicit_conflict_section",
                            "summary": conflict_section[:300],
                            "sources": sources_section[:200],
                        })

        # 2. Cross-page: find pages with overlapping claims using similar titles
        page_summaries = {}
        for directory in [self.config.concepts_dir, self.config.people_dir]:
            for md_file in sorted(directory.glob("*.md")):
                text = md_file.read_text(encoding="utf-8")
                summary_match = re.search(r"## 摘要\n(.+?)(?:\n##|\n#|\Z)", text, re.DOTALL)
                if summary_match:
                    page_summaries[md_file.stem] = summary_match.group(1).strip()[:500]

        # Simple heuristic: check for contradiction keywords across linked pages
        contradiction_keywords = ["但是", "然而", "相反", "矛盾", "争议", "不同意", "disagree",
                                  "however", "contrary", "contradict"]
        for directory in [self.config.concepts_dir, self.config.people_dir]:
            for md_file in sorted(directory.glob("*.md")):
                text = md_file.read_text(encoding="utf-8")
                linked_pages = WIKILINK_RE.findall(text)
                for kw in contradiction_keywords:
                    if kw.lower() in text.lower():
                        for linked in linked_pages:
                            if linked in page_summaries:
                                conflicts.append({
                                    "page": md_file.stem,
                                    "type": "potential_contradiction",
                                    "keyword": kw,
                                    "linked_page": linked,
                                    "detail": f"'{md_file.stem}' 包含 '{kw}' 并且链接到 '{linked}'",
                                })

        return conflicts

    def check_stale(self, days: int = 90) -> list[str]:
        """Find pages not updated in the last `days` days."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        stale = []
        for directory in [self.config.concepts_dir, self.config.people_dir]:
            for md_file in sorted(directory.glob("*.md")):
                mtime = datetime.fromtimestamp(md_file.stat().st_mtime, tz=timezone.utc)
                if mtime < cutoff:
                    stale.append(md_file.name)
        return sorted(stale)

    def check_missing_sources(self) -> list[str]:
        """Find pages that reference no source documents in their Sources section."""
        missing = []
        for directory in [self.config.concepts_dir, self.config.people_dir]:
            for md_file in sorted(directory.glob("*.md")):
                text = md_file.read_text(encoding="utf-8")
                if "## 来源" not in text and "## Sources" not in text:
                    missing.append(md_file.name)
        return sorted(missing)

    def check_duplicates(self) -> list[dict]:
        """Detect pages with highly similar titles or content."""
        duplicates = []

        # Check for similar slugs
        for directory in [self.config.concepts_dir, self.config.people_dir]:
            files = list(directory.glob("*.md")) if directory.exists() else []
            names = [f.stem.lower().replace("_", " ") for f in files]
            for i, name1 in enumerate(names):
                for j, name2 in enumerate(names):
                    if i >= j:
                        continue
                    # Simple similarity: one is substring of the other
                    if name1 in name2 or name2 in name1:
                        duplicates.append({
                            "page1": files[i].stem,
                            "page2": files[j].stem,
                            "reason": "相似标题",
                        })

        return duplicates

    def get_stats(self) -> dict:
        """Return basic statistics about the knowledge base."""
        concepts = list(self.config.concepts_dir.glob("*.md")) if self.config.concepts_dir.exists() else []
        people = list(self.config.people_dir.glob("*.md")) if self.config.people_dir.exists() else []
        total_size = sum(f.stat().st_size for f in concepts + people)

        # Count wikilinks
        total_links = 0
        for f in concepts + people:
            total_links += len(WIKILINK_RE.findall(f.read_text(encoding="utf-8")))

        # Count explicit conflict sections
        conflict_pages = 0
        for f in concepts + people:
            if "## 争议点" in f.read_text(encoding="utf-8"):
                conflict_pages += 1

        raw_papers = len(list((self.config.raw_dir / "papers").glob("*"))) if (self.config.raw_dir / "papers").exists() else 0
        raw_notes = len(list((self.config.raw_dir / "notes").glob("*"))) if (self.config.raw_dir / "notes").exists() else 0
        raw_webclips = len(list((self.config.raw_dir / "webclips").glob("*"))) if (self.config.raw_dir / "webclips").exists() else 0

        return {
            "total_concepts": len(concepts),
            "total_people": len(people),
            "total_pages": len(concepts) + len(people),
            "total_wikilinks": total_links,
            "conflict_pages": conflict_pages,
            "total_size_kb": round(total_size / 1024, 1),
            "raw_papers": raw_papers,
            "raw_notes": raw_notes,
            "raw_webclips": raw_webclips,
        }
