"""Build a small test evidence folder whose correct results are known in advance.

    python scripts/make_test_case.py            ->  test_evidence/  and  test_evidence_EXPECTED.txt

Every file is synthetic. The script plants duplicates, extension mismatches,
keywords and timestamps, then writes the results ForensicX should report.
"""
from __future__ import annotations

import datetime as dt
import os
import random

import shutil
import sys

sys.path.insert(0, os.path.dirname(__file__))
from generate_evidence import make_docx, make_jpeg, make_pdf, make_png  # noqa: E402

OUT = "test_evidence"
KEYWORDS = ["password", "bitcoin", "confidential", "wire transfer", "offshore"]
rng = random.Random(2026)


def ts(s: str) -> float:
    return dt.datetime.fromisoformat(s).timestamp()


FILES: dict[str, tuple[bytes, str]] = {}  # rel path -> (content, modified time)

notes = ("Meeting notes - 12 March 2026\n"
         "Ali said the server password was shared over chat.\n"
         "Payment to be made in bitcoin before Friday.\n"
         "Reminder: change the admin password after the audit.\n").encode()
FILES["documents/meeting_notes.txt"] = (notes, "2026-03-12 10:15")

FILES["documents/contract.docx"] = (make_docx(
    "SERVICE AGREEMENT\nThis document is strictly confidential.\n"
    "The parties agree to keep all terms confidential for five years.\nSigned, Director"), "2026-02-20 16:40")

FILES["documents/bank_statement.pdf"] = (make_pdf([
    "Monthly statement - March 2026",
    "14-03-2026  Wire transfer to offshore account   USD 48,000",
    "15-03-2026  Wire transfer reference 99812          USD 2,500",
    "Account held at offshore branch, Cayman"]), "2026-03-15 09:05")

log = []
t = dt.datetime(2026, 3, 14, 1, 0)
for i in range(40):
    t += dt.timedelta(minutes=7)
    ev = ["login success", "login failed: wrong password", "file accessed", "usb connected"][i % 4]
    log.append(f"{t.isoformat()} host-03 user{i % 5} {ev}")
FILES["logs/auth.log"] = ("\n".join(log).encode(), "2026-03-14 05:40")

FILES["financial/transactions.csv"] = (
    b"date,counterparty,amount,memo\n"
    b"2026-03-01,Vendor A,1200.00,invoice 331\n"
    b"2026-03-10,Unknown,9000.00,bitcoin purchase\n"
    b"2026-03-14,Offshore Holdings,48000.00,wire transfer\n"
    b"2026-03-15,Offshore Holdings,2500.00,wire transfer\n", "2026-03-16 18:30")

FILES["images/photo1.png"] = (make_png(rng, 120_000), "2025-12-25 14:00")
FILES["images/photo2.jpg"] = (make_jpeg(rng, 90_000), "2026-01-03 11:20")

# duplicates: exact copies under different names
FILES["copies/photo1_copy.png"] = (FILES["images/photo1.png"][0], "2026-03-14 02:10")
FILES["copies/notes_backup.txt"] = (notes, "2026-03-14 02:12")
FILES["copies/old/notes_old.txt"] = (notes, "2026-03-13 22:00")

# extension mismatches: content does not match the extension
FILES["misc/holiday.jpg"] = (make_pdf(["Private list", "password: Summer2026!"]), "2026-03-14 02:30")
FILES["misc/readme.txt"] = (make_png(rng, 30_000), "2026-03-14 02:31")
FILES["misc/invoice.pdf"] = (b"MZ\x90\x00\x03\x00\x00\x00" + rng.randbytes(20_000), "2026-03-14 02:33")

# edge cases
FILES["misc/empty.dat"] = (b"", "2026-03-14 03:00")
FILES["misc/tamper_me.txt"] = (b"This file is used to test integrity verification.\n", "2026-03-14 03:05")


def main() -> None:
    if os.path.exists(OUT):
        for d, _, fs in os.walk(OUT):
            for f in fs:
                os.chmod(os.path.join(d, f), 0o666)
        shutil.rmtree(OUT)
    for rel, (data, mtime) in FILES.items():
        p = os.path.join(OUT, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        os.utime(p, (ts(mtime), ts(mtime)))

    # work out the keyword hits a correct search must find
    text_like = {r: d for r, (d, _) in FILES.items() if r.endswith((".txt", ".log", ".csv")) and not r.endswith("readme.txt")}
    lines = ["EXPECTED RESULTS for test_evidence/", "=" * 40,
             f"Total files: {len(FILES)}", ""]
    lines += ["DUPLICATE GROUPS (2):",
              "  1) documents/meeting_notes.txt = copies/notes_backup.txt = copies/old/notes_old.txt  (3 copies)",
              "  2) images/photo1.png = copies/photo1_copy.png  (2 copies)", ""]
    lines += ["EXTENSION MISMATCHES (3):",
              "  misc/holiday.jpg  -> actually a PDF document",
              "  misc/readme.txt   -> actually a PNG image",
              "  misc/invoice.pdf  -> actually a Windows executable", ""]
    lines += ["KEYWORD HITS (keywords: " + ", ".join(KEYWORDS) + "):"]
    plain = {r: d.lower() for r, d in text_like.items()}
    plain["documents/contract.docx"] = b"service agreement this document is strictly confidential. the parties agree to keep all terms confidential for five years. signed, director"
    plain["documents/bank_statement.pdf"] = b"\n".join(x.lower().encode() for x in [
        "Monthly statement - March 2026", "14-03-2026  Wire transfer to offshore account   USD 48,000",
        "15-03-2026  Wire transfer reference 99812          USD 2,500", "Account held at offshore branch, Cayman"])
    plain["misc/holiday.jpg"] = b"private list password: summer2026!"
    for rel in sorted(plain):
        found = [f"{k} x{plain[rel].count(k.encode())}" for k in KEYWORDS if plain[rel].count(k.encode())]
        if found:
            lines.append(f"  {rel:32} {', '.join(found)}")
    lines += ["", "NOT SEARCHABLE (binary formats): images/photo1.png, images/photo2.jpg, copies/photo1_copy.png,",
              "  misc/readme.txt, misc/invoice.pdf, misc/empty.dat", "",
              "TIMELINE: filter 2026-03-14 to 2026-03-14 (modified) -> 8 events, the night of the incident:",
              "  auth.log, photo1_copy.png, notes_backup.txt, holiday.jpg, readme.txt, invoice.pdf, empty.dat, tamper_me.txt", "",
              "INTEGRITY: after the first analysis all files are Verified.",
              "  Then edit misc/tamper_me.txt (add one character, save) and press 'Verify integrity now'",
              "  -> exactly 1 file shows MODIFIED. Delete a file -> it shows MISSING."]
    with open(f"{OUT}_EXPECTED.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nTest folder: {os.path.abspath(OUT)}")


if __name__ == "__main__":
    main()
