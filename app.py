#!/usr/bin/env python3
"""karpathy-kb — Personal Knowledge Compiler.

Usage:
  python app.py compile                    # Compile all raw materials into wiki pages
  python app.py compile --incremental      # Incremental compile (only new/changed docs)
  python app.py compile papers             # Compile only papers
  python app.py ask "Your question"        # Query the knowledge base
  python app.py chat                       # Multi-turn chat session
  python app.py chat --continue <session>  # Continue a previous session
  python app.py lint                       # Run health checks
  python app.py export html                # Export as HTML
  python app.py export pdf                 # Export as PDF
  python app.py export md                  # Export as single Markdown
  python app.py graph                      # Export knowledge graph (JSON/GEXF/CSV)
  python app.py obsidian                   # Convert to Obsidian [[wikilink]] format
  python app.py stats                      # Show knowledge base statistics
"""

import argparse
import sys

from src.config import Config
from src.compiler import KnowledgeCompiler
from src.query_engine import QueryEngine
from src.linter import Linter
from src.export import export_html, export_pdf, export_markdown_bundle
from src.knowledge_graph import export_graph_json, export_graph_gexf, export_graph_csv
from src.obsidian_compat import convert_all_to_obsidian, convert_all_to_md, setup_obsidian_vault


def main():
    parser = argparse.ArgumentParser(
        description="karpathy-kb — Personal Knowledge Compiler",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # compile
    compile_parser = sub.add_parser("compile", help="Compile raw materials into wiki pages")
    compile_parser.add_argument("category", nargs="?", choices=["papers", "notes", "webclips"],
                                help="Limit to one category")
    compile_parser.add_argument("--incremental", "-i", action="store_true",
                                help="Only compile new or modified documents")

    # ask
    ask_parser = sub.add_parser("ask", help="Query the knowledge base")
    ask_parser.add_argument("question", help="Your question")

    # chat
    chat_parser = sub.add_parser("chat", help="Multi-turn chat session")
    chat_parser.add_argument("--continue", "-c", dest="session_file",
                             help="Continue a previous chat session (provide session file path)")

    # lint
    sub.add_parser("lint", help="Run health checks on the knowledge base")

    # stats
    sub.add_parser("stats", help="Show knowledge base statistics")

    # export
    export_parser = sub.add_parser("export", help="Export knowledge base")
    export_parser.add_argument("format", choices=["html", "pdf", "md"],
                               help="Export format")
    export_parser.add_argument("--output", "-o", help="Output file or directory path")

    # graph
    graph_parser = sub.add_parser("graph", help="Export knowledge graph")
    graph_parser.add_argument("--format", "-f", choices=["json", "gexf", "csv"],
                              default="json", help="Graph export format (default: json)")
    graph_parser.add_argument("--output", "-o", help="Output file path")

    # obsidian
    sub.add_parser("obsidian", help="Convert to Obsidian [[wikilink]] format")

    args = parser.parse_args()
    config = Config.from_env()

    if args.command == "compile":
        _cmd_compile(config, args.category, getattr(args, "incremental", False))
    elif args.command == "ask":
        _cmd_ask(config, args.question)
    elif args.command == "chat":
        _cmd_chat(config, getattr(args, "session_file", None))
    elif args.command == "lint":
        _cmd_lint(config)
    elif args.command == "stats":
        _cmd_stats(config)
    elif args.command == "export":
        _cmd_export(config, args.format, getattr(args, "output", None))
    elif args.command == "graph":
        _cmd_graph(config, getattr(args, "format", "json"), getattr(args, "output", None))
    elif args.command == "obsidian":
        _cmd_obsidian(config)


def _cmd_compile(config: Config, category: str | None, incremental: bool):
    mode = " (增量模式)" if incremental else ""
    cat = f" ({category})" if category else ""
    print(f"正在编译知识库{cat}{mode}...")
    compiler = KnowledgeCompiler(config)
    summary = compiler.compile_all(category, incremental=incremental)
    print(f"完成。概念：{summary['concepts_created']} 新建, {summary['concepts_updated']} 更新。")
    print(f"人物：{summary['people_created']} 新建, {summary['people_updated']} 更新。")
    print(f"文档：{summary['documents_processed']} 处理, {summary['documents_skipped']} 跳过。")
    if summary["errors"]:
        print(f"错误 ({len(summary['errors'])}):")
        for err in summary["errors"]:
            print(f"  - {err['file']}: {err['error']}")


def _cmd_ask(config: Config, question: str):
    engine = QueryEngine(config)
    result = engine.ask(question)
    print(result["answer"])
    usage = result.get("token_usage", {})
    if usage:
        print(f"\n---\nTokens: {usage.get('total', 0)} "
              f"(prompt: {usage.get('prompt', 0)}, completion: {usage.get('completion', 0)})")


def _cmd_chat(config: Config, session_file: str | None):
    engine = QueryEngine(config)
    if session_file:
        engine.continue_session(session_file)
    else:
        engine.chat()


def _cmd_lint(config: Config):
    linter = Linter(config)
    report = linter.run_all()
    print("=== 健康检查报告 ===\n")

    print(f"孤立页面（无入链）: {len(report['orphans'])}")
    for p in report["orphans"]:
        print(f"  - {p}")

    print(f"\n死链: {len(report['broken_links'])}")
    for b in report["broken_links"]:
        print(f"  - {b['from']} -> {b['to']} [{b['type']}]")

    print(f"\n争议检测: {len(report['conflicts'])}")
    for c in report["conflicts"]:
        if c["type"] == "explicit_conflict_section":
            print(f"  - [{c['page']}] 显式争议章节: {c['summary'][:100]}...")
        else:
            print(f"  - [{c['page']}] 潜在矛盾: '{c['keyword']}' -> [[{c.get('linked_page', '?')}]]")

    print(f"\n过期页面（>90天未更新）: {len(report['stale_pages'])}")
    for p in report["stale_pages"]:
        print(f"  - {p}")

    print(f"\n疑似重复页面: {len(report['duplicates'])}")
    for d in report["duplicates"]:
        print(f"  - {d['page1']} <-> {d['page2']}: {d['reason']}")

    print(f"\n缺少来源: {len(report['missing_sources'])}")
    for p in report["missing_sources"]:
        print(f"  - {p}")

    print(f"\n=== 统计 ===")
    for k, v in report["stats"].items():
        print(f"  {k}: {v}")


def _cmd_stats(config: Config):
    linter = Linter(config)
    stats = linter.get_stats()
    for k, v in stats.items():
        print(f"{k}: {v}")


def _cmd_export(config: Config, fmt: str, output: str | None):
    print(f"正在导出为 {fmt.upper()} 格式...")
    if fmt == "html":
        out_path = export_html(config, output)
        print(f"HTML站点已导出到: {out_path}")
    elif fmt == "pdf":
        out_path = export_pdf(config, output)
        print(f"PDF已导出到: {out_path}")
    elif fmt == "md":
        out_path = export_markdown_bundle(config, output)
        print(f"Markdown合集已导出到: {out_path}")


def _cmd_graph(config: Config, fmt: str, output: str | None):
    print(f"正在导出知识图谱（{fmt.upper()}格式）...")
    if fmt == "json":
        out_path = export_graph_json(config, output)
    elif fmt == "gexf":
        out_path = export_graph_gexf(config, output)
    elif fmt == "csv":
        out_path = export_graph_csv(config, output)
    print(f"图谱已导出到: {out_path}")


def _cmd_obsidian(config: Config):
    setup_obsidian_vault(config)
    convert_all_to_obsidian(config)
    print("已将所有Wiki页面转换为 Obsidian [[wikilink]] 格式。")


if __name__ == "__main__":
    main()
