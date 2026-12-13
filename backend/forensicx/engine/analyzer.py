"""Per-file forensic analysis in Python. The sequential and MPI engines use it.

It produces the same record layout as native/forensic_omp.cpp, so any engine's
results can be merged and compared:

    {path, size, created, modified, accessed, sha256, signature,
     text_status, hits:[{keyword,count,snippets}], error, ms}

Evidence is opened read-only and is never written.
"""
from __future__ import annotations

import hashlib
import os
import re
import time
import zipfile

from .signatures import HEADER_BYTES, detect_signature

READ_BUF = 1 << 20
MAX_TEXT_SCAN = 64 * 1024 * 1024
MAX_SNIPPETS = 3
SNIPPET_CTX = 60

_WS = re.compile(rb"[\r\n\t ]+")


def _snippet(data: bytes, pos: int, klen: int) -> str:
    a = max(0, pos - SNIPPET_CTX)
    b = min(len(data), pos + klen + SNIPPET_CTX)
    chunk = _WS.sub(b" ", data[a:b])
    chunk = bytes(c for c in chunk if c >= 0x20)
    return chunk.decode("utf-8", errors="ignore")


def scan_keywords(data: bytes, keywords_lower: list[bytes]) -> list[dict]:
    """Case-insensitive (ASCII) search, the same as the C++ engine."""
    lower = data.lower()
    hits = []
    for kw in keywords_lower:
        if not kw:
            continue
        count = 0
        snippets: list[str] = []
        pos = lower.find(kw)
        while pos != -1:
            count += 1
            if len(snippets) < MAX_SNIPPETS:
                snippets.append(_snippet(data, pos, len(kw)))
            pos = lower.find(kw, pos + len(kw))
        if count:
            hits.append({"keyword": kw.decode("utf-8", "ignore"), "count": count, "snippets": snippets})
    return hits


# ------------------------------------------------------------- documents
def extract_docx_text(path: str) -> bytes:
    """Text of a DOCX file (word/document.xml), read with the standard library only."""
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    xml = re.sub(rb"</w:p>", b"\n", xml)
    text = re.sub(rb"<[^>]+>", b"", xml)
    for ent, ch in ((b"&amp;", b"&"), (b"&lt;", b"<"), (b"&gt;", b">"), (b"&quot;", b'"'), (b"&apos;", b"'")):
        text = text.replace(ent, ch)
    return text


def extract_pdf_text(path: str) -> bytes:
    try:
        from pypdf import PdfReader  # optional dependency
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("pypdf not installed") from e
    reader = PdfReader(path)
    parts = []
    for page in reader.pages:
        parts.append(page.extract_text() or "")
    return "\n".join(parts).encode("utf-8", "ignore")


def document_kind(signature: str, ext: str) -> str | None:
    ext = ext.lower().lstrip(".")
    if signature == "pdf":
        return "pdf"
    if signature == "zip" and ext == "docx":
        return "docx"
    return None


def search_document(record: dict, ext: str, keywords_lower: list[bytes]) -> None:
    """Search DOCX and PDF evidence, whose text has to be extracted first."""
    kind = document_kind(record.get("signature", ""), ext)
    if kind is None or not keywords_lower:
        return
    try:
        data = extract_docx_text(record["path"]) if kind == "docx" else extract_pdf_text(record["path"])
        record["hits"] = scan_keywords(data, keywords_lower)
        record["text_status"] = f"searched_{kind}"
    except Exception as e:  # corrupt or encrypted document
        record["text_status"] = "extract_failed"
        record["text_error"] = f"{kind.upper()} text extraction failed: {e}"[:300]


# ------------------------------------------------------------- per file
def analyze_file(path: str, keywords_lower: list[bytes]) -> dict:
    t0 = time.perf_counter()
    rec: dict = {"path": path, "size": 0, "created": 0.0, "modified": 0.0, "accessed": 0.0,
                 "sha256": "", "signature": "", "text_status": "skipped", "hits": [], "error": None}
    try:
        st = os.stat(path)
        rec["size"] = st.st_size
        rec["created"] = float(getattr(st, "st_birthtime", st.st_ctime))
        rec["modified"] = float(st.st_mtime)
        rec["accessed"] = float(st.st_atime)

        h = hashlib.sha256()
        keep_text = bool(keywords_lower) and st.st_size <= MAX_TEXT_SCAN
        text_parts: list[bytes] = []
        is_text = False
        first = True
        with open(path, "rb", buffering=0) as f:  # read-only
            while True:
                block = f.read(READ_BUF)
                if not block:
                    break
                h.update(block)
                if first:
                    rec["signature"] = detect_signature(block[:HEADER_BYTES])
                    is_text = rec["signature"] == "text"
                    first = False
                if is_text and keep_text:
                    text_parts.append(block)
        if first:
            rec["signature"] = "empty"
        rec["sha256"] = h.hexdigest()

        if not keywords_lower:
            rec["text_status"] = "skipped"
        elif not is_text:
            rec["text_status"] = "not_text"
        elif not keep_text:
            rec["text_status"] = "too_large"
        else:
            rec["text_status"] = "searched"
            rec["hits"] = scan_keywords(b"".join(text_parts), keywords_lower)

        if rec["text_status"] == "not_text":
            search_document(rec, os.path.splitext(path)[1], keywords_lower)
    except Exception as e:
        rec["error"] = f"{type(e).__name__}: {e}"[:300]
    rec["ms"] = (time.perf_counter() - t0) * 1000.0
    return rec


def hash_file(path: str) -> str | None:
    h = hashlib.sha256()
    try:
        with open(path, "rb", buffering=0) as f:
            while True:
                b = f.read(READ_BUF)
                if not b:
                    break
                h.update(b)
        return h.hexdigest()
    except OSError:
        return None


def prepare_keywords(keywords: list[str]) -> list[bytes]:
    out = []
    for k in keywords:
        k = k.strip()
        if k:
            out.append(k.encode("utf-8").lower())
    return list(dict.fromkeys(out))
