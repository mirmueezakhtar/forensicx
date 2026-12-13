"""Device artifact extraction: browser, Windows, mobile and photo metadata.

Each parser only READS evidence. SQLite databases are opened with
mode=ro&immutable=1, so SQLite never creates a journal or WAL file next to the
evidence and never changes it.

Supported artifacts
  * Chrome / Edge "History"             visits and downloads
  * Firefox places.sqlite               visits
  * Windows setupapi.dev.log            USB storage devices first connected
  * Windows *.lnk (Recent)              recently opened files, target drive type, times
  * PowerShell ConsoleHost_history.txt  typed commands
  * Android mmssms.db / calllog.db / contacts2.db
  * iOS sms.db                          iMessage / SMS
  * JPEG / TIFF EXIF                    camera, time taken, GPS position
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
import struct
import time
from pathlib import Path

from . import db

WEBKIT_EPOCH = 11644473600          # seconds between 1601-01-01 and 1970-01-01
APPLE_EPOCH = 978307200             # seconds between 1970-01-01 and 2001-01-01


def _ro(path: str) -> sqlite3.Connection:
    uri = Path(path).resolve().as_uri() + "?mode=ro&immutable=1"
    c = sqlite3.connect(uri, uri=True)
    c.row_factory = sqlite3.Row
    return c


def _tables(c: sqlite3.Connection) -> set[str]:
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}


# ------------------------------------------------------------------- browser
def chrome_history(path: str) -> list[dict]:
    out = []
    with _ro(path) as c:
        t = _tables(c)
        if {"urls", "visits"} <= t:
            for r in c.execute("SELECT u.url, u.title, v.visit_time FROM visits v JOIN urls u ON u.id=v.url ORDER BY v.visit_time"):
                out.append({"kind": "browser_visit", "ts": r["visit_time"] / 1e6 - WEBKIT_EPOCH if r["visit_time"] else None,
                            "title": r["title"] or r["url"], "detail": {"url": r["url"], "browser": "Chrome/Edge"}})
        if "downloads" in t:
            chain = "downloads_url_chains" in t
            q = ("SELECT d.target_path, d.start_time, d.total_bytes, d.mime_type, "
                 + ("(SELECT url FROM downloads_url_chains c WHERE c.id=d.id ORDER BY chain_index DESC LIMIT 1)" if chain else "NULL")
                 + " AS url FROM downloads d")
            for r in c.execute(q):
                out.append({"kind": "browser_download", "ts": r["start_time"] / 1e6 - WEBKIT_EPOCH if r["start_time"] else None,
                            "title": os.path.basename((r["target_path"] or "").replace("\\", "/")) or "(download)",
                            "detail": {"path": r["target_path"], "url": r["url"], "bytes": r["total_bytes"],
                                       "mime": r["mime_type"], "browser": "Chrome/Edge"}})
    return out


def firefox_history(path: str) -> list[dict]:
    out = []
    with _ro(path) as c:
        if {"moz_places", "moz_historyvisits"} <= _tables(c):
            for r in c.execute("""SELECT p.url, p.title, v.visit_date FROM moz_historyvisits v
                                  JOIN moz_places p ON p.id=v.place_id ORDER BY v.visit_date"""):
                out.append({"kind": "browser_visit", "ts": r["visit_date"] / 1e6 if r["visit_date"] else None,
                            "title": r["title"] or r["url"], "detail": {"url": r["url"], "browser": "Firefox"}})
    return out


# ------------------------------------------------------------------- windows
_SETUPAPI_DEV = re.compile(r">>>\s+\[Device Install \(Hardware initiated\) - (USBSTOR\\[^\]]+)\]")
_SETUPAPI_START = re.compile(r">>>\s+Section start (\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})")


def setupapi(path: str) -> list[dict]:
    out = []
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    for i, ln in enumerate(lines):
        m = _SETUPAPI_DEV.search(ln)
        if not m:
            continue
        dev = m.group(1)
        ts = None
        for nxt in lines[i + 1:i + 4]:
            s = _SETUPAPI_START.search(nxt)
            if s:
                ts = dt.datetime.strptime(s.group(1), "%Y/%m/%d %H:%M:%S").timestamp()
                break
        parts = dev.split("\\")
        ident = parts[1] if len(parts) > 1 else dev
        fields = dict(x.split("_", 1) for x in ident.split("&") if "_" in x)
        serial = parts[2].split("&")[0] if len(parts) > 2 else ""
        vendor, product = fields.get("Ven", "?"), fields.get("Prod", "?").replace("_", " ")
        out.append({"kind": "usb_device", "ts": ts, "title": f"{vendor} {product}",
                    "detail": {"vendor": vendor, "product": product, "revision": fields.get("Rev"), "serial": serial,
                               "device_id": dev, "event": "first connected (driver installed)"}})
    return out


def _filetime(v: int) -> float | None:
    return v / 1e7 - WEBKIT_EPOCH if v else None


DRIVE_TYPES = {0: "unknown", 1: "no root dir", 2: "REMOVABLE", 3: "fixed", 4: "network", 5: "CD-ROM", 6: "RAM disk"}


def lnk(path: str) -> list[dict]:
    """Windows shortcut (MS-SHLLINK): target path, drive type and target times."""
    data = Path(path).read_bytes()
    if len(data) < 76 or data[:4] != b"\x4C\x00\x00\x00":
        return []
    flags, = struct.unpack_from("<I", data, 20)
    ctime, atime, mtime = struct.unpack_from("<QQQ", data, 28)
    size, = struct.unpack_from("<I", data, 52)
    p = 76
    if flags & 0x1:  # HasLinkTargetIDList
        idl, = struct.unpack_from("<H", data, p)
        p += 2 + idl
    target, drive = None, None
    if flags & 0x2 and p + 28 <= len(data):  # HasLinkInfo
        info_size, hdr, info_flags, vol_off, base_off = struct.unpack_from("<IIIII", data, p)
        if info_flags & 1:
            if vol_off and p + vol_off + 8 <= len(data):
                drive = DRIVE_TYPES.get(struct.unpack_from("<I", data, p + vol_off + 4)[0], "unknown")
            end = data.index(b"\x00", p + base_off)
            target = data[p + base_off:end].decode("cp1252", "replace")
    if not target:
        return []
    return [{"kind": "recent_file", "ts": _filetime(mtime) or _filetime(atime), "title": target,
             "detail": {"target": target, "drive_type": drive, "target_size": size, "created": _filetime(ctime),
                        "accessed": _filetime(atime), "modified": _filetime(mtime), "shortcut": os.path.basename(path)}}]


def powershell_history(path: str, fallback_ts: float | None) -> list[dict]:
    cmds = [ln.strip() for ln in Path(path).read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    # the file holds no timestamps; every command is dated by the file's modification time
    return [{"kind": "shell_command", "ts": fallback_ts, "title": cmd,
             "detail": {"order": i + 1, "of": len(cmds), "shell": "PowerShell", "note": "time = history file last modified"}}
            for i, cmd in enumerate(cmds)]


# -------------------------------------------------------------------- mobile
SMS_TYPE = {1: "received", 2: "sent", 3: "draft", 4: "outbox", 5: "failed", 6: "queued"}
CALL_TYPE = {1: "incoming", 2: "outgoing", 3: "missed", 4: "voicemail", 5: "rejected", 6: "blocked"}


def android_sms(path: str) -> list[dict]:
    with _ro(path) as c:
        if "sms" not in _tables(c):
            return []
        return [{"kind": "sms", "ts": r["date"] / 1000 if r["date"] else None, "title": r["body"] or "",
                 "detail": {"party": r["address"], "direction": SMS_TYPE.get(r["type"], str(r["type"])), "platform": "Android"}}
                for r in c.execute("SELECT address, date, type, body FROM sms ORDER BY date")]


def android_calls(path: str) -> list[dict]:
    with _ro(path) as c:
        if "calls" not in _tables(c):
            return []
        cols = {r[1] for r in c.execute("PRAGMA table_info(calls)")}
        name = "name" if "name" in cols else "NULL"
        return [{"kind": "call", "ts": r["date"] / 1000 if r["date"] else None,
                 "title": f"{CALL_TYPE.get(r['type'], r['type'])} {r['number']}",
                 "detail": {"party": r["number"], "name": r["nm"], "direction": CALL_TYPE.get(r["type"], str(r["type"])),
                            "duration_s": r["duration"], "platform": "Android"}}
                for r in c.execute(f"SELECT number, date, duration, type, {name} AS nm FROM calls ORDER BY date")]


def android_contacts(path: str) -> list[dict]:
    with _ro(path) as c:
        if not {"raw_contacts", "data", "mimetypes"} <= _tables(c):
            return []
        people: dict[int, dict] = {}
        for r in c.execute("""SELECT rc._id id, rc.display_name name, m.mimetype mt, d.data1 v FROM data d
                              JOIN mimetypes m ON m._id=d.mimetype_id JOIN raw_contacts rc ON rc._id=d.raw_contact_id"""):
            p = people.setdefault(r["id"], {"name": r["name"], "phones": [], "emails": []})
            if r["mt"].endswith("/phone_v2"):
                p["phones"].append(r["v"])
            elif r["mt"].endswith("/email_v2"):
                p["emails"].append(r["v"])
        return [{"kind": "contact", "ts": None, "title": p["name"] or "(no name)", "detail": {**p, "platform": "Android"}}
                for p in people.values()]


def ios_sms(path: str) -> list[dict]:
    with _ro(path) as c:
        if not {"message", "handle"} <= _tables(c):
            return []
        out = []
        for r in c.execute("""SELECT m.text, m.date, m.is_from_me, h.id party FROM message m
                              LEFT JOIN handle h ON h.ROWID=m.handle_id ORDER BY m.date"""):
            d = r["date"] or 0
            secs = d / 1e9 if d > 1e11 else d   # newer iOS stores nanoseconds
            out.append({"kind": "sms", "ts": secs + APPLE_EPOCH if d else None, "title": r["text"] or "",
                        "detail": {"party": r["party"], "direction": "sent" if r["is_from_me"] else "received", "platform": "iOS"}})
        return out


# ---------------------------------------------------------------------- EXIF
def _rat(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return float(v[0]) / float(v[1]) if isinstance(v, tuple) and v[1] else 0.0


def exif(path: str) -> dict | None:
    try:
        from PIL import Image
    except ImportError:
        return None
    with Image.open(path) as im:
        ex = im.getexif()
        if not ex:
            return None
        sub = ex.get_ifd(0x8769)
        taken = sub.get(0x9003) or ex.get(0x0132)
        ts = None
        if taken:
            try:
                ts = dt.datetime.strptime(str(taken).strip("\x00"), "%Y:%m:%d %H:%M:%S").timestamp()
            except ValueError:
                pass
        lat = lon = None
        gps = ex.get_ifd(0x8825)
        if gps and 2 in gps and 4 in gps:
            d, m, s = (_rat(x) for x in gps[2])
            lat = (d + m / 60 + s / 3600) * (-1 if str(gps.get(1, "N")).upper().startswith("S") else 1)
            d, m, s = (_rat(x) for x in gps[4])
            lon = (d + m / 60 + s / 3600) * (-1 if str(gps.get(3, "E")).upper().startswith("W") else 1)
        return {"make": str(ex.get(0x010F) or "").strip("\x00 ") or None, "model": str(ex.get(0x0110) or "").strip("\x00 ") or None,
                "taken": ts, "lat": lat, "lon": lon, "software": str(ex.get(0x0131) or "").strip("\x00 ") or None}


# ----------------------------------------------------------------- dispatcher
def classify(rel_path: str, signature: str | None) -> str | None:
    p = rel_path.replace("\\", "/").lower()
    name = p.rsplit("/", 1)[-1]
    if signature == "sqlite":
        if name == "history" and ("chrome" in p or "edge" in p or "chromium" in p or "brave" in p):
            return "chrome"
        if name == "places.sqlite":
            return "firefox"
        if name == "mmssms.db":
            return "android_sms"
        if name == "calllog.db":
            return "android_calls"
        if name == "contacts2.db":
            return "android_contacts"
        if name == "sms.db":
            return "ios_sms"
    if name == "setupapi.dev.log":
        return "setupapi"
    if signature == "lnk" or name.endswith(".lnk"):
        return "lnk"
    if name == "consolehost_history.txt":
        return "powershell"
    if signature in ("jpeg", "tiff"):
        return "exif"
    return None


def extract_case(case_id: int, job: dict | None = None) -> dict:
    """(Re)build the artifact and EXIF tables of a case from its analysed evidence."""
    files = db.rows("SELECT id, rel_path, abs_path, signature, modified, error FROM evidence WHERE case_id=? AND error IS NULL",
                    (case_id,))
    t0 = time.perf_counter()
    found: list[tuple[int, dict]] = []
    exifs: list[tuple[int, dict]] = []
    errors: list[str] = []
    todo = [(f, classify(f["rel_path"], f["signature"])) for f in files]
    todo = [(f, k) for f, k in todo if k]
    if job is not None:
        job["stage"] = f"Extracting device artifacts ({len(todo)} candidate files)"
        job["done"], job["total"] = 0, len(todo)
    for i, (f, kind) in enumerate(todo):
        p = f["abs_path"]
        try:
            if kind == "exif":
                e = exif(p)
                if e:
                    exifs.append((f["id"], e))
            else:
                parser = {"chrome": chrome_history, "firefox": firefox_history, "android_sms": android_sms,
                          "android_calls": android_calls, "android_contacts": android_contacts, "ios_sms": ios_sms,
                          "setupapi": setupapi, "lnk": lnk}.get(kind)
                items = powershell_history(p, f["modified"]) if kind == "powershell" else parser(p)
                found += [(f["id"], it) for it in items]
        except Exception as ex:  # corrupt or unexpected database: report, keep going
            errors.append(f"{f['rel_path']}: {type(ex).__name__}: {ex}"[:300])
        if job is not None:
            job["done"] = i + 1
    with db.tx() as c:
        c.execute("DELETE FROM artifacts WHERE case_id=?", (case_id,))
        c.execute("DELETE FROM exif WHERE case_id=?", (case_id,))
        for ev_id, it in found:
            c.execute("INSERT INTO artifacts(case_id, evidence_id, kind, ts, title, detail) VALUES(?,?,?,?,?,?)",
                      (case_id, ev_id, it["kind"], it["ts"], it["title"][:2000], json.dumps(it["detail"])))
        for ev_id, e in exifs:
            c.execute("INSERT INTO exif(evidence_id, case_id, make, model, taken, lat, lon, software) VALUES(?,?,?,?,?,?,?,?)",
                      (ev_id, case_id, e["make"], e["model"], e["taken"], e["lat"], e["lon"], e["software"]))
    counts: dict[str, int] = {}
    for _, it in found:
        counts[it["kind"]] = counts.get(it["kind"], 0) + 1
    counts["photos_exif"] = len(exifs)
    counts["photos_gps"] = sum(1 for _, e in exifs if e["lat"] is not None)
    return {"counts": counts, "errors": errors, "seconds": time.perf_counter() - t0}
