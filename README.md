# karpathy-kb

Personal knowledge compiler inspired by Andrej Karpathy's approach to learning and knowledge synthesis.

## Concept

> "Personal scale knowledgebases don't need RAG. Just make an LLM read the entire knowledgebase, write structured markdown wiki, and maintain it." — Andrej Karpathy (2026)

Raw materials (papers, notes, webclips) → LLM compiler → structured wiki pages with [[wikilinks]].

### Pipeline

```
raw/ → [ingest] → [compiler: extract entities + generate pages] → wiki/concepts/ + wiki/people/
                                                                    ↓
                                                              [auto-generate README.md]
                                                                    ↓
                                                              [linter: health checks, conflict detection]
                                                                    ↓
                                                              [query_engine: long-context QA, multi-turn chat]
```

### Stage 1: Ingest (`ingest.py`)
- Loads raw files from `raw/papers/`, `raw/notes/`, `raw/webclips/`
- Supports .txt, .md, .pdf (via pymupdf or pdfplumber)
- Splits long documents into manageable chunks

### Stage 2: Compile (`compiler.py`) ⭐
- LLM extracts named entities (concepts, people) and relationships (Chinese prompts)
- Generates/updates wiki pages with YAML frontmatter (title, date, tags, sources)
- Pages follow structure: 摘要 → 详细说明 → 相关概念 → 待探索 → 争议点 → 来源
- Auto-generates `[[wikilinks]]` for bidirectional linking
- Conflict detection: merges contradictory info with "## 争议点" sections
- Auto-generates wiki/README.md index after each compilation
- Supports **incremental compile** (only processes new/changed files)

### Stage 3: Query (`query_engine.py`)
- Long-context QA: feeds the full wiki into the LLM context
- No chunking, no vector DB — just read everything
- **Multi-session chat** with history persistence
- Keyword search for browsing

### Stage 4: Lint (`linter.py`)
- Orphan detection (pages with no incoming links)
- Broken internal link detection
- **Contradiction/conflict detection** (explicit + heuristic)
- Duplicate content detection
- Stale page detection (>90 days without update)
- Missing sources detection

### Stage 5: Export (`export.py`)
- HTML export (single-page or multi-page with navigation)
- PDF export (via weasyprint or pdfkit)
- Markdown bundle export (single combined file)

### Stage 6: Knowledge Graph (`knowledge_graph.py`)
- JSON export (D3.js force-graph compatible)
- GEXF export (Gephi-compatible)
- CSV edge list export

## Getting Started

```bash
pip install -r requirements.txt

# Set your API key
export OPENAI_API_KEY="sk-..."
# Or use a compatible endpoint:
export OPENAI_BASE_URL="https://your-endpoint/v1"
export LLM_MODEL="deepseek-chat"  # Supports Chinese LLMs

# Add raw materials
cp ~/Downloads/paper.pdf raw/papers/

# Compile
python app.py compile

# Incremental compile (only new/changed files)
python app.py compile --incremental

# Ask questions
python app.py ask "什么是注意力机制？"

# Multi-turn chat
python app.py chat

# Check health
python app.py lint

# Export
python app.py export html
python app.py export pdf
python app.py export md

# Export knowledge graph
python app.py graph
python app.py graph --format gexf  # For Gephi
python app.py graph --format csv   # Edge list

# Convert to Obsidian vault
python app.py obsidian
```

## Requirements

- Python 3.10+
- OpenAI API key (or compatible endpoint: DeepSeek, Kimi, Qwen)
- pymupdf or pdfplumber (for PDF support)
- markdown + weasyprint (for HTML/PDF export)

## Design Philosophy

- **No RAG needed** — modern LLMs have 128K+ context windows; a personal knowledge base fits entirely
- **No vector DB** — the "database" is Markdown files; git is the version control
- **No chunking for queries** — chunking loses context; feed everything at once
- **Obsidian-compatible** — all wiki pages use standard Markdown with [[wikilinks]]; open in Obsidian for graph view
- **LLM does the thinking** — the compiler extracts entities and synthesizes knowledge, not regex rules
- **Incremental updates** — track file fingerprints; only recompile what changed
- **Chinese-first prompts** — optimized for Chinese knowledge compilation with Chinese LLMs
