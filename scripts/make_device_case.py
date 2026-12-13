"""Synthetic SEIZED-DEVICE dataset for testing ForensicX device forensics.

Fictional case FIR 114/2026 (FIA Cyber Crime Wing, Lahore): an employee of
"Nexora Traders" (K. Malik) is suspected of stealing the client database and
selling it for bitcoin. Four devices were seized:

    device_case/laptop_kmalik/      logical copy of the laptop's user profile and Windows folder
    device_case/android_phone/      Android extraction (SMS, call log, contacts, camera photos)
    device_case/iphone_backup/      iPhone backup (iMessage/SMS database)
    device_case/usb_stick.dd        raw image of the USB stick; the files on it were DELETED
    device_case/hashsets/           demo known-bad and known-good SHA-256 hash sets
    device_case_EXPECTED.txt        everything ForensicX should find

All people, numbers, accounts and events are fictional.

    python scripts/make_device_case.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import os
import random
import shutil
import sqlite3
import struct
import sys
import zipfile

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(__file__))
from generate_evidence import make_docx  # noqa: E402
from make_realistic_case import (font, img_bytes, office_photo, pdf_bytes, receipt_scan,  # noqa: E402
                                 sales_chart, wallet_screenshot)

OUT = "device_case"
rng = random.Random(1142026)
KEY: list[str] = []          # answer-key lines
HASHES: dict[str, bytes] = {}


def T(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


def write(rel: str, data: bytes, mtime: str | None = None) -> str:
    p = os.path.join(OUT, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)
    if mtime:
        t = T(mtime).timestamp()
        os.utime(p, (t, t))
    return p


# ------------------------------------------------------------------ photos
def dms(v: float) -> tuple:
    v = abs(v)
    d = int(v)
    m = int((v - d) * 60)
    s = round(((v - d) * 60 - m) * 60, 2)
    return (float(d), float(m), float(s))


def scene(label: str, color: tuple) -> Image.Image:
    im = Image.new("RGB", (960, 640), color)
    d = ImageDraw.Draw(im)
    for _ in range(18):
        x, y = rng.randrange(960), rng.randrange(400, 640)
        d.rectangle([x, y, x + rng.randrange(40, 160), 640], fill=tuple(max(0, c - rng.randrange(20, 70)) for c in color))
    d.ellipse([760, 60, 860, 160], fill=(250, 220, 120))
    d.text((30, 590), label, fill=(255, 255, 255), font=font(28))
    return im


def photo_exif(im: Image.Image, make: str, model: str, taken: str, lat: float, lon: float) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = make
    exif[0x0110] = model
    exif[0x0132] = T(taken).strftime("%Y:%m:%d %H:%M:%S")
    exif.get_ifd(0x8769)[0x9003] = T(taken).strftime("%Y:%m:%d %H:%M:%S")
    gps = exif.get_ifd(0x8825)
    gps[1] = "N" if lat >= 0 else "S"
    gps[2] = dms(lat)
    gps[3] = "E" if lon >= 0 else "W"
    gps[4] = dms(lon)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88, exif=exif)
    return b.getvalue()


# ------------------------------------------------------------- laptop
def chrome_time(s: str) -> int:
    return int((T(s).timestamp() + 11644473600) * 1_000_000)


def lnk(target: str, removable: bool, when: str, size: int) -> bytes:
    """A minimal but valid MS-SHLLINK file (header + LinkInfo with LocalBasePath)."""
    ft = int((T(when).timestamp() + 11644473600) * 10_000_000)
    header = struct.pack("<I16sII3QIII2sHII", 0x4C,
                         bytes.fromhex("0114020000000000c000000000000046"),
                         0x00000002, 0x20, ft, ft, ft, size, 0, 1, b"\x00\x00", 0, 0, 0)
    label = b"KINGSTON\x00" if removable else b"OS\x00"
    volume = struct.pack("<IIII", 16 + len(label), 2 if removable else 3, 0x4C530001, 16) + label
    base = target.encode("cp1252") + b"\x00"
    hdr_size = 0x1C
    vol_off = hdr_size
    base_off = vol_off + len(volume)
    suffix_off = base_off + len(base)
    info_size = suffix_off + 1
    info = struct.pack("<IIIIIII", info_size, hdr_size, 1, vol_off, base_off, 0, suffix_off) + volume + base + b"\x00"
    return header + info


def build_laptop() -> None:
    L = "laptop_kmalik"
    # Chrome history
    p = os.path.join(OUT, L, "Users", "kmalik", "AppData", "Local", "Google", "Chrome", "User Data", "Default", "History")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    db = sqlite3.connect(p)
    db.executescript("""
        CREATE TABLE urls(id INTEGER PRIMARY KEY, url LONGVARCHAR, title LONGVARCHAR, visit_count INTEGER DEFAULT 0,
                          typed_count INTEGER DEFAULT 0, last_visit_time INTEGER NOT NULL, hidden INTEGER DEFAULT 0);
        CREATE TABLE visits(id INTEGER PRIMARY KEY, url INTEGER NOT NULL, visit_time INTEGER NOT NULL, from_visit INTEGER,
                            transition INTEGER DEFAULT 0, segment_id INTEGER, visit_duration INTEGER DEFAULT 0);
        CREATE TABLE downloads(id INTEGER PRIMARY KEY, guid VARCHAR, current_path LONGVARCHAR, target_path LONGVARCHAR,
                               start_time INTEGER, received_bytes INTEGER, total_bytes INTEGER, state INTEGER,
                               end_time INTEGER, mime_type VARCHAR(255));
        CREATE TABLE downloads_url_chains(id INTEGER NOT NULL, chain_index INTEGER NOT NULL, url LONGVARCHAR NOT NULL,
                                          PRIMARY KEY (id, chain_index));""")
    visits = [
        ("2026-03-10 21:14", "https://www.google.com/search?q=sell+customer+database+anonymously", "sell customer database anonymously - Google Search"),
        ("2026-03-11 22:30", "https://www.google.com/search?q=bitcoin+to+pkr", "bitcoin to pkr - Google Search"),
        ("2026-03-12 23:02", "https://www.torproject.org/download/", "Download Tor Browser"),
        ("2026-03-13 22:40", "https://mail.proton.me/u/0/inbox", "Inbox | Proton Mail"),
        ("2026-03-14 01:50", "https://www.blockchain.com/explorer/addresses/btc/bc1q9xk2m7pzt4v0hnqa8w6e3lfd5yr2cs7ug0j4tx", "Bitcoin address bc1q9xk2… | Blockchain Explorer"),
        ("2026-03-14 02:44", "https://wetransfer.com/", "WeTransfer - Send large files"),
        ("2026-03-14 03:10", "https://www.google.com/search?q=how+to+delete+usb+history+windows+11", "how to delete usb history windows 11 - Google Search"),
        ("2026-03-15 10:05", "https://www.emirates.com/pk/english/book/", "Book flights | Emirates"),
        ("2026-03-15 10:21", "https://www.google.com/search?q=flights+lahore+to+dubai+one+way", "flights lahore to dubai one way - Google Search"),
    ]
    for i, (when, url, title) in enumerate(visits, 1):
        db.execute("INSERT INTO urls VALUES(?,?,?,?,?,?,0)", (i, url, title, 1, 0, chrome_time(when)))
        db.execute("INSERT INTO visits(id,url,visit_time) VALUES(?,?,?)", (i, i, chrome_time(when)))
    db.execute("INSERT INTO downloads VALUES(1,'g1',?,?,?,98000000,98000000,1,?,'application/x-msdownload')",
               (r"C:\Users\kmalik\Downloads\tor-browser-windows-x86_64-portable-13.0.exe",) * 2 + (chrome_time("2026-03-12 23:05"), chrome_time("2026-03-12 23:07")))
    db.execute("INSERT INTO downloads_url_chains VALUES(1,0,'https://www.torproject.org/dist/torbrowser/13.0/tor-browser-windows-x86_64-portable-13.0.exe')")
    db.commit()
    db.close()
    t = T("2026-03-15 10:30").timestamp()
    os.utime(p, (t, t))
    KEY.append(f"BROWSER HISTORY (Chrome): {len(visits)} visits + 1 download (Tor Browser, 2026-03-12 23:05)")
    KEY.append("  notable: 'sell customer database anonymously' (10 Mar), blockchain address lookup (14 Mar 01:50),")
    KEY.append("           WeTransfer (02:44), 'how to delete usb history' (03:10), flights to Dubai (15 Mar)")

    # setupapi.dev.log - USB device history
    log = ("[Device Install Log]\n     OS Version = 10.0.22631\n\n"
           ">>>  [Device Install (Hardware initiated) - USBSTOR\\Disk&Ven_Kingston&Prod_DataTraveler_3.0&Rev_PMAP\\E0D55EA573DCF450E97C0F7A&0]\n"
           ">>>  Section start 2025/11/02 09:14:22.115\n<<<  Section end 2025/11/02 09:14:25.902\n<<<  [Exit status: SUCCESS]\n\n"
           ">>>  [Device Install (Hardware initiated) - USBSTOR\\Disk&Ven_SanDisk&Prod_Ultra&Rev_1.00\\4C530001090314115533&0]\n"
           ">>>  Section start 2026/03/14 02:05:10.456\n<<<  Section end 2026/03/14 02:05:13.020\n<<<  [Exit status: SUCCESS]\n")
    write(f"{L}/Windows/INF/setupapi.dev.log", log.encode(), "2026-03-14 02:05")
    KEY.append("USB DEVICE HISTORY (setupapi.dev.log): 2 devices")
    KEY.append("  Kingston DataTraveler 3.0  first connected 2025-11-02 09:14")
    KEY.append("  SanDisk Ultra, serial 4C530001090314115533, first connected 2026-03-14 02:05  <- the incident")

    # Recent files (LNK)
    recent = "Users/kmalik/AppData/Roaming/Microsoft/Windows/Recent"
    links = [("clients_full.csv.lnk", r"E:\export\clients_full.csv", True, "2026-03-14 02:31", 851_443_712),
             ("wallet_backup.txt.lnk", r"E:\wallet_backup.txt", True, "2026-03-14 02:36", 1_204),
             ("project_plan.docx.lnk", r"C:\Users\kmalik\Documents\project_plan.docx", False, "2026-03-11 16:50", 4_812)]
    for name, target, rem, when, size in links:
        write(f"{L}/{recent}/{name}", lnk(target, rem, when, size), when)
    KEY.append("RECENT FILES (LNK): 3 shortcuts, 2 of them point to the REMOVABLE drive E:")
    KEY.append(r"  E:\export\clients_full.csv (02:31), E:\wallet_backup.txt (02:36), C:\...\project_plan.docx")

    # PowerShell history
    ps = ("Get-PnpDevice -Class USB\n"
          "Copy-Item \\\\crm-old\\exports\\clients_full.csv E:\\export\\\n"
          "Compress-Archive E:\\export\\clients_full.csv E:\\export\\clients_export.zip\n"
          "Clear-EventLog -LogName Security\n"
          "Remove-Item E:\\export\\* -Force\n"
          "Remove-Item $env:APPDATA\\Microsoft\\Windows\\Recent\\* -WhatIf\n")
    write(f"{L}/Users/kmalik/AppData/Roaming/Microsoft/Windows/PowerShell/PSReadLine/ConsoleHost_history.txt", ps.encode(), "2026-03-14 03:12")
    KEY.append("POWERSHELL HISTORY: 6 commands incl. copying clients_full.csv to E:, Clear-EventLog, Remove-Item E:\\export\\*")

    # Documents and pictures
    plan = make_docx("Project Falcon - CRM migration plan\nWeek 1: export client list.\nThis plan is confidential.")
    write(f"{L}/Users/kmalik/Documents/project_plan.docx", plan, "2026-03-11 16:50")
    handbook = make_docx("Nexora Traders employee handbook\nNever share your password.\nClient data is confidential.")
    write(f"{L}/Users/kmalik/Documents/employee_handbook.docx", handbook, "2025-11-03 10:00")
    HASHES["handbook"] = handbook
    exe = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00" + random.Random(77).randbytes(40_000)
    write(f"{L}/Users/kmalik/Downloads/system_update.pdf", exe, "2026-03-14 01:15")
    HASHES["dropper"] = exe
    write(f"{L}/Users/kmalik/Downloads/tor-browser-windows-x86_64-portable-13.0.exe", b"MZ\x90\x00" + random.Random(78).randbytes(60_000), "2026-03-12 23:07")
    chart = img_bytes(sales_chart(), "PNG")
    write(f"{L}/Users/kmalik/Pictures/sales_chart.png", chart, "2026-03-05 10:10")
    HASHES["chart"] = chart
    write(f"{L}/Users/kmalik/Pictures/office.jpg",
          photo_exif(office_photo(), "Canon", "EOS 200D", "2026-01-20 13:30", 31.5204, 74.3587), "2026-01-20 13:30")


# ------------------------------------------------------------- android
def build_android() -> None:
    A = "android_phone"
    base = os.path.join(OUT, A, "data", "data")
    sms_p = os.path.join(base, "com.android.providers.telephony", "databases", "mmssms.db")
    os.makedirs(os.path.dirname(sms_p), exist_ok=True)
    db = sqlite3.connect(sms_p)
    db.execute("""CREATE TABLE sms(_id INTEGER PRIMARY KEY, thread_id INTEGER, address TEXT, person INTEGER, date INTEGER,
                  date_sent INTEGER, protocol INTEGER, read INTEGER, status INTEGER, type INTEGER, subject TEXT, body TEXT)""")
    msgs = [
        ("+923001234567", "2026-03-09 20:11", 1, "Is the list ready? Buyer wants all 40k clients with phone numbers."),
        ("+923001234567", "2026-03-09 20:15", 2, "Need a few days. Admin password changes after migration."),
        ("+923001234567", "2026-03-13 21:58", 1, "Tomorrow night then. 2.4 BTC as agreed, rest by wire transfer."),
        ("+923001234567", "2026-03-14 01:55", 1, "Sent. Check your wallet."),
        ("+923001234567", "2026-03-14 02:43", 2, "Uploaded to WeTransfer. Archive password is Orion-7"),
        ("+923214455667", "2026-03-15 09:40", 1, "Your Emirates booking EK623 LHE-DXB on 16 Mar is confirmed."),
        ("8558", "2026-03-14 02:10", 1, "Your OTP for wallet login is 482910. Do not share."),
    ]
    for i, (addr, when, typ, body) in enumerate(msgs, 1):
        ms = int(T(when).timestamp() * 1000)
        db.execute("INSERT INTO sms(_id,thread_id,address,date,date_sent,read,type,body) VALUES(?,?,?,?,?,1,?,?)",
                   (i, 1 if addr.startswith("+92300") else i, addr, ms, ms, typ, body))
    db.commit()
    db.close()
    KEY.append(f"ANDROID SMS: {len(msgs)} messages; 5 with +923001234567 (the buyer) incl. 'Archive password is Orion-7'")

    call_p = os.path.join(base, "com.android.providers.contacts", "databases", "calllog.db")
    os.makedirs(os.path.dirname(call_p), exist_ok=True)
    db = sqlite3.connect(call_p)
    db.execute("CREATE TABLE calls(_id INTEGER PRIMARY KEY, number TEXT, date INTEGER, duration INTEGER, type INTEGER, name TEXT)")
    calls = [("+923001234567", "2026-03-13 22:05", 312, 2, "JD"), ("+923001234567", "2026-03-14 02:47", 95, 1, "JD"),
             ("+924235761000", "2026-03-14 09:02", 0, 3, "Nexora Office"), ("+924235761000", "2026-03-14 09:30", 0, 3, "Nexora Office"),
             ("+97143334444", "2026-03-16 22:15", 128, 2, None)]
    for i, (num, when, dur, typ, name) in enumerate(calls, 1):
        db.execute("INSERT INTO calls VALUES(?,?,?,?,?,?)", (i, num, int(T(when).timestamp() * 1000), dur, typ, name))
    db.commit()
    db.close()
    KEY.append(f"ANDROID CALLS: {len(calls)} (2 with the buyer 'JD', 2 MISSED calls from the office on 14 Mar morning, 1 to a Dubai number)")

    con_p = os.path.join(base, "com.android.providers.contacts", "databases", "contacts2.db")
    db = sqlite3.connect(con_p)
    db.executescript("""CREATE TABLE raw_contacts(_id INTEGER PRIMARY KEY, display_name TEXT);
                        CREATE TABLE mimetypes(_id INTEGER PRIMARY KEY, mimetype TEXT);
                        CREATE TABLE data(_id INTEGER PRIMARY KEY, raw_contact_id INTEGER, mimetype_id INTEGER, data1 TEXT);
                        INSERT INTO mimetypes VALUES(1,'vnd.android.cursor.item/name'),(5,'vnd.android.cursor.item/phone_v2'),
                                                    (6,'vnd.android.cursor.item/email_v2');""")
    contacts = [("JD", "+923001234567", "j.doe.consult@protonmail.example"), ("Nexora Office", "+924235761000", None),
                ("Ammi", "+923335550101", None), ("A. Rahman (Boss)", "+923004448899", "a.rahman@nexora.example")]
    did = 1
    for i, (name, phone, email) in enumerate(contacts, 1):
        db.execute("INSERT INTO raw_contacts VALUES(?,?)", (i, name))
        db.execute("INSERT INTO data VALUES(?,?,5,?)", (did, i, phone)); did += 1
        if email:
            db.execute("INSERT INTO data VALUES(?,?,6,?)", (did, i, email)); did += 1
    db.commit()
    db.close()
    KEY.append(f"ANDROID CONTACTS: {len(contacts)} (JD = +923001234567 = j.doe.consult@protonmail.example)")

    photos = [("IMG_20260313_194210.jpg", "City Electronics, Hall Road", (90, 120, 150), "2026-03-13 19:42", 31.5741, 74.3170),
              ("IMG_20260316_081500.jpg", "Allama Iqbal Intl Airport", (120, 140, 170), "2026-03-16 08:15", 31.5216, 74.4036),
              ("IMG_20260317_183005.jpg", "Dubai Marina", (40, 110, 170), "2026-03-17 18:30", 25.0805, 55.1403)]
    for name, label, col, when, lat, lon in photos:
        write(f"{A}/sdcard/DCIM/Camera/{name}", photo_exif(scene(label, col), "samsung", "SM-A546E", when, lat, lon), when)
    KEY.append("PHOTOS WITH GPS (Android camera): Hall Road Lahore 13 Mar (USB purchase), Lahore airport 16 Mar, Dubai Marina 17 Mar")


# ------------------------------------------------------------- iphone
def build_iphone() -> None:
    p = os.path.join(OUT, "iphone_backup", "HomeDomain", "Library", "SMS", "sms.db")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    db = sqlite3.connect(p)
    db.executescript("""CREATE TABLE handle(ROWID INTEGER PRIMARY KEY, id TEXT, service TEXT);
                        CREATE TABLE message(ROWID INTEGER PRIMARY KEY, text TEXT, handle_id INTEGER, date INTEGER,
                                             is_from_me INTEGER, service TEXT);
                        INSERT INTO handle VALUES(1,'j.doe.consult@icloud.example','iMessage'),(2,'+923004448899','SMS');""")
    apple = dt.datetime(2001, 1, 1, tzinfo=dt.timezone.utc).timestamp()
    msgs = [("Did you get the full export? Not the sample.", 1, "2026-03-14 02:50", 0),
            ("Full file, 812 MB. Check the zip.", 1, "2026-03-14 02:52", 1),
            ("Remaining 13.5M PKR goes by wire transfer to the offshore account Monday.", 1, "2026-03-14 02:58", 0),
            ("Where are you? CRM export logs show your login at 2am. Call me.", 2, "2026-03-14 09:45", 0)]
    for i, (txt, h, when, me) in enumerate(msgs, 1):
        db.execute("INSERT INTO message VALUES(?,?,?,?,?,'iMessage')", (i, txt, h, int((T(when).timestamp() - apple) * 1e9), me))
    db.commit()
    db.close()
    KEY.append(f"IPHONE iMESSAGE/SMS: {len(msgs)} messages (buyer confirms 'wire transfer to the offshore account'; boss asks about the 2am login)")


# ------------------------------------------------------------- usb image
def build_usb_image() -> dict[str, bytes]:
    size = 256 * 1024 * 1024
    img = bytearray(size)
    # old data: random noise blocks scattered over the stick, the rest zeros
    noise = random.Random(9)
    for _ in range(220):
        off = noise.randrange(0, size - 600_000) // 4096 * 4096
        img[off:off + 512 * 1024] = noise.randbytes(512 * 1024)

    clients = ["client_id,name,city,phone"] + [f"C{1000 + i},Client {i},Lahore,0300-00{i:05d}" for i in range(1, 2000)]
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("export/clients_full.csv", "\n".join(clients))
    gb = io.BytesIO()
    Image.new("P", (320, 200), 3).save(gb, "GIF")
    bb = io.BytesIO()
    receipt_scan().convert("RGB").resize((300, 410)).save(bb, "BMP")
    sq = io.BytesIO()
    tmp = os.path.join(OUT, "_tmp_wallet.db")
    db = sqlite3.connect(tmp)
    db.execute("CREATE TABLE wallet(label TEXT, address TEXT, balance_btc REAL)")
    db.execute("INSERT INTO wallet VALUES('main','bc1q9xk2m7pzt4v0hnqa8w6e3lfd5yr2cs7ug0j4tx',2.4371)")
    db.commit()
    db.close()
    sq.write(open(tmp, "rb").read())
    os.remove(tmp)

    planted = {
        "clients_export.zip (stolen client list)": zb.getvalue(),
        "wallet screenshot (PNG)": img_bytes(wallet_screenshot(), "PNG"),
        "bank statement (PDF)": pdf_bytes("Bank statement - March 2026", ["14-03-2026  Wire transfer to offshore account  USD 48,000"]),
        "project_plan.docx": make_docx("Project Falcon - CRM migration plan\nThis plan is confidential."),
        "photo of the CRM server room (JPEG with GPS)": photo_exif(scene("Nexora server room", (60, 70, 80)), "samsung", "SM-A546E", "2026-03-14 01:20", 31.5204, 74.3587),
        "wallet.db (SQLite)": sq.getvalue(),
        "logo.gif (GIF)": gb.getvalue(),
        "receipt scan (BMP)": bb.getvalue(),
    }
    cursor = 8 * 1024 * 1024
    offsets = {}
    for name, data in planted.items():
        cursor += noise.randrange(4, 20) * 1024 * 1024
        cursor = cursor // 4096 * 4096
        img[cursor:cursor + len(data)] = data
        offsets[name] = cursor
        cursor += len(data)
    # a partially overwritten photo: the header survives, the rest was reused -> NOT recoverable
    broken = photo_exif(scene("overwritten", (200, 80, 60)), "samsung", "SM-A546E", "2026-03-14 02:00", 31.52, 74.35)
    cursor = (cursor + 9 * 1024 * 1024) // 4096 * 4096
    img[cursor:cursor + len(broken) // 3] = broken[: len(broken) // 3]
    img[cursor + len(broken) // 3:cursor + len(broken)] = noise.randbytes(len(broken) - len(broken) // 3)

    p = write("usb_stick.dd", bytes(img), "2026-03-14 02:39")
    KEY.append(f"USB STICK IMAGE usb_stick.dd: {size // 1048576} MB raw image, files deleted (no file system)")
    KEY.append(f"  SHA-256 of image: {hashlib.sha256(img).hexdigest()}")
    KEY.append(f"  File carving should recover {len(planted)} files:")
    for name, data in planted.items():
        KEY.append(f"    offset {offsets[name]:>10}  {len(data):>8} bytes  {name}")
    KEY.append("  1 partially overwritten JPEG (near the end) is NOT recoverable - its structure is broken")
    del p
    return planted


# ------------------------------------------------------------- hash sets
def build_hashsets(usb: dict[str, bytes]) -> None:
    def h(b: bytes) -> str:
        return hashlib.sha256(b).hexdigest()
    bad = [(h(HASHES["dropper"]), "Trojan.Dropper.FakeUpdate (demo malware signature)"),
           (h(usb["clients_export.zip (stolen client list)"]), "Nexora Traders confidential client export (leaked data)"),
           (h(usb["wallet screenshot (PNG)"]), "Wallet screenshot from case 2026-109 (linked suspect)")]
    good = [(h(HASHES["handbook"]), "Nexora Traders standard document"),
            (h(HASHES["chart"]), "Nexora Traders standard document")]
    for name, rows, title in (("known_bad_demo.txt", bad, "KNOWN BAD"), ("known_good_demo.txt", good, "KNOWN GOOD")):
        lines = [f"# ForensicX demo hash set - {title}", "# format: sha256,description"] + [f"{a},{b}" for a, b in rows]
        write(f"hashsets/{name}", ("\n".join(lines) + "\n").encode())
    KEY.append("HASH SETS: import both files from device_case/hashsets/")
    KEY.append("  known_bad_demo.txt  -> 3 ALERTS: system_update.pdf (laptop), clients_export.zip + wallet PNG (carved from USB)")
    KEY.append("  known_good_demo.txt -> 2 files marked known-good: employee_handbook.docx, sales_chart.png")


def main() -> None:
    if os.path.exists(OUT):
        for d, _, fs in os.walk(OUT):
            for f in fs:
                os.chmod(os.path.join(d, f), 0o666)
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    KEY.extend(["EXPECTED RESULTS - device_case (fictional FIR 114/2026, FIA Cyber Crime Wing Lahore)", "=" * 78,
                "Suspect: K. Malik (Nexora Traders). Allegation: theft and sale of the client database.", ""])
    build_laptop()
    KEY.append("")
    build_android()
    KEY.append("")
    build_iphone()
    KEY.append("")
    usb = build_usb_image()
    KEY.append("")
    build_hashsets(usb)
    KEY.extend(["", "EXTENSION MISMATCH: laptop Downloads/system_update.pdf is really a Windows executable",
            "", "TIMELINE (14 Mar 2026): 01:15 dropper, 01:20 server-room photo, 01:50 wallet lookup, 01:55 'Sent' SMS,",
            "  02:05 SanDisk USB connected, 02:31 clients_full.csv on E:, 02:43 'Uploaded' SMS, 02:44 WeTransfer,",
            "  03:10 'how to delete usb history', 03:12 PowerShell Clear-EventLog; 16 Mar airport; 17 Mar Dubai."])
    with open(f"{OUT}_EXPECTED.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(KEY) + "\n")
    print("\n".join(KEY))
    print("\nFolder:", os.path.abspath(OUT))


if __name__ == "__main__":
    main()
