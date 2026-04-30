"""Long-context QA engine — answers questions using the full wiki as context.

Strategy: gather all relevant wiki pages, concatenate into a single prompt,
and let the LLM reason over everything. No chunking/retrieval needed for
knowledge bases under ~100K tokens.

Supports:
  - Single-shot Q&A
  - Multi-session chat with persistent history
  - Keyword search
"""

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from openai import OpenAI

from src.config import Config


SYSTEM_PROMPT = """你是一个知识渊博的助手，可以访问个人Wiki知识库。
请仅使用下面提供的上下文来回答用户的问题。
使用 `[页面名称]` 标记引用具体的Wiki页面。
如果上下文中没有足够的信息，请明确说明。

上下文：
---
{context}
---"""

CHAT_SYSTEM_PROMPT = """你是一个知识渊博的助手，可以访问个人Wiki知识库。
请仅使用下面提供的上下文来回答用户的问题。
使用 `[页面名称]` 标记引用具体的Wiki页面。
如果上下文中没有足够的信息，请明确说明。

## 对话历史
{history}

## 知识库上下文
---
{context}
---"""


def _tokenize_query(text: str) -> set[str]:
    """Split a query into search tokens. Handles both CJK and space-delimited text.

    For CJK characters (Chinese/Japanese/Korean), generates overlapping bigrams
    so that "持久化驻留" yields {"持久", "久化", "化驻", "驻留"}.
    For ASCII text, splits on whitespace as usual.
    """
    tokens = set()
    # Space-split for English/ASCII tokens
    for token in text.split():
        tokens.add(token)
    # Find runs of CJK characters and generate bigrams
    cjk_run: list[str] = []
    for ch in text:
        if re.search(r"[一-鿿㐀-䶿豈-﫿]", ch):
            cjk_run.append(ch)
        else:
            _flush_cjk(cjk_run, tokens)
    _flush_cjk(cjk_run, tokens)
    return tokens


def _flush_cjk(run: list[str], tokens: set[str]):
    """Generate bigrams from a CJK character run and clear the list."""
    for i in range(len(run) - 1):
        tokens.add(run[i] + run[i + 1])
    run.clear()


class QueryEngine:
    """Long-context QA over the compiled wiki."""

    def __init__(self, config: Config | None = None):
        self.config = config or Config.from_env()
        self.client = OpenAI(
            api_key=self.config.llm_api_key,
            base_url=self.config.llm_base_url,
            timeout=self.config.llm_timeout,
        )

    def ask(self, question: str, max_pages: int = 20) -> dict:
        """Answer a question using the full wiki as context.

        Returns a dict with keys: answer, pages_consulted, token_usage.
        """
        context = self._build_context(question, max_pages)
        if not context.strip():
            return {
                "answer": "未找到相关的Wiki页面。请先编译一些原始资料（运行 `python app.py compile`）。",
                "pages_consulted": [],
                "token_usage": {},
            }

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT.format(context=context)},
            {"role": "user", "content": question},
        ]

        response = self.client.chat.completions.create(
            model=self.config.llm_model,
            messages=messages,
            max_tokens=self.config.llm_max_tokens,
            temperature=0.3,
        )

        return {
            "answer": response.choices[0].message.content or "",
            "pages_consulted": self._list_pages(),
            "token_usage": {
                "prompt": response.usage.prompt_tokens if response.usage else 0,
                "completion": response.usage.completion_tokens if response.usage else 0,
                "total": response.usage.total_tokens if response.usage else 0,
            },
        }

    # ------------------------------------------------------------------
    # Multi-session chat
    # ------------------------------------------------------------------

    def chat(self):
        """Start an interactive multi-turn chat session with history persistence."""
        session_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        session_file = self.config.sessions_dir / f"chat_{session_id}.json"
        history: list[dict] = []

        print("多轮对话模式（输入 /quit 退出, /save 保存, /history 查看历史）")
        print(f"会话ID: {session_id}\n")

        while True:
            try:
                question = input("你: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n对话结束。")
                break

            if not question:
                continue
            if question == "/quit":
                self._save_session(session_file, history)
                print(f"对话已保存到 {session_file}")
                break
            if question == "/save":
                self._save_session(session_file, history)
                print(f"对话已保存到 {session_file}")
                continue
            if question == "/history":
                self._print_history(history)
                continue

            context = self._build_context(question, max_pages=20)
            history_str = self._format_history(history[-6:])  # Last 6 turns

            messages = [
                {"role": "system", "content": CHAT_SYSTEM_PROMPT.format(
                    history=history_str or "（无历史）",
                    context=context,
                )},
                {"role": "user", "content": question},
            ]

            response = self.client.chat.completions.create(
                model=self.config.llm_model,
                messages=messages,
                max_tokens=self.config.llm_max_tokens,
                temperature=0.3,
            )

            answer = response.choices[0].message.content or ""
            print(f"\n助手: {answer}\n")

            history.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "question": question,
                "answer": answer,
            })

    def _format_history(self, history: list[dict]) -> str:
        """Format recent chat history for prompt inclusion."""
        if not history:
            return ""
        lines = []
        for h in history:
            lines.append(f"用户: {h['question']}")
            lines.append(f"助手: {h['answer'][:500]}")
            lines.append("")
        return "\n".join(lines)

    def _print_history(self, history: list[dict]):
        """Print the current session's chat history."""
        if not history:
            print("（暂无对话历史）")
            return
        for i, h in enumerate(history, 1):
            print(f"\n--- 第{i}轮 ---")
            print(f"问: {h['question']}")
            print(f"答: {h['answer'][:300]}{'...' if len(h['answer']) > 300 else ''}")

    def load_session(self, session_file: str) -> list[dict]:
        """Load a previous chat session."""
        path = Path(session_file)
        if not path.exists():
            path = self.config.sessions_dir / session_file
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return []

    def continue_session(self, session_file: str):
        """Continue a previous chat session."""
        history = self.load_session(session_file)
        session_id = Path(session_file).stem.replace("chat_", "")
        if history:
            print(f"已加载会话 {session_id}，共 {len(history)} 轮对话")
            self._print_history(history)

        while True:
            try:
                question = input("\n你: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n对话结束。")
                break

            if not question:
                continue
            if question == "/quit":
                self._save_session(Path(session_file) if Path(session_file).exists()
                                   else self.config.sessions_dir / f"chat_{session_id}.json",
                                   history)
                break
            if question == "/history":
                self._print_history(history)
                continue

            context = self._build_context(question, max_pages=20)
            history_str = self._format_history(history[-6:])

            messages = [
                {"role": "system", "content": CHAT_SYSTEM_PROMPT.format(
                    history=history_str or "（无历史）",
                    context=context,
                )},
                {"role": "user", "content": question},
            ]

            response = self.client.chat.completions.create(
                model=self.config.llm_model,
                messages=messages,
                max_tokens=self.config.llm_max_tokens,
                temperature=0.3,
            )

            answer = response.choices[0].message.content or ""
            print(f"\n助手: {answer}\n")

            history.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "question": question,
                "answer": answer,
            })

    def _save_session(self, path: Path, history: list[dict]):
        self.config.sessions_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------
    # Context building & search
    # ------------------------------------------------------------------

    def _build_context(self, question: str, max_pages: int) -> str:
        """Aggregate relevant wiki content. Simple keyword-based selection for MVP."""
        entries = []

        for md_file in sorted(self.config.concepts_dir.glob("*.md")):
            text = md_file.read_text(encoding="utf-8")
            entries.append((md_file.name, text))

        for md_file in sorted(self.config.people_dir.glob("*.md")):
            text = md_file.read_text(encoding="utf-8")
            entries.append((md_file.name, text))

        if not entries:
            return ""

        query_words = _tokenize_query(question)
        scored = []
        for name, text in entries:
            score = sum(1 for w in query_words if w in text.lower())
            scored.append((score, name, text))
        scored.sort(key=lambda x: x[0], reverse=True)

        selected = scored[:max_pages]

        parts = []
        for _, name, text in selected:
            parts.append(f"## [{name}]\n\n{text[:3000]}\n")
        return "\n---\n".join(parts)

    def _list_pages(self) -> list[str]:
        pages = []
        pages.extend(md.name for md in sorted(self.config.concepts_dir.glob("*.md")))
        pages.extend(md.name for md in sorted(self.config.people_dir.glob("*.md")))
        return pages

    def search(self, keyword: str) -> list[dict]:
        """Quick keyword search across all wiki pages."""
        results = []
        for directory in [self.config.concepts_dir, self.config.people_dir]:
            for md_file in sorted(directory.glob("*.md")):
                text = md_file.read_text(encoding="utf-8")
                if keyword.lower() in text.lower():
                    lines = text.split("\n")
                    matches = [line.strip() for line in lines if keyword.lower() in line.lower()]
                    results.append({
                        "page": md_file.stem,
                        "file": md_file.name,
                        "matches": matches[:5],
                    })
        return results
