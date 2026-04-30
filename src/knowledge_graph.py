"""Knowledge graph exporter — extracts entity relationships and exports
in formats compatible with Gephi, D3.js, and Obsidian graph view.

Supported exports:
  - JSON (D3.js force-graph compatible)
  - GEXF (Gephi)
  - CSV edge list
"""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from src.config import Config


WIKILINK_RE = re.compile(r"\[\[([^\]#|]+)(?:#[^\]|]*)?(?:\|[^\]]+)?\]\]")


def extract_graph(config: Config) -> dict:
    """Extract the full knowledge graph from wiki pages.

    Returns {"nodes": [...], "edges": [...]} structure.
    """
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    for directory, node_type in [(config.concepts_dir, "concept"),
                                   (config.people_dir, "person")]:
        if not directory.exists():
            continue
        for md_file in sorted(directory.glob("*.md")):
            name = md_file.stem
            text = md_file.read_text(encoding="utf-8")

            # Extract tags from frontmatter
            tags = []
            fm_match = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
            if fm_match:
                for line in fm_match.group(1).split("\n"):
                    if line.startswith("tags:"):
                        tag_str = line.split(":", 1)[1].strip()
                        tags = [t.strip().strip('"').strip("'") for t in tag_str.strip("[]").split(",")]
                    elif line.startswith("sources:"):
                        pass  # sources extracted but not used in node

            # Count incoming/outgoing links
            wikilinks = WIKILINK_RE.findall(text)

            nodes[name] = {
                "id": name,
                "type": node_type,
                "tags": tags,
                "link_count": len(wikilinks),
            }

            for target in wikilinks:
                edges.append({
                    "source": name,
                    "target": target,
                })

    # Count incoming edges (in-degree)
    for edge in edges:
        target = edge["target"]
        if target in nodes:
            nodes[target].setdefault("incoming", 0)
            nodes[target]["incoming"] += 1

    return {
        "nodes": list(nodes.values()),
        "edges": edges,
    }


def export_graph_json(config: Config, output_file: str | None = None) -> Path:
    """Export knowledge graph as JSON (compatible with D3.js force-graph)."""
    out = Path(output_file) if output_file else config.outputs_dir / "graph" / "knowledge_graph.json"
    out.parent.mkdir(parents=True, exist_ok=True)

    graph = extract_graph(config)
    graph["metadata"] = {
        "exported": datetime.now(timezone.utc).isoformat(),
        "node_count": len(graph["nodes"]),
        "edge_count": len(graph["edges"]),
    }
    out.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def export_graph_gexf(config: Config, output_file: str | None = None) -> Path:
    """Export knowledge graph as GEXF (Gephi-compatible)."""
    out = Path(output_file) if output_file else config.outputs_dir / "graph" / "knowledge_graph.gexf"
    out.parent.mkdir(parents=True, exist_ok=True)

    graph = extract_graph(config)
    gexf = _build_gexf(graph)
    out.write_text(gexf, encoding="utf-8")
    return out


def export_graph_csv(config: Config, output_file: str | None = None) -> Path:
    """Export knowledge graph edge list as CSV."""
    out = Path(output_file) if output_file else config.outputs_dir / "graph" / "edges.csv"
    out.parent.mkdir(parents=True, exist_ok=True)

    graph = extract_graph(config)
    lines = ["source,target"]
    for edge in graph["edges"]:
        lines.append(f"{edge['source']},{edge['target']}")
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def _build_gexf(graph: dict) -> str:
    """Build a minimal GEXF XML string from graph data."""
    node_xml = []
    for node in graph["nodes"]:
        tags = ",".join(node.get("tags", []))
        node_xml.append(
            f'      <node id="{_escape_xml(node["id"])}" label="{_escape_xml(node["id"])}">'
            f'<attvalues><attvalue for="type" value="{node["type"]}"/>'
            f'<attvalue for="tags" value="{tags}"/></attvalues></node>'
        )
    edge_xml = []
    for i, edge in enumerate(graph["edges"]):
        edge_xml.append(
            f'      <edge id="{i}" source="{_escape_xml(edge["source"])}" target="{_escape_xml(edge["target"])}"/>'
        )

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<gexf xmlns="http://www.gexf.net/1.3" version="1.3">
  <graph mode="static" defaultedgetype="directed">
    <attributes class="node">
      <attribute id="type" title="Type" type="string"/>
      <attribute id="tags" title="Tags" type="string"/>
    </attributes>
    <nodes>
{chr(10).join(node_xml)}
    </nodes>
    <edges>
{chr(10).join(edge_xml)}
    </edges>
  </graph>
</gexf>"""


def _escape_xml(s: str) -> str:
    """Escape special XML characters."""
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
