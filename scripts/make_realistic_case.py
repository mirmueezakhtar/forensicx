"""Realistic test evidence that opens in normal apps: images, PDF, Word, CSV, e-mail, logs.

Scenario (fictional): an insider data leak at "Nexora Traders"; the incident
was on the night of 14 March 2026.

    python scripts/make_realistic_case.py
        -> test_files/                folder to upload or register in ForensicX
        -> test_files_EXPECTED.txt    the results ForensicX should report

Every name, account and address is made up.
"""
from __future__ import annotations

import datetime as dt
import io
import os
import random
import shutil
import sys
import zipfile

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

sys.path.insert(0, os.path.dirname(__file__))
from generate_evidence import make_docx  # noqa: E402

OUT = "test_files"
KEYWORDS = ["password", "bitcoin", "confidential", "wire transfer", "offshore"]
rng = random.Random(14032026)

FILES: dict[str, tuple[bytes, str]] = {}          # rel -> (bytes, modified "YYYY-MM-DD HH:MM")
TEXT: dict[str, str] = {}                         # rel -> searchable text (for the answer key)
NOTES: dict[str, str] = {}                        # rel -> planted finding


def font(size: int):
    for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def img_bytes(im: Image.Image, fmt: str) -> bytes:
    b = io.BytesIO()
    im.save(b, fmt, quality=90) if fmt == "JPEG" else im.save(b, fmt)
    return b.getvalue()


def pdf_bytes(title: str, lines: list[str]) -> bytes:
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4)
    c.setTitle(title)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(60, 790, title)
    c.setFont("Helvetica", 11)
    y = 760
    for ln in lines:
        c.drawString(60, y, ln)
        y -= 18
    c.save()
    return b.getvalue()


def add(rel: str, data: bytes, mtime: str, text: str | None = None, note: str | None = None):
    FILES[rel] = (data, mtime)
    if text is not None:
        TEXT[rel] = text
    if note:
        NOTES[rel] = note


# ---------------------------------------------------------------- images
def office_photo() -> Image.Image:
    im = Image.new("RGB", (1024, 680), (196, 208, 218))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 470, 1024, 680], fill=(120, 96, 72))                 # floor
    for x in (80, 420, 760):                                             # desks
        d.rectangle([x, 380, x + 200, 420], fill=(90, 70, 50))
        d.rectangle([x + 50, 290, x + 150, 375], fill=(30, 34, 40))      # monitor
        d.rectangle([x + 58, 298, x + 142, 365], fill=(70, 130, 180))
    d.rectangle([300, 60, 720, 220], fill=(245, 245, 240), outline=(80, 80, 80), width=4)  # window
    d.text((40, 630), "Nexora Traders - 3rd floor office", fill=(255, 255, 255), font=font(26))
    return im


def whiteboard() -> Image.Image:
    im = Image.new("RGB", (900, 560), (250, 250, 247))
    d = ImageDraw.Draw(im)
    d.rectangle([10, 10, 890, 550], outline=(150, 150, 150), width=8)
    f = font(34)
    d.text((50, 50), "Q2 migration plan", fill=(20, 60, 160), font=f)
    d.text((50, 130), "1. Move CRM to new server", fill=(30, 30, 30), font=f)
    d.text((50, 190), "2. Admin login: Falcon#88", fill=(190, 30, 30), font=f)
    d.text((50, 250), "3. Backup client list Friday", fill=(30, 30, 30), font=f)
    return im


def wallet_screenshot() -> Image.Image:
    im = Image.new("RGB", (800, 460), (24, 28, 36))
    d = ImageDraw.Draw(im)
    d.text((40, 40), "Wallet balance", fill=(160, 170, 185), font=font(26))
    d.text((40, 85), "2.4371 BTC", fill=(247, 147, 26), font=font(56))
    d.text((40, 200), "Receive address", fill=(160, 170, 185), font=font(22))
    d.text((40, 235), "bc1q9xk2m7pzt4v0hnqa8w6e3lfd5yr2cs7ug0j4tx", fill=(255, 255, 255), font=font(22))
    d.text((40, 360), "Last received: 14 Mar 2026 01:52", fill=(120, 200, 140), font=font(22))
    return im


def sales_chart() -> Image.Image:
    im = Image.new("RGB", (800, 500), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.text((40, 20), "Monthly sales (PKR million)", fill=(20, 20, 20), font=font(26))
    vals = [42, 51, 47, 63, 58, 71]
    for i, v in enumerate(vals):
        x = 80 + i * 115
        d.rectangle([x, 450 - v * 5, x + 70, 450], fill=(59, 110, 143))
        d.text((x + 10, 455), ["Oct", "Nov", "Dec", "Jan", "Feb", "Mar"][i], fill=(60, 60, 60), font=font(20))
    return im


def receipt_scan() -> Image.Image:
    im = Image.new("L", (600, 820), 238)
    d = ImageDraw.Draw(im)
    d.text((150, 40), "CITY ELECTRONICS", fill=20, font=font(32))
    for i, (item, price) in enumerate([("USB flash drive 128GB", "4,500"), ("External HDD 2TB", "18,900"), ("Card reader", "1,200")]):
        d.text((50, 160 + i * 50), item, fill=30, font=font(24))
        d.text((450, 160 + i * 50), price, fill=30, font=font(24))
    d.text((50, 360), "TOTAL  PKR 24,600", fill=10, font=font(28))
    d.text((50, 420), "13-03-2026  19:42   Cash", fill=60, font=font(22))
    for _ in range(3000):                                                     # scanner noise
        d.point((rng.randrange(600), rng.randrange(820)), fill=rng.randrange(150, 230))
    return im


def build() -> None:
    # --- documents
    t = ("NEXORA TRADERS - EMPLOYEE HANDBOOK\nSection 4: Information security\n"
         "All client data is confidential and must never leave company systems.\n"
         "Never share your password with anyone, including IT staff.\n"
         "Report lost devices to IT within one hour.")
    add("documents/employee_handbook.docx", make_docx(t), "2025-11-03 10:00", t)

    t = ("Project Falcon - CRM migration plan\nOwner: Operations\n"
         "Week 1: export client list. Week 2: migrate to new server. Week 3: decommission old server.\n"
         "Status of this plan: confidential (internal only).")
    add("documents/project_plan.docx", make_docx(t), "2026-02-10 15:20", t)

    t = ("Dear Mr. Rahman,\nPlease accept this letter as notice of my resignation, effective 31 March 2026.\n"
         "I have accepted a position with a firm abroad.\nRegards,\nK. Malik")
    add("documents/resignation_letter.docx", make_docx(t), "2026-03-15 09:12", t, "Written the morning after the incident")

    lines = ["Account: 0042-7781-0093   Holder: K. Malik", "",
             "02-03-2026   Salary credit                         PKR 210,000",
             "14-03-2026   Wire transfer to offshore account     USD  48,000",
             "14-03-2026   Wire transfer fee                     USD      35",
             "16-03-2026   Card payment - airline tickets        PKR 312,400",
             "", "Beneficiary bank: offshore branch, Port Louis"]
    pdf = pdf_bytes("Bank statement - March 2026", lines)
    add("documents/bank_statement_march.pdf", pdf, "2026-03-17 08:30", "\n".join(lines))

    lines = ["Invoice INV-2041", "Bill to: Nexora Traders", "Item: CRM licence renewal (12 months)",
             "Amount due: PKR 480,000", "Due date: 31-03-2026"]
    inv = pdf_bytes("Invoice INV-2041", lines)
    add("documents/invoice_INV-2041.pdf", inv, "2026-03-01 12:00", "\n".join(lines))

    t = ("Meeting minutes - 12 March 2026\nAttendees: A. Rahman, K. Malik, S. Iqbal\n"
         "- CRM migration moved to next week.\n- K. Malik asked for the admin password to 'test the export'.\n"
         "- Request denied; IT to rotate the password after migration.\n")
    add("documents/meeting_minutes.txt", t.encode(), "2026-03-12 17:05", t)

    # --- e-mails
    emails = [
        ("email_001.eml", "2026-03-10 11:02", "A. Rahman", "K. Malik", "Client list access",
         "Please do not copy the client list to personal devices. It is confidential."),
        ("email_002.eml", "2026-03-13 22:47", "K. Malik", "j.doe.consult@protonmail.example", "Tomorrow",
         "Everything is ready. Send the bitcoin to the address I gave you and I will upload the file tonight."),
        ("email_003.eml", "2026-03-14 01:58", "j.doe.consult@protonmail.example", "K. Malik", "Re: Tomorrow",
         "Payment sent: 2.43 bitcoin. Confirm when the export is uploaded. The rest by wire transfer."),
        ("email_004.eml", "2026-03-14 02:41", "K. Malik", "j.doe.consult@protonmail.example", "Re: Re: Tomorrow",
         "Uploaded. Use the password I texted you to open the archive. Send the wire transfer to the offshore account."),
        ("email_005.eml", "2026-03-16 09:30", "IT Helpdesk", "All staff", "Password reset",
         "Following a security review, every staff password will be reset today."),
    ]
    for name, when, frm, to, subj, body in emails:
        t = f"From: {frm}\nTo: {to}\nDate: {when}\nSubject: {subj}\n\n{body}\n"
        add(f"emails/{name}", t.encode(), when, t)

    # --- logs (the incident night)
    vpn, t0 = [], dt.datetime(2026, 3, 13, 18, 0)
    for i in range(30):
        t0 += dt.timedelta(minutes=17)
        vpn.append(f"{t0:%Y-%m-%d %H:%M:%S} vpn user=kmalik ip=203.0.113.{40 + i % 9} action={'connect' if i % 2 == 0 else 'keepalive'}")
    vpn.append("2026-03-14 02:12:44 vpn user=kmalik ip=203.0.113.47 action=bulk_download size=1.8GB")
    t = "\n".join(vpn)
    add("logs/vpn_access.log", t.encode(), "2026-03-14 03:00", t)

    t = ("2026-03-14 02:05:10 usb connect vendor=SanDisk model=Ultra serial=4C530001\n"
         "2026-03-14 02:31:55 usb file_copy dest=E:\\export\\clients_full.csv size=812MB\n"
         "2026-03-14 02:39:02 usb disconnect serial=4C530001\n")
    add("logs/usb_devices.log", t.encode(), "2026-03-14 02:40", t, "USB stick used during the incident")

    sys_lines = [f"2026-03-14 0{h}:{m:02d}:00 auth event=login_failed user=admin reason=bad_password"
                 for h, m in ((1, 3), (1, 4), (1, 6))]
    sys_lines.append("2026-03-14 01:09:30 auth event=login_success user=admin src=203.0.113.47")
    sys_lines.append("2026-03-14 03:15:00 audit event=log_cleared user=admin")
    t = "\n".join(sys_lines)
    add("logs/system_events.log", t.encode(), "2026-03-14 03:15", t)

    # --- spreadsheets
    rows = ["date,counterparty,amount_pkr,memo"]
    for i in range(1, 25):
        rows.append(f"2026-0{1 + i % 3}-{1 + i:02d},Vendor {chr(65 + i % 6)},{rng.randint(5, 90) * 1000},invoice {3000 + i}")
    rows.append("2026-03-14,J. Doe Consulting,13500000,wire transfer")
    t = "\n".join(rows)
    add("spreadsheets/transactions_q1.csv", t.encode(), "2026-03-16 18:00", t)

    first = ["Ayesha", "Bilal", "Fatima", "Hamza", "Sana", "Usman", "Zara", "Omar"]
    rows = ["client_id,name,city,phone"]
    for i in range(1, 41):
        rows.append(f"C{1000 + i},{rng.choice(first)} {chr(65 + i % 20)}.,{rng.choice(['Lahore', 'Karachi', 'Islamabad'])},0300-00{i:05d}")
    clients = "\n".join(rows).encode()
    add("spreadsheets/client_list.csv", clients, "2026-02-28 14:00", clients.decode())

    # --- images (real, viewable)
    photo = img_bytes(office_photo(), "JPEG")
    add("images/office_photo.jpg", photo, "2026-01-20 13:30")
    add("images/whiteboard.png", img_bytes(whiteboard(), "PNG"), "2026-03-11 16:45", None,
        "Password written in the picture: an image can't be keyword-searched")
    add("images/sales_chart.png", img_bytes(sales_chart(), "PNG"), "2026-03-05 10:10")
    add("images/receipt_scan.jpg", img_bytes(receipt_scan(), "JPEG"), "2026-03-13 20:05", None, "USB drive purchased the day before")

    # --- archive
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project_falcon/plan.txt", "Falcon migration notes")
        z.writestr("project_falcon/servers.txt", "crm-old, crm-new")
    add("archives/project_backup.zip", zb.getvalue(), "2026-02-15 19:00")

    # --- duplicates: identical copies under other names
    add("backup/client_list (copy).csv", clients, "2026-03-14 02:30", clients.decode(), "Duplicate made during the incident")
    add("Downloads/invoice_INV-2041.pdf", inv, "2026-03-02 09:00", TEXT["documents/invoice_INV-2041.pdf"])
    add("backup/old_photos/IMG_0042.jpg", photo, "2026-01-21 08:00")

    # --- disguised files: extension does not match the content
    secret = ["Clients to approach after leaving:", "C1004, C1017, C1023, C1031",
              "Archive password: Orion-7 (confidential)"]
    add("images/family_trip.jpg", pdf_bytes("Notes", secret), "2026-03-14 02:50", "\n".join(secret), "Actually a PDF")
    add("documents/notes.txt", img_bytes(wallet_screenshot(), "PNG"), "2026-03-14 02:02", None, "Actually a PNG image (crypto wallet)")
    add("spreadsheets/budget_2026.xlsx", img_bytes(receipt_scan(), "JPEG"), "2026-03-14 02:55", None, "Actually a JPEG image")
    add("documents/system_update.pdf", b"MZ\x90\x00\x03\x00\x00\x00\x04\x00" + rng.randbytes(30_000), "2026-03-14 01:15",
        None, "Actually a Windows executable (harmless random bytes)")


def answer_key() -> str:
    def cnt(text: str, k: str) -> int:
        return text.lower().count(k)

    dups = {}
    for rel, (data, _) in FILES.items():
        dups.setdefault(data, []).append(rel)
    groups = [sorted(v) for v in dups.values() if len(v) > 1]

    out = ["EXPECTED RESULTS - test_files (fictional case: data leak at Nexora Traders)", "=" * 72,
           f"Total files: {len(FILES)}", "", f"DUPLICATE GROUPS ({len(groups)}):"]
    out += [f"  - {' = '.join(g)}" for g in groups]
    mism = [r for r, n in NOTES.items() if n.startswith("Actually")]
    out += ["", f"EXTENSION MISMATCHES ({len(mism)}):"] + [f"  - {r:36} {NOTES[r]}" for r in mism]
    out += ["", "KEYWORD HITS (" + ", ".join(KEYWORDS) + "):"]
    total = 0
    for rel in sorted(TEXT):
        found = [(k, cnt(TEXT[rel], k)) for k in KEYWORDS if cnt(TEXT[rel], k)]
        if found:
            total += sum(n for _, n in found)
            out.append(f"  {rel:40} " + ", ".join(f"{k} x{n}" for k, n in found))
    out.append(f"  Total hits: {total}")
    unsearch = sorted(r for r in FILES if r not in TEXT)
    out += ["", f"NOT SEARCHABLE ({len(unsearch)}, images / binaries):"] + [f"  - {r}" for r in unsearch]
    night = sorted((m, r) for r, (_, m) in FILES.items() if m.startswith("2026-03-14"))
    out += ["", f"TIMELINE 2026-03-14 (modified): {len(night)} events"] + [f"  {m[11:]}  {r}" for m, r in night]
    out += ["", "OTHER FINDINGS TO DISCUSS:"] + [f"  - {r}: {n}" for r, n in NOTES.items() if not n.startswith("Actually")]
    out += ["", "INTEGRITY TEST: after analysis all files are Verified. Edit any .txt file in test_files,",
            "save it, then press 'Verify integrity now' -> that one file becomes MODIFIED."]
    return "\n".join(out) + "\n"


def main() -> None:
    if os.path.exists(OUT):
        for d, _, fs in os.walk(OUT):
            for f in fs:
                os.chmod(os.path.join(d, f), 0o666)
        shutil.rmtree(OUT)
    build()
    for rel, (data, mtime) in FILES.items():
        p = os.path.join(OUT, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        t = dt.datetime.fromisoformat(mtime).timestamp()
        os.utime(p, (t, t))
    key = answer_key()
    with open(f"{OUT}_EXPECTED.txt", "w", encoding="utf-8") as f:
        f.write(key)
    print(key)
    print("Folder:", os.path.abspath(OUT))


if __name__ == "__main__":
    main()
