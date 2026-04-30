"""Document loading and preprocessing for raw materials (papers, notes, webclips)."""

import json
import re
import tempfile
from pathlib import Path
from typing import Iterator

from src.config import Config


def list_raw_files(config: Config, category: str) -> list[Path]:
    """List all files in a raw category (papers/notes/webclips), recursively."""
    cat_dir = config.raw_dir / category
    if not cat_dir.exists():
        return []
    files = []
    for p in cat_dir.rglob("*"):
        if p.is_file() and not p.name.startswith(".") and ".obsidian" not in str(p):
            files.append(p)
    return sorted(files)


def read_file(filepath: Path) -> str:
    """Read a file with auto-detected encoding."""
    if filepath.suffix == ".pdf":
        return _read_pdf(filepath)
    try:
        return filepath.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return filepath.read_text(encoding="gbk")


def _read_pdf(filepath: Path, max_pages: int | None = None) -> str:
    """Extract text from a PDF (pymupdf text layer + OCR fallback for scanned pages).

    Args:
        filepath: Path to the PDF file.
        max_pages: Maximum pages to process (None = all pages).
                   OCR-heavy scanned PDFs are limited to 30 pages by default.
    """
    try:
        import fitz  # pymupdf
    except ImportError:
        raise RuntimeError(f"Cannot read PDF {filepath}: install pymupdf")

    doc = fitz.open(str(filepath))
    total_pages = doc.page_count
    is_scanned = False

    # Auto-detect: check first 3 pages for text content
    text_chars = sum(len(doc[i].get_text().strip()) for i in range(min(3, total_pages)))
    if text_chars < 100:
        is_scanned = True

    # Limit scanned PDFs to avoid hours of OCR
    if max_pages is None and is_scanned:
        max_pages = min(total_pages, 30)

    pages_to_process = range(min(max_pages or total_pages, total_pages))
    text_parts = []

    for i in pages_to_process:
        page = doc[i]
        page_text = page.get_text().strip()
        if len(page_text) > 50:
            text_parts.append(page_text)
        else:
            ocr_text = _ocr_page(page)
            if ocr_text.strip():
                text_parts.append(ocr_text.strip())

    doc.close()
    result = "\n\n".join(text_parts)

    if is_scanned and max_pages and total_pages > max_pages:
        result += (
            f"\n\n[注意：此PDF共{total_pages}页为扫描版，仅处理了前{max_pages}页。"
            f"如需更多内容请修改 max_pages 参数。]"
        )

    if len(result.strip()) < 50:
        raise RuntimeError(
            f"PDF {filepath.name} 无可提取文字。"
            f"请安装OCR依赖: pip install rapidocr-onnxruntime"
        )
    return result


def _ocr_page(page) -> str:
    """OCR a single PDF page via pymupdf pixmap + RapidOCR."""
    try:
        pix = page.get_pixmap(dpi=200)
        img_bytes = pix.tobytes("png")

        # Resize large images for OCR performance
        from PIL import Image
        import io
        import numpy as np
        img = Image.open(io.BytesIO(img_bytes))
        if max(img.size) > 1600:
            img.thumbnail((1600, 1600), Image.LANCZOS)
        img_np = np.array(img.convert("RGB"))

        # Try RapidOCR (lightweight, ONNX-based, good Chinese support)
        ocr = _get_rapidocr()
        if ocr:
            result, _ = ocr(img_np)
            if result:
                lines = [r[1] for r in result if r[1].strip()]
                if lines:
                    return "\n".join(lines)

        # Try EasyOCR as fallback
        easy = _get_easyocr()
        if easy:
            results = easy.readtext(img_np)
            lines = [r[1] for r in results if r[1].strip()]
            if lines:
                return "\n".join(lines)

        # Try pytesseract as last fallback
        tess = _get_tesseract()
        if tess:
            return tess.image_to_string(img, lang="chi_sim+eng") or ""
    except Exception:
        pass
    return ""


_rapidocr_instance = None


def _get_rapidocr():
    """Lazy-load RapidOCR singleton (lightweight, ONNX-based)."""
    global _rapidocr_instance
    if _rapidocr_instance is False:
        return None
    if _rapidocr_instance is not None:
        return _rapidocr_instance
    try:
        from rapidocr_onnxruntime import RapidOCR
        _rapidocr_instance = RapidOCR()
        return _rapidocr_instance
    except ImportError:
        _rapidocr_instance = False
        return None


_easyocr_instance = None


def _get_easyocr():
    """Lazy-load EasyOCR singleton (good for Chinese text)."""
    global _easyocr_instance
    if _easyocr_instance is False:
        return None
    if _easyocr_instance is not None:
        return _easyocr_instance
    try:
        import easyocr
        _easyocr_instance = easyocr.Reader(["ch_sim", "en"], gpu=False, verbose=False)
        return _easyocr_instance
    except ImportError:
        _easyocr_instance = False
        return None


_tesseract_instance = None


def _get_tesseract():
    """Lazy-load pytesseract singleton."""
    global _tesseract_instance
    if _tesseract_instance is False:
        return None
    if _tesseract_instance is not None:
        return _tesseract_instance
    try:
        import pytesseract
        _tesseract_instance = pytesseract
        return _tesseract_instance
    except ImportError:
        _tesseract_instance = False
        return None


def chunk_text(text: str, config: Config) -> list[dict]:
    """Split text into overlapping chunks with metadata."""
    paragraphs = re.split(r"\n\s*\n", text)
    chunks = []
    current = ""
    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        if len(current) + len(para) <= config.chunk_size:
            current += para + "\n\n"
        else:
            if current:
                chunks.append({"text": current.strip(), "length": len(current)})
            current = para + "\n\n"
    if current.strip():
        chunks.append({"text": current.strip(), "length": len(current)})
    return chunks


def ingest_all(config: Config, category: str | None = None,
               skip_errors: bool = True) -> Iterator[dict]:
    """Yield all documents from raw/ as {path, text, category, chunks} dicts.

    Args:
        config: App configuration.
        category: Limit to one category (papers/notes/webclips).
        skip_errors: If True, log errors and continue; if False, raise.
    """
    categories = [category] if category else ["papers", "notes", "webclips"]
    for cat in categories:
        for filepath in list_raw_files(config, cat):
            try:
                text = read_file(filepath)
            except RuntimeError as e:
                if skip_errors:
                    import sys
                    print(f"  [跳过] {filepath.name}: {e}", file=sys.stderr)
                    continue
                raise
            yield {
                "path": str(filepath.relative_to(config.raw_dir)),
                "category": cat,
                "text": text,
                "chunks": chunk_text(text, config),
            }


def _dedupe_title(title: str) -> str:
    """Normalize a title for deduplication keys."""
    return re.sub(r"\s+", " ", title.lower()).strip().rstrip(".")
