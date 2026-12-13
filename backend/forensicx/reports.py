"""Investigation reports: PDF (ReportLab) and CSV exports."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json

from reportlab.graphics.charts.barcharts import HorizontalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from . import db
from .services import MODE_LABEL

INK = colors.HexColor("#0f172a")
MUTED = colors.HexColor("#64748b")
ACCENT = colors.HexColor("#0e7490")
RULE = colors.HexColor("#cbd5e1")
ALERT = colors.HexColor("#b91c1c")


def fmt_ts(ts) -> str:
    if not ts:
        return "-"
    try:
        return dt.datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M:%S")
    except (OverflowError, OSError, ValueError):
        return "-"


def fmt_size(n) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


# --------------------------------------------------------------- data access
def report_data(case_id: int) -> dict:
    case = db.row("SELECT * FROM cases WHERE id=?", (case_id,))
    files = db.rows("SELECT * FROM evidence WHERE case_id=? ORDER BY rel_path", (case_id,))
    dup_groups = db.rows("""SELECT sha256, COUNT(*) n, SUM(size) bytes FROM evidence
                            WHERE case_id=? AND sha256 IS NOT NULL GROUP BY sha256 HAVING n>1 ORDER BY n DESC""",
                         (case_id,))
    dups = []
    for g in dup_groups:
        members = [f for f in files if f["sha256"] == g["sha256"]]
        dups.append({**g, "files": members})
    hits = db.rows("""SELECT k.keyword, k.count, k.snippets, e.rel_path, e.name FROM keyword_hits k
                      JOIN evidence e ON e.id=k.evidence_id WHERE k.case_id=? ORDER BY k.keyword, k.count DESC""",
                   (case_id,))
    runs = db.rows("SELECT * FROM runs WHERE case_id=? AND benchmark_id IS NULL AND status='done' ORDER BY id DESC LIMIT 10",
                   (case_id,))
    benchmark = db.row("SELECT * FROM benchmarks WHERE case_id=? AND status='done' ORDER BY id DESC LIMIT 1", (case_id,))
    if benchmark:
        benchmark["results"] = json.loads(benchmark["results"] or "[]")
    from .forensics import carve_label, hash_matches
    devices = db.rows("SELECT * FROM devices WHERE case_id=? ORDER BY id", (case_id,))
    for v in devices:
        v["files"] = sum(1 for f in files if f.get("device_id") == v["id"])
    custody = db.rows("""SELECT c.*, d.label device FROM custody c LEFT JOIN devices d ON d.id=c.device_id
                         WHERE c.case_id=? ORDER BY c.ts, c.id""", (case_id,))
    images = db.rows("""SELECT i.*, d.label device FROM disk_images i LEFT JOIN devices d ON d.id=i.device_id
                        WHERE i.case_id=? ORDER BY i.id""", (case_id,))
    artifacts = db.rows("""SELECT a.*, dv.label device FROM artifacts a JOIN evidence e ON e.id=a.evidence_id
                           LEFT JOIN devices dv ON dv.id=e.device_id WHERE a.case_id=? ORDER BY a.ts IS NULL, a.ts""", (case_id,))
    photos = db.rows("""SELECT x.*, e.rel_path FROM exif x JOIN evidence e ON e.id=x.evidence_id
                        WHERE x.case_id=? ORDER BY x.taken""", (case_id,))
    # latest carving benchmark (one row per configuration), else the latest normal carving runs
    cr = db.rows("SELECT * FROM carve_runs WHERE case_id=? ORDER BY id DESC LIMIT 40", (case_id,))
    bench = [r for r in cr if r["benchmark"]]
    chosen, seen = [], set()
    for r in (bench or cr):
        key = (r["mode"], r["processes"], r["threads"])
        if key not in seen:
            seen.add(key)
            chosen.append({**r, "label": carve_label(r)})
    order = {"sequential": 0, "openmp": 1, "mpi": 2, "hybrid": 3}
    chosen.sort(key=lambda r: (order[r["mode"]], r["units"] or 0))
    used = {m["hashset_id"] for m in hash_matches(case_id)}
    return {"case": case, "files": files, "duplicates": dups, "hits": hits, "runs": runs, "benchmark": benchmark,
            "devices": devices, "custody": custody, "images": images, "artifacts": artifacts, "photos": photos,
            "carve_runs": chosen, "hash_matches": hash_matches(case_id),
            "hashsets": db.rows("SELECT * FROM hashsets WHERE id IN (%s)" % ",".join(str(i) for i in used)) if used else []}


# ------------------------------------------------------------------------ PDF
def _table(data, widths, header_bg=INK, zebra=True, font_size=7.5):
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", font_size),
        ("FONT", (0, 1), (-1, -1), "Helvetica", font_size),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 0), (-1, 0), header_bg),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if zebra:
        for i in range(1, len(data)):
            if i % 2 == 0:
                style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f1f5f9")))
    t.setStyle(TableStyle(style))
    return t


def build_pdf(case_id: int, user: str, organization: str) -> bytes:
    d = report_data(case_id)
    case, files = d["case"], d["files"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=18 * mm,
                            bottomMargin=16 * mm, title=f"ForensicX report - {case['name']}", author=user)
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=18, textColor=INK, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12, textColor=ACCENT,
                        spaceBefore=10, spaceAfter=5)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=9, leading=12, textColor=INK)
    small = ParagraphStyle("s", parent=body, fontSize=7, leading=9, textColor=MUTED)
    cell = ParagraphStyle("c", parent=body, fontSize=7, leading=8.5, alignment=TA_LEFT)

    def P(text, st=cell):
        return Paragraph(str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), st)

    section = [0]

    def H(title):
        section[0] += 1
        return Paragraph(f"{section[0]}. {title}", h2)

    analysed = [f for f in files if f["sha256"]]
    integ = {s: sum(1 for f in files if f["integrity_status"] == s) for s in ("verified", "modified", "missing", "pending")}
    mism = [f for f in files if f["mismatch"]]
    dup_extra = sum(g["n"] - 1 for g in d["duplicates"])
    unsearchable = [f for f in files if f["text_status"] in ("not_text", "too_large", "extract_failed")]
    bad_hash = [m for m in d["hash_matches"] if m["kind"] == "known_bad"]

    story = [
        Paragraph("ForensicX · Digital Forensics Investigation Report", small),
        Paragraph(case["name"], h1),
        Paragraph(f"{organization} &nbsp;·&nbsp; Generated {dt.datetime.now():%Y-%m-%d %H:%M} by {user}", small),
        Spacer(1, 6),
    ]
    meta = [["Case ID", f"#{case['id']}", "Investigator", case.get("investigator") or "-"],
            ["Created", fmt_ts(case["created_at"]), "Devices seized", str(len(d["devices"]))],
            ["FIR / reference", case.get("fir_number") or "-", "Case type", case.get("case_type") or "-"],
            ["Offence", P(case.get("offence") or "-"), "Court", P(case.get("court") or "-")],
            ["Complainant", P(case.get("complainant") or "-"), "Suspect", P(case.get("suspect") or "-")],
            ["Incident date", case.get("incident_date") or "-", "Status", case.get("status") or "-"]]
    t = Table(meta, colWidths=[28 * mm, 60 * mm, 28 * mm, 62 * mm])
    t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 8), ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 8),
                           ("FONT", (2, 0), (2, -1), "Helvetica-Bold", 8), ("TEXTCOLOR", (0, 0), (-1, -1), INK),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [t]
    if case.get("description"):
        story += [Spacer(1, 4), Paragraph(case["description"], body)]

    # summary
    story += [H("Executive summary")]
    summary = [["Metric", "Value"],
               ["Total evidence files", f"{len(files)} ({fmt_size(sum(f['size'] or 0 for f in files))})"],
               ["Successfully analysed", str(len(analysed))],
               ["Integrity verified / modified / missing", f"{integ['verified']} / {integ['modified']} / {integ['missing']}"],
               ["Duplicate groups (redundant copies)", f"{len(d['duplicates'])} ({dup_extra})"],
               ["Files with keyword hits", str(len({h['rel_path'] for h in d['hits']}))],
               ["Extension / signature mismatches", str(len(mism))],
               ["Files not keyword-searchable", str(len(unsearchable))],
               ["Known-bad hash set matches", str(len(bad_hash))],
               ["Deleted files recovered by carving", str(sum(1 for f in files if f.get("source") == "carved"))],
               ["Device artifacts extracted", str(len(d["artifacts"]))],
               ["Photos with GPS position", str(sum(1 for x in d["photos"] if x["lat"] is not None))]]
    if d["runs"]:
        r = d["runs"][0]
        summary.append(["Latest analysis", f"{MODE_LABEL.get(r['mode'], r['mode'])} · {r['processing_s']:.3f} s · {fmt_ts(r['finished_at'])}"])
    story.append(_table(summary, [80 * mm, 98 * mm], zebra=True, font_size=8.5))


    # seized devices and custody
    story += [H("Seized devices and chain of custody")]
    if d["devices"]:
        data = [["Device", "Type / make / model", "Serial", "Seal no.", "Seized (by / from / where)", "Files"]]
        for v in d["devices"]:
            data.append([P(v["label"]), P(" / ".join(x for x in (v["device_type"], v["make"], v["model"]) if x) or "-"),
                         P(v["serial"] or "-"), P(v["seal_number"] or "-"),
                         P(f"{v['seized_at'] or ''} {v['seized_by'] or '-'} / {v['seized_from'] or '-'} / {v['seizure_location'] or '-'}"),
                         str(v["files"])])
        story.append(_table(data, [32 * mm, 34 * mm, 26 * mm, 16 * mm, 58 * mm, 12 * mm]))
        story.append(Spacer(1, 4))
        data = [["Time", "Device", "Action", "From", "To", "Purpose", "Recorded by"]]
        for c in d["custody"]:
            data.append([fmt_ts(c["ts"]), P(c["device"] or "-"), c["action"], P(c["from_person"]), P(c["to_person"]),
                         P(c["purpose"]), c["user"]])
        story.append(_table(data, [26 * mm, 30 * mm, 16 * mm, 26 * mm, 28 * mm, 32 * mm, 20 * mm]))
    else:
        story.append(Paragraph("No seized devices were recorded for this case.", body))
    for im in d["images"]:
        story.append(Spacer(1, 3))
        story.append(Paragraph(f"Disk image <b>{im['path']}</b> ({fmt_size(im['size'])}, device {im['device'] or '-'}): "
                               f"acquisition SHA-256 {im['sha256']}; verification {(im['integrity_status'] or 'pending').upper()}"
                               f"{' ' + im['verify_sha256'] if im['verify_sha256'] else ''}.", small))

    # hash sets
    story += [H("Hash set comparison")]
    if d["hash_matches"]:
        story.append(Paragraph(f"Every file's SHA-256 was compared with the imported hash sets "
                               f"({', '.join(h['name'] + ' (' + h['kind'].replace('_', '-') + ')' for h in d['hashsets'])}). "
                               "Known-bad matches identify previously catalogued illegal, malicious or stolen content; "
                               "known-good matches identify standard files that need no review.", body))
        story.append(Spacer(1, 4))
        data = [["Set", "File", "SHA-256", "Description"]]
        for m in d["hash_matches"]:
            data.append([("KNOWN BAD" if m["kind"] == "known_bad" else "known good"), P(m["rel_path"]), P(m["sha256"]), P(m["description"] or "")])
        story.append(_table(data, [20 * mm, 56 * mm, 56 * mm, 46 * mm], header_bg=ALERT if bad_hash else INK))
    else:
        story.append(Paragraph("No file matched an imported hash set." if d["hashsets"] else "No hash sets were imported.", body))

    # carving
    carved = [f for f in files if f.get("source") == "carved"]
    story += [H("Recovered deleted files (file carving)")]
    if carved:
        story.append(Paragraph("Deleted files were recovered from the raw disk image by signature-based carving: the image "
                               "was scanned for file headers, each candidate's internal structure was validated, and the "
                               "byte range was copied out. The image itself was never modified.", body))
        story.append(Spacer(1, 4))
        data = [["Recovered file", "Offset in image", "Type", "Size", "SHA-256"]]
        for f in carved:
            data.append([P(f["name"]), f"{f['carved_offset']:,}", P(f["type_desc"] or f["ext"]), fmt_size(f["size"]), P(f["sha256"] or f["ingest_sha256"])])
        story.append(_table(data, [40 * mm, 24 * mm, 30 * mm, 16 * mm, 68 * mm]))
        if d["carve_runs"]:
            story.append(Spacer(1, 4))
            data = [["Carving configuration", "Units", "Scan time (s)", "Speedup", "Files"]]
            base = next((r["scan_s"] for r in d["carve_runs"] if r["mode"] == "sequential"), None)
            for r in d["carve_runs"]:
                data.append([r["label"], str(r["units"]), f"{r['scan_s']:.3f}",
                             f"{base / r['scan_s']:.2f}×" if base and r["scan_s"] else "-", str(r["files"])])
            story.append(_table(data, [60 * mm, 20 * mm, 30 * mm, 24 * mm, 20 * mm], font_size=8))
    else:
        story.append(Paragraph("No disk image was carved in this case.", body))

    # artifacts
    story += [H("Device artifacts")]
    if d["artifacts"]:
        groups = [("usb_device", "USB storage devices connected"), ("recent_file", "Recently opened files (LNK)"),
                  ("browser_visit", "Web browsing history"), ("browser_download", "Downloads"),
                  ("shell_command", "Typed PowerShell commands"), ("sms", "Messages (SMS / iMessage)"),
                  ("call", "Call log"), ("contact", "Contacts")]
        for kind, title in groups:
            items = [a for a in d["artifacts"] if a["kind"] == kind]
            if not items:
                continue
            story.append(Paragraph(f"<b>{title}</b> ({len(items)})", body))
            data = [["Time", "Device", "Item", "Details"]]
            for a in items[:80]:
                det = json.loads(a["detail"] or "{}")
                info = {"usb_device": lambda x: f"serial {x.get('serial')}",
                        "recent_file": lambda x: f"drive: {x.get('drive_type')}",
                        "browser_visit": lambda x: x.get("url", ""),
                        "browser_download": lambda x: x.get("url") or "",
                        "shell_command": lambda x: f"#{x.get('order')} of {x.get('of')}",
                        "sms": lambda x: f"{x.get('direction')} · {x.get('party')} · {x.get('platform')}",
                        "call": lambda x: f"{x.get('direction')} · {x.get('duration_s')} s · {x.get('name') or ''}",
                        "contact": lambda x: ", ".join(x.get("phones", []) + x.get("emails", []))}[kind](det)
                data.append([fmt_ts(a["ts"]), P(a["device"] or "-"), P(a["title"][:300]), P(str(info)[:200])])
            story.append(_table(data, [26 * mm, 26 * mm, 72 * mm, 54 * mm], font_size=7))
            story.append(Spacer(1, 4))
    else:
        story.append(Paragraph("No device artifacts were found.", body))

    # photos
    if d["photos"]:
        story += [H("Photo metadata (EXIF) and locations")]
        data = [["Photo", "Camera", "Taken", "Latitude", "Longitude", "Map"]]
        for x in d["photos"]:
            has = x["lat"] is not None
            data.append([P(x["rel_path"]), P(" ".join(v for v in (x["make"], x["model"]) if v) or "-"), fmt_ts(x["taken"]),
                         f"{x['lat']:.5f}" if has else "-", f"{x['lon']:.5f}" if has else "-",
                         P(f"openstreetmap.org/?mlat={x['lat']:.5f}&mlon={x['lon']:.5f}" if has else "-")])
        story.append(_table(data, [58 * mm, 24 * mm, 26 * mm, 16 * mm, 16 * mm, 38 * mm], font_size=6.5))

    # integrity
    story += [H("Evidence integrity verification"),
              Paragraph("Each file was hashed with SHA-256 when it was acquired, before any analysis. After the "
                        "analysis every file was hashed again and compared. 'Verified' means the hashes match "
                        "byte for byte. The investigation's outputs are stored separately from the evidence, "
                        "which is only ever opened read-only.", body), Spacer(1, 4)]
    bad = [f for f in files if f["integrity_status"] in ("modified", "missing")]
    if bad:
        data = [["File", "Status", "Acquisition SHA-256", "Verification SHA-256"]]
        for f in bad:
            data.append([P(f["rel_path"]), f["integrity_status"].upper(), P(f["ingest_sha256"] or "-"), P(f["verify_sha256"] or "-")])
        story.append(_table(data, [50 * mm, 18 * mm, 55 * mm, 55 * mm], header_bg=ALERT))
    else:
        story.append(Paragraph(f"<b>All {integ['verified']} files passed verification.</b> No evidence was altered.", body))

    # duplicates
    story += [H("Duplicate evidence")]
    if d["duplicates"]:
        data = [["#", "SHA-256", "Copies", "Files"]]
        for i, g in enumerate(d["duplicates"][:60], 1):
            data.append([str(i), P(g["sha256"]), str(g["n"]), P("\n".join(f["rel_path"] for f in g["files"]))])
        story.append(_table(data, [8 * mm, 60 * mm, 14 * mm, 96 * mm]))
    else:
        story.append(Paragraph("No duplicate files were found.", body))

    # mismatches
    story += [H("File type identification - extension mismatches")]
    if mism:
        data = [["File", "Extension", "Detected signature", "Finding"]]
        for f in mism:
            data.append([P(f["rel_path"]), f".{f['ext']}", P(f["type_desc"] or f["signature"]), P(f["mismatch_reason"] or "")])
        story.append(_table(data, [62 * mm, 18 * mm, 38 * mm, 60 * mm], header_bg=ALERT))
    else:
        story.append(Paragraph("Every file signature matches its extension.", body))

    # keywords
    story += [H("Keyword search results")]
    if d["runs"]:
        kws = json.loads(d["runs"][0]["keywords"] or "[]")
        story.append(Paragraph(f"Keywords: <b>{', '.join(kws) or '(none)'}</b>. The search is case-insensitive "
                               "across plain-text files, DOCX and PDF.", body))
        story.append(Spacer(1, 4))
    if d["hits"]:
        data = [["Keyword", "File", "Hits", "Context (first snippet)"]]
        for h in d["hits"][:250]:
            snip = (json.loads(h["snippets"]) or [""])[0]
            data.append([P(h["keyword"]), P(h["rel_path"]), str(h["count"]), P(snip)])
        story.append(_table(data, [24 * mm, 52 * mm, 12 * mm, 90 * mm]))
        if len(d["hits"]) > 250:
            story.append(Paragraph(f"... {len(d['hits']) - 250} more rows in the CSV export.", small))
    else:
        story.append(Paragraph("No keyword hits.", body))
    if unsearchable:
        story.append(Spacer(1, 4))
        reason = {"not_text": "unsupported binary format", "too_large": "larger than 64 MB scan limit",
                  "extract_failed": "text extraction failed"}
        by = {}
        for f in unsearchable:
            by.setdefault(reason.get(f["text_status"], f["text_status"]), []).append(f)
        txt = "; ".join(f"{len(v)} files - {k}" for k, v in by.items())
        story.append(Paragraph(f"<b>Not searchable:</b> {txt}. Their names are listed in the CSV export.", small))

    # performance
    story += [PageBreak(), H("Processing time and parallel performance")]
    if d["runs"]:
        data = [["Run", "Mode", "Procs", "Threads", "Files", "Processing (s)", "Wall incl. launch (s)", "Finished"]]
        for r in d["runs"]:
            data.append([f"#{r['id']}", MODE_LABEL.get(r["mode"], r["mode"]), str(r["processes"]), str(r["threads"]),
                         str(r["file_count"]), f"{r['processing_s']:.3f}", f"{r['wall_s']:.3f}", fmt_ts(r["finished_at"])])
        story.append(_table(data, [12 * mm, 40 * mm, 12 * mm, 14 * mm, 12 * mm, 24 * mm, 28 * mm, 36 * mm]))
    b = d["benchmark"]
    if b:
        story += [Spacer(1, 8), Paragraph(
            f"Benchmark #{b['id']} ({fmt_ts(b['created_at'])}): {b['file_count']} files, {fmt_size(b['total_bytes'])}, "
            f"{b['cpu_count']} logical CPUs. Each time is the median of the measured runs, taken on a warm OS file "
            f"cache. Speedup = T(sequential) / T(parallel); efficiency = speedup / processing units × 100. "
            f"All configurations gave identical results: <b>{'YES' if b['consistent'] else 'NO'}</b>.", body), Spacer(1, 4)]
        data = [["Configuration", "Units", "Median time (s)", "Min-max (s)", "Speedup", "Efficiency"]]
        for r in b["results"]:
            data.append([r["label"], str(r["units"]), f"{r['processing_s']:.3f}", f"{r['min_s']:.3f}-{r['max_s']:.3f}",
                         f"{r['speedup']:.2f}×", f"{r['efficiency']:.0f}%"])
        story.append(_table(data, [44 * mm, 16 * mm, 30 * mm, 32 * mm, 24 * mm, 26 * mm], font_size=8))
        # bar chart
        res = b["results"]
        dw = Drawing(178 * mm, 10 * mm + 9 * mm * len(res))
        ch = HorizontalBarChart()
        ch.x, ch.y = 38 * mm, 6 * mm
        ch.width, ch.height = 125 * mm, 9 * mm * len(res)
        ch.data = [[r["processing_s"] for r in reversed(res)]]
        ch.categoryAxis.categoryNames = [r["label"] for r in reversed(res)]
        ch.categoryAxis.labels.fontName = "Helvetica"
        ch.categoryAxis.labels.fontSize = 7
        ch.valueAxis.valueMin = 0
        ch.valueAxis.labels.fontSize = 7
        ch.bars[0].fillColor = ACCENT
        ch.bars[0].strokeColor = None
        dw.add(ch)
        dw.add(String(38 * mm, 1 * mm, "Median processing time (seconds) - lower is better", fontSize=7, fillColor=MUTED))
        story += [Spacer(1, 8), KeepTogether([dw])]
    elif not d["runs"]:
        story.append(Paragraph("No analysis runs yet.", body))

    # file inventory
    story += [PageBreak(), H("Evidence inventory and metadata")]
    data = [["File", "Type", "Size", "Modified", "SHA-256", "Integrity"]]
    for f in files[:1500]:
        data.append([P(f["rel_path"]), P(f["type_desc"] or f["ext"] or "-"), fmt_size(f["size"]),
                     fmt_ts(f["modified"]), P(f["sha256"] or f["ingest_sha256"] or "-"), (f["integrity_status"] or "-").upper()])
    story.append(_table(data, [46 * mm, 26 * mm, 15 * mm, 26 * mm, 48 * mm, 17 * mm], font_size=6.5))
    if len(files) > 1500:
        story.append(Paragraph(f"... {len(files) - 1500} more files in the CSV export.", small))

    # declaration
    story += [Spacer(1, 10), H("Examiner's declaration"),
              Paragraph("I declare that the examination described in this report was carried out on forensic copies "
                        "or on evidence opened read-only; that the SHA-256 values recorded at acquisition were "
                        "verified after the examination; and that the findings above are a true record of what the "
                        "evidence contains. The full audit trail of every action is held in the ForensicX case database.", body),
              Spacer(1, 18),
              _table([["Examiner", "Signature", "Date"], [user, "", dt.datetime.now().strftime("%Y-%m-%d")]],
                     [60 * mm, 70 * mm, 48 * mm], zebra=False, font_size=9)]

    def on_page(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(16 * mm, 9 * mm, f"ForensicX · Case #{case['id']} · {case['name']} · CONFIDENTIAL")
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()


# ------------------------------------------------------------------------ CSV
def build_csv(case_id: int, kind: str) -> str:
    d = report_data(case_id)
    out = io.StringIO()
    w = csv.writer(out)
    if kind == "files":
        w.writerow(["rel_path", "name", "extension", "detected_signature", "type", "extension_mismatch", "mismatch_reason",
                    "size_bytes", "created", "modified", "accessed", "acquisition_sha256", "analysis_sha256",
                    "verification_sha256", "integrity_status", "keyword_search", "worker", "location"])
        for f in d["files"]:
            w.writerow([f["rel_path"], f["name"], f["ext"], f["signature"], f["type_desc"], bool(f["mismatch"]),
                        f["mismatch_reason"], f["size"], fmt_ts(f["created"]), fmt_ts(f["modified"]), fmt_ts(f["accessed"]),
                        f["ingest_sha256"], f["sha256"], f["verify_sha256"], f["integrity_status"], f["text_status"],
                        f["worker"], f["abs_path"]])
    elif kind == "keywords":
        w.writerow(["keyword", "rel_path", "hits", "snippets"])
        for h in d["hits"]:
            w.writerow([h["keyword"], h["rel_path"], h["count"], " | ".join(json.loads(h["snippets"]))])
    elif kind == "duplicates":
        w.writerow(["group", "sha256", "copies", "rel_path", "size_bytes"])
        for i, g in enumerate(d["duplicates"], 1):
            for f in g["files"]:
                w.writerow([i, g["sha256"], g["n"], f["rel_path"], f["size"]])
    elif kind == "performance":
        w.writerow(["source", "configuration", "mode", "processes", "threads", "units", "processing_s", "wall_s",
                    "speedup", "efficiency_pct", "all_runs_s"])
        b = d["benchmark"]
        if b:
            for r in b["results"]:
                w.writerow([f"benchmark #{b['id']}", r["label"], r["mode"], r["processes"], r["threads"], r["units"],
                            f"{r['processing_s']:.4f}", f"{r['wall_s']:.4f}", f"{r['speedup']:.3f}",
                            f"{r['efficiency']:.1f}", ";".join(f"{t:.4f}" for t in r["times"])])
        for r in d["runs"]:
            w.writerow([f"run #{r['id']}", MODE_LABEL.get(r["mode"], r["mode"]), r["mode"], r["processes"], r["threads"],
                        r["units"], f"{r['processing_s']:.4f}", f"{r['wall_s']:.4f}", "", "", ""])
    else:
        raise ValueError("kind must be files, keywords, duplicates or performance")
    return out.getvalue()
