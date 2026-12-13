"""Generate a SYNTHETIC evidence folder for testing and benchmarking ForensicX.

All content is made up. The set includes:
  * text, log, CSV and JSON files with planted investigation keywords
  * DOCX and PDF documents (real, parseable structure) with keywords
  * PNG, JPEG, GIF and ZIP files with valid signatures and random bodies
  * exact duplicates, so duplicate detection has something to find
  * files whose extension lies about their content (extension mismatch)
  * modification times spread over 2025-2026, for the timeline

Usage:
    python scripts/generate_evidence.py --out sample_evidence --files 600 --size-mb 500
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import os
import random
import shutil
import struct
import zipfile
import zlib

KEYWORDS = ["password", "bitcoin", "confidential", "wire transfer", "offshore", "invoice", "admin"]
NAMES = ["A. Rahman", "J. Doe", "M. Khan", "S. Lee", "R. Patel", "T. Nguyen", "L. Garcia"]
WORDS = ("the of and to in is for on with as by at from this that report meeting project server "
         "account update schedule data network access user file system review payment client office "
         "record backup storage email phone travel budget quarter contract vendor shipment").split()


def sentence(rng: random.Random, kw_chance: float = 0.08) -> str:
    words = [rng.choice(WORDS) for _ in range(rng.randint(8, 18))]
    if rng.random() < kw_chance:
        words.insert(rng.randint(0, len(words)), rng.choice(KEYWORDS))
    return " ".join(words).capitalize() + "."


def text_blob(rng: random.Random, target: int) -> str:
    out, size = [], 0
    while size < target:
        s = sentence(rng)
        out.append(s)
        size += len(s) + 1
    return "\n".join(out)


def log_blob(rng: random.Random, target: int, base: dt.datetime) -> str:
    out, size, t = [], 0, base
    events = ["login success", "login failed", "file accessed", "usb connected", "admin privilege granted",
              "password changed", "vpn connected", "file deleted", "outbound transfer 2.3MB", "process started"]
    while size < target:
        t += dt.timedelta(seconds=rng.randint(1, 600))
        line = f"{t.isoformat()} host-{rng.randint(1, 20):02d} user{rng.randint(1, 40)} {rng.choice(events)}"
        out.append(line)
        size += len(line) + 1
    return "\n".join(out)


def csv_blob(rng: random.Random, rows: int) -> str:
    lines = ["date,account,counterparty,amount,memo"]
    for _ in range(rows):
        memo = rng.choice(["invoice", "salary", "wire transfer", "refund", "bitcoin purchase", "consulting", "rent"])
        lines.append(f"2025-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d},ACC{rng.randint(1000, 9999)},"
                     f"{rng.choice(NAMES)},{rng.uniform(10, 90000):.2f},{memo}")
    return "\n".join(lines)


def make_docx(text: str) -> bytes:
    paras = "".join(
        f'<w:p><w:r><w:t xml:space="preserve">{line.replace("&", "&amp;").replace("<", "&lt;")}</w:t></w:r></w:p>'
        for line in text.splitlines())
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f'<w:body>{paras}</w:body></w:document>')
    ct = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)
    return buf.getvalue()


def make_pdf(lines: list[str]) -> bytes:
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = ["BT /F1 11 Tf 50 780 Td 14 TL"]
    for ln in lines[:50]:
        content.append(f"({esc(ln[:95])}) Tj T*")
    content.append("ET")
    stream = "\n".join(content).encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n".encode() + o + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def make_png(rng: random.Random, size: int) -> bytes:
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", 1024, 768, 8, 2, 0, 0, 0)
    body = rng.randbytes(max(64, size - 64))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", body) + chunk(b"IEND", b"")


def make_jpeg(rng: random.Random, size: int) -> bytes:
    return b"\xFF\xD8\xFF\xE0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + rng.randbytes(max(64, size - 24)) + b"\xFF\xD9"


def make_gif(rng: random.Random, size: int) -> bytes:
    return b"GIF89a" + struct.pack("<HH", 640, 480) + b"\xF7\x00\x00" + rng.randbytes(max(64, size - 14)) + b";"


def make_zip(rng: random.Random, size: int) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.writestr("archive/data.bin", rng.randbytes(max(64, size - 200)))
        z.writestr("archive/notes.txt", "backup archive - confidential")
    return buf.getvalue()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="sample_evidence")
    ap.add_argument("--files", type=int, default=600)
    ap.add_argument("--size-mb", type=int, default=500, help="approximate total size")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()

    rng = random.Random(a.seed)
    if os.path.exists(a.out):
        shutil.rmtree(a.out)
    folders = ["documents", "logs", "financial", "images", "archives", "mail", "misc"]
    for f in folders:
        os.makedirs(os.path.join(a.out, f), exist_ok=True)

    budget = a.size_mb * 1024 * 1024
    n = a.files
    # binary media carries most of the bytes; text stays realistic in size
    n_media = int(n * 0.35)
    media_each = int(budget * 0.85 / max(1, n_media))
    base_time = dt.datetime(2025, 1, 1, 8, 0, 0)
    span = (dt.datetime(2026, 11, 30) - base_time).total_seconds()

    created: list[str] = []
    for i in range(n):
        kind = rng.random()
        if i < n_media:
            sz = int(media_each * rng.uniform(0.3, 1.7))
            t = rng.choice(["png", "jpg", "gif", "zip"])
            data = {"png": make_png, "jpg": make_jpeg, "gif": make_gif, "zip": make_zip}[t](rng, sz)
            folder = "archives" if t == "zip" else "images"
            name = f"{'IMG' if folder == 'images' else 'backup'}_{i:04d}.{t}"
        elif kind < 0.25:
            data = text_blob(rng, rng.randint(2_000, 120_000)).encode()
            folder, name = "documents", f"note_{i:04d}.txt"
        elif kind < 0.45:
            data = log_blob(rng, rng.randint(10_000, 400_000), base_time + dt.timedelta(days=rng.randint(0, 600))).encode()
            folder, name = "logs", f"{rng.choice(['auth', 'system', 'vpn', 'firewall'])}_{i:04d}.log"
        elif kind < 0.60:
            data = csv_blob(rng, rng.randint(50, 3000)).encode()
            folder, name = "financial", f"ledger_{i:04d}.csv"
        elif kind < 0.75:
            data = make_docx(text_blob(rng, rng.randint(1_000, 30_000)))
            folder, name = "documents", f"memo_{i:04d}.docx"
        elif kind < 0.87:
            data = make_pdf(text_blob(rng, 4_000).splitlines())
            folder, name = "documents", f"statement_{i:04d}.pdf"
        else:
            msg = (f"From: {rng.choice(NAMES)}\nTo: {rng.choice(NAMES)}\nSubject: {sentence(rng, 0.5)}\n\n"
                   + text_blob(rng, rng.randint(500, 8_000)))
            data = msg.encode()
            folder, name = "mail", f"message_{i:04d}.eml"
        path = os.path.join(a.out, folder, name)
        with open(path, "wb") as f:
            f.write(data)
        created.append(path)

    # duplicates: exact copies under new names (about 6%)
    dup_count = max(3, n // 16)
    for j in range(dup_count):
        src = rng.choice(created)
        base, ext = os.path.splitext(os.path.basename(src))
        dst = os.path.join(a.out, "misc", f"copy_of_{base}_{j}{ext}")
        shutil.copyfile(src, dst)
        created.append(dst)

    # extension mismatches: real content behind a misleading extension
    disguises = [(make_png(rng, 50_000), "holiday_notes.txt"),
                 (make_pdf(["bank account list", "password: hunter2"]), "vacation_photo.jpg"),
                 (b"MZ\x90\x00" + rng.randbytes(40_000), "invoice_2025.pdf"),
                 (make_zip(rng, 80_000), "family.png"),
                 (make_jpeg(rng, 30_000), "report_final.docx")]
    for data, name in disguises:
        p = os.path.join(a.out, "misc", name)
        with open(p, "wb") as f:
            f.write(data)
        created.append(p)

    # spread the timestamps for the timeline
    for p in created:
        mt = base_time.timestamp() + rng.uniform(0, span)
        at = mt + rng.uniform(0, 86_400 * 20)
        os.utime(p, (at, mt))

    total = sum(os.path.getsize(p) for p in created)
    print(f"Generated {len(created)} files, {total / 1048576:.1f} MiB in '{a.out}' "
          f"({dup_count} duplicates, {len(disguises)} extension mismatches)")


if __name__ == "__main__":
    main()
