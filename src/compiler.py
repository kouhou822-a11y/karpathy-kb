"""Core knowledge compiler — transforms raw materials into structured wiki pages.

Pipeline:
  1. Ingest raw files (papers, notes, webclips)
  2. Extract named entities (concepts, people) via LLM
  3. Generate/update wiki pages for each entity with [[wikilinks]]
  4. Auto-generate README.md index
  5. Rebuild the tag index

Uses long-context LLM calls: send the full raw text + entity extraction prompt.
No RAG needed — modern models can process full documents in one pass.
"""

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openai import OpenAI

from src.config import Config
from src.ingest import ingest_all, list_raw_files


EXTRACT_CONCEPTS_PROMPT = """你是一个知识图谱编译器。请分析以下文档，提取：

1. **概念 (Concepts)** — 关键的技术或领域思想（算法、架构、理论、框架、技术）。
   对每个概念，提供：
   - `name`: 规范名称（如 "注意力机制"）
   - `aliases`: 别名列表
   - `category`: 分类，从以下选择：[算法, 架构, 理论, 技术, 框架, 数据集, 评估指标, 其他]
   - `summary`: 1-2句话的解释
   - `key_details`: 3-5条具体事实要点
   - `tags`: 2-4个标签用于分类

2. **人物 (People)** — 文档中提及的有重要贡献的命名个体。
   对每个人物，提供：
   - `name`: 全名
   - `role`: 角色，如 研究者、工程师、作者
   - `affiliations`: 所属组织列表
   - `contributions`: 在此上下文中的贡献

3. **关系 (Relationships)** — 概念与人物之间的连接。
   - `source`: 实体名称
   - `target`: 实体名称
   - `relation`: 关系类型，从以下选择：
     ["提出者", "变体", "用于", "基于", "对比", "相关", "属于", "包含", "改进"]

仅输出合法JSON，格式如下：
{
  "concepts": [...],
  "people": [...],
  "relationships": [...]
}
"""

UPDATE_PAGE_PROMPT = """你维护一个个人知识库Wiki。以下是：

1. **当前Wiki页面** "{entity_name}"（如果为空说明是全新页面）。
2. 从源文档中提取的**新信息**。

请将新信息整合到页面中。规则如下：
- 保留现有内容，除非新信息更准确或更新
- 合并重叠的事实，不要重复
- 严格按照下面的结构组织页面
- 使用[[双向链接]]语法链接到其他概念（如 [[Transformer]]、[[深度学习]]）
- 相关概念部分列出所有相关的[[wiki链接]]
- 如果有来自多个来源的矛盾信息，保留并在"## 争议点"章节标注
- 如果没有矛盾则不需要"## 争议点"章节

页面结构必须为：

---
title: "{entity_name}"
date: {date}
tags: ["tag1", "tag2"]
sources: ["source_file.pdf"]
---

# {entity_name}

## 摘要
（1-2句话概括）

## 详细说明
（核心内容，使用Markdown标题组织）

## 相关概念
- [[Concept1]] — 关系描述
- [[Concept2]] — 关系描述

## 待探索
- [ ] 待研究的问题1
- [ ] 待研究的问题2

## 争议点
（仅在存在矛盾信息时添加此章节。说明矛盾点和来源）

## 来源
- [source_file.pdf]: 该来源提供的关键信息

当前页面：
---
{current_page}
---

新信息：
---
{new_info}
---

源文件名：{source_filename}

请输出完整的最终页面（Markdown格式，包含frontmatter，不需要JSON包装器，不需要代码块标记）。"""


class KnowledgeCompiler:
    """Compiles raw materials into interlinked wiki pages."""

    def __init__(self, config: Config | None = None):
        self.config = config or Config.from_env()
        self.client = OpenAI(
            api_key=self.config.llm_api_key,
            base_url=self.config.llm_base_url,
            timeout=self.config.llm_timeout,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def compile_all(self, category: str | None = None, incremental: bool = False) -> dict:
        """Compile all raw materials, returning a summary dict.

        Args:
            category: Limit to one category (papers/notes/webclips).
            incremental: If True, only compile documents that are new or modified
                         since their last compile (tracked via .compile_state.json).
        """
        summary = {"concepts_created": 0, "concepts_updated": 0,
                   "people_created": 0, "people_updated": 0, "errors": [],
                   "documents_processed": 0, "documents_skipped": 0}

        state = self._load_compile_state() if incremental else {}

        for doc in ingest_all(self.config, category):
            doc_path = doc["path"]
            if incremental and self._is_unchanged(doc_path, state):
                summary["documents_skipped"] += 1
                continue

            try:
                result = self.compile_document(doc)
                summary["concepts_created"] += result["concepts_created"]
                summary["concepts_updated"] += result["concepts_updated"]
                summary["people_created"] += result["people_created"]
                summary["people_updated"] += result["people_updated"]
                summary["documents_processed"] += 1
                if incremental:
                    state[doc_path] = self._file_fingerprint(doc_path)
            except Exception as e:
                summary["errors"].append({"file": doc["path"], "error": str(e)})

        self._rebuild_index()
        self._generate_readme()
        if incremental:
            self._save_compile_state(state)
        return summary

    def compile_document(self, doc: dict) -> dict:
        """Process a single document: extract entities, update pages."""
        entities = self._extract_entities(doc["text"])
        relationships = entities.get("relationships", [])
        result = {"concepts_created": 0, "concepts_updated": 0,
                  "people_created": 0, "people_updated": 0}

        for concept in entities.get("concepts", []):
            created = self._upsert_entity("concepts", concept, doc, relationships)
            if created:
                result["concepts_created"] += 1
            else:
                result["concepts_updated"] += 1

        for person in entities.get("people", []):
            created = self._upsert_entity("people", person, doc, relationships)
            if created:
                result["people_created"] += 1
            else:
                result["people_updated"] += 1

        return result

    # ------------------------------------------------------------------
    # Entity extraction
    # ------------------------------------------------------------------

    def _extract_entities(self, text: str) -> dict:
        """Call the LLM to extract concepts, people, and relationships from text."""
        response = self.client.chat.completions.create(
            model=self.config.llm_model,
            messages=[
                {"role": "system", "content": "你是一个精确的知识提取系统。只输出合法JSON。"},
                {"role": "user", "content": f"{EXTRACT_CONCEPTS_PROMPT}\n\n---\n\n文档内容：\n\n{text[:30000]}"},
            ],
            max_tokens=self.config.llm_max_tokens,
            temperature=0.1,
            response_format={"type": "json_object"},
        )
        raw = response.choices[0].message.content
        if not raw:
            raise RuntimeError("实体提取阶段LLM返回为空")
        return json.loads(raw)

    # ------------------------------------------------------------------
    # Page upsert
    # ------------------------------------------------------------------

    def _upsert_entity(self, entity_type: str, entity: dict, doc: dict,
                       all_relationships: list[dict] | None = None) -> bool:
        """Create or update a wiki page. Returns True if created, False if updated."""
        name = entity["name"]
        slug = self._slugify(name)
        page_dir = self.config.concepts_dir if entity_type == "concepts" else self.config.people_dir
        page_path = page_dir / f"{slug}.md"

        current = page_path.read_text(encoding="utf-8") if page_path.exists() else ""
        new_info = json.dumps(entity, ensure_ascii=False, indent=2)
        source_filename = Path(doc["path"]).name

        # Build relevant relationships for this entity
        if all_relationships:
            related = [r for r in all_relationships
                      if r.get("source") == name or r.get("target") == name]
            if related:
                rel_info = json.dumps(related, ensure_ascii=False, indent=2)
                new_info += f"\n\n相关关系：\n{rel_info}"

        updated = self._generate_page(name, current, new_info, source_filename)
        page_path.write_text(updated, encoding="utf-8")

        if not current:
            self._add_to_index(entity_type, name, slug)
            return True
        return False

    def _generate_page(self, name: str, current: str, new_info: str, source_filename: str) -> str:
        """Call the LLM to merge new info into an existing or new wiki page."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        prompt = UPDATE_PAGE_PROMPT.format(
            entity_name=name,
            date=today,
            current_page=current or "（空白 — 这是一个新页面）",
            new_info=new_info,
            source_filename=source_filename,
        )
        response = self.client.chat.completions.create(
            model=self.config.llm_model,
            messages=[
                {"role": "system", "content": "你是一个细致的Wiki编辑者。输出干净的Markdown，包含frontmatter。"},
                {"role": "user", "content": prompt},
            ],
            max_tokens=self.config.llm_max_tokens,
            temperature=0.2,
        )
        content = response.choices[0].message.content
        if not content:
            raise RuntimeError(f"生成页面 '{name}' 时LLM返回为空")
        # Strip any code fence wrappers
        content = re.sub(r"^```(?:markdown)?\s*", "", content)
        content = re.sub(r"\s*```$", "", content)
        return content.strip() + "\n"

    # ------------------------------------------------------------------
    # README auto-generation
    # ------------------------------------------------------------------

    def _generate_readme(self):
        """Auto-generate wiki/README.md as a structured index of all pages."""
        concepts = self._list_pages_with_meta(self.config.concepts_dir)
        people = self._list_pages_with_meta(self.config.people_dir)

        lines = [
            "# 知识库索引",
            "",
            f"最后编译：{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            "",
            f"## 概念（{len(concepts)}）",
            "",
        ]

        # Group concepts by tag
        tag_groups: dict[str, list[dict]] = {}
        for c in concepts:
            for tag in c.get("tags", ["未分类"]):
                tag_groups.setdefault(tag, []).append(c)

        for tag in sorted(tag_groups):
            lines.append(f"### {tag}")
            for c in tag_groups[tag]:
                slug = self._slugify(c["name"])
                lines.append(f"- [[{c['name']}]] — {c.get('summary', '')[:80]}")
            lines.append("")

        lines.append(f"## 人物（{len(people)}）")
        lines.append("")
        for p in people:
            slug = self._slugify(p["name"])
            lines.append(f"- [[{p['name']}]] — {p.get('role', '')}")

        lines.append("")
        lines.append("## 使用指南")
        lines.append("")
        lines.append("```bash")
        lines.append("# 编译新的原始资料")
        lines.append("python app.py compile")
        lines.append("")
        lines.append("# 增量编译（仅处理新/修改的文件）")
        lines.append("python app.py compile --incremental")
        lines.append("")
        lines.append("# 对整个知识库提问")
        lines.append('python app.py ask "什么是注意力机制？"')
        lines.append("")
        lines.append("# 多轮对话模式")
        lines.append("python app.py chat")
        lines.append("")
        lines.append("# 健康检查")
        lines.append("python app.py lint")
        lines.append("")
        lines.append("# 导出")
        lines.append("python app.py export html")
        lines.append("python app.py export pdf")
        lines.append("")
        lines.append("# 知识图谱导出")
        lines.append("python app.py graph")
        lines.append("")
        lines.append("# 转换为Obsidian格式")
        lines.append("python app.py obsidian")
        lines.append("```")

        (self.config.wiki_dir / "README.md").write_text("\n".join(lines), encoding="utf-8")

    def _list_pages_with_meta(self, directory: Path) -> list[dict]:
        """List pages in a directory with basic metadata extracted from frontmatter."""
        result = []
        if not directory.exists():
            return result
        for md_file in sorted(directory.glob("*.md")):
            text = md_file.read_text(encoding="utf-8")
            meta = {}
            # Simple frontmatter parser
            fm_match = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
            if fm_match:
                for line in fm_match.group(1).split("\n"):
                    if ":" in line:
                        key, val = line.split(":", 1)
                        key = key.strip()
                        val = val.strip().strip('"').strip("'").strip("[]")
                        if key == "tags":
                            meta[key] = [t.strip().strip('"').strip("'") for t in val.split(",")]
                        else:
                            meta[key] = val
            meta["name"] = md_file.stem
            result.append(meta)
        return result

    # ------------------------------------------------------------------
    # Index management
    # ------------------------------------------------------------------

    def _add_to_index(self, entity_type: str, name: str, slug: str):
        tags = self._load_tags()
        if entity_type not in tags:
            tags[entity_type] = {}
        tags[entity_type][name] = {
            "slug": slug,
            "added": datetime.now(timezone.utc).isoformat(),
        }
        self._save_tags(tags)

    def _rebuild_index(self):
        """Rebuild tags.json from the current state of wiki/ directories."""
        tags: dict[str, dict] = {}
        for entity_type, directory in [("concepts", self.config.concepts_dir),
                                       ("people", self.config.people_dir)]:
            if not directory.exists():
                continue
            for md_file in sorted(directory.glob("*.md")):
                name = md_file.stem
                slug = md_file.stem
                tags.setdefault(entity_type, {})[name] = {
                    "slug": slug,
                    "added": datetime.fromtimestamp(md_file.stat().st_mtime, tz=timezone.utc).isoformat(),
                }
        self._save_tags(tags)

    def _load_tags(self) -> dict:
        tags_path = self.config.index_dir / "tags.json"
        if tags_path.exists():
            return json.loads(tags_path.read_text(encoding="utf-8"))
        return {}

    def _save_tags(self, tags: dict):
        self.config.index_dir.mkdir(parents=True, exist_ok=True)
        tags_path = self.config.index_dir / "tags.json"
        tags_path.write_text(json.dumps(tags, ensure_ascii=False, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------
    # Incremental compile support
    # ------------------------------------------------------------------

    def _load_compile_state(self) -> dict:
        """Load the compile state tracking file hashes/timestamps."""
        state_path = self.config.outputs_dir / ".compile_state.json"
        if state_path.exists():
            return json.loads(state_path.read_text(encoding="utf-8"))
        return {}

    def _save_compile_state(self, state: dict):
        self.config.outputs_dir.mkdir(parents=True, exist_ok=True)
        state_path = self.config.outputs_dir / ".compile_state.json"
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def _file_fingerprint(self, rel_path: str) -> str:
        """Return a simple fingerprint (mtime + size) for a raw file."""
        abs_path = self.config.raw_dir / rel_path
        if not abs_path.exists():
            return ""
        stat = abs_path.stat()
        return f"{stat.st_mtime}:{stat.st_size}"

    def _is_unchanged(self, rel_path: str, state: dict) -> bool:
        """Check if a file hasn't changed since last compile."""
        if rel_path not in state:
            return False
        return self._file_fingerprint(rel_path) == state[rel_path]

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _slugify(name: str) -> str:
        """Convert an entity name into a filesystem-safe slug."""
        slug = name.strip().replace(" ", "_")
        slug = re.sub(r"[^\w\-_]", "", slug)
        return slug[:120]
