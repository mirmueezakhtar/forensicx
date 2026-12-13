"""File-signature (magic number) detection and extension-mismatch checks.

The detection rules match native/forensic_omp.cpp (detect_signature), so every
engine labels a file the same way.
"""
from __future__ import annotations

HEADER_BYTES = 4096


def _looks_like_text(h: bytes) -> bool:
    if not h:
        return False
    bad = 0
    for c in h:
        if c == 0:
            return False
        if c < 0x09 or (0x0D < c < 0x20 and c != 0x1B):
            bad += 1
    return bad * 100 // len(h) < 5


def detect_signature(h: bytes) -> str:
    n = len(h)
    if n == 0:
        return "empty"
    if h.startswith(b"%PDF-"):
        return "pdf"
    if h.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if h.startswith(b"\xFF\xD8\xFF"):
        return "jpeg"
    if h.startswith(b"GIF87a") or h.startswith(b"GIF89a"):
        return "gif"
    if h.startswith(b"BM") and n >= 26:
        return "bmp"
    if h.startswith(b"II*\x00") or h.startswith(b"MM\x00*"):
        return "tiff"
    if h.startswith(b"RIFF") and h[8:12] == b"WEBP":
        return "webp"
    if h.startswith(b"RIFF") and h[8:12] == b"WAVE":
        return "wav"
    if h.startswith(b"RIFF") and h[8:12] == b"AVI ":
        return "avi"
    if h[4:8] == b"ftyp":
        return "mp4"
    if h.startswith(b"ID3"):
        return "mp3"
    if h.startswith(b"PK\x03\x04") or h.startswith(b"PK\x05\x06"):
        return "zip"
    if h.startswith(b"Rar!\x1a\x07"):
        return "rar"
    if h.startswith(b"7z\xBC\xAF\x27\x1C"):
        return "7z"
    if h.startswith(b"\x1F\x8B"):
        return "gzip"
    if h.startswith(b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"):
        return "ole2"
    if h.startswith(b"SQLite format 3\x00"):
        return "sqlite"
    if h.startswith(b"MZ"):
        return "exe"
    if h.startswith(b"\x7FELF"):
        return "elf"
    if h.startswith(b"{\\rtf"):
        return "rtf"
    if h.startswith(b"\x4C\x00\x00\x00\x01\x14\x02\x00"):
        return "lnk"
    if _looks_like_text(h):
        return "text"
    return "unknown"


# signature label -> (human description, extensions that are consistent with it)
SIGNATURE_INFO: dict[str, tuple[str, set[str]]] = {
    "pdf": ("PDF document", {"pdf"}),
    "png": ("PNG image", {"png"}),
    "jpeg": ("JPEG image", {"jpg", "jpeg", "jpe", "jfif"}),
    "gif": ("GIF image", {"gif"}),
    "bmp": ("Bitmap image", {"bmp", "dib"}),
    "tiff": ("TIFF image", {"tif", "tiff"}),
    "webp": ("WebP image", {"webp"}),
    "wav": ("WAV audio", {"wav"}),
    "avi": ("AVI video", {"avi"}),
    "mp4": ("MP4/MOV media", {"mp4", "m4a", "m4v", "mov", "3gp", "heic"}),
    "mp3": ("MP3 audio", {"mp3"}),
    "zip": ("ZIP container", {"zip", "docx", "xlsx", "pptx", "odt", "ods", "odp", "jar", "apk", "epub"}),
    "rar": ("RAR archive", {"rar"}),
    "7z": ("7-Zip archive", {"7z"}),
    "gzip": ("GZIP archive", {"gz", "tgz"}),
    "ole2": ("MS Office 97-2003 / OLE2", {"doc", "xls", "ppt", "msg"}),
    "sqlite": ("SQLite database", {"sqlite", "db", "sqlite3"}),
    "exe": ("Windows executable", {"exe", "dll", "sys", "scr", "com"}),
    "elf": ("ELF executable", {"elf", "so", "o", "bin", ""}),
    "rtf": ("Rich Text document", {"rtf"}),
    "lnk": ("Windows shortcut (LNK)", {"lnk"}),
    "text": ("Plain text", {
        "txt", "log", "csv", "tsv", "json", "xml", "html", "htm", "md", "ini", "cfg", "conf", "yaml",
        "yml", "py", "js", "ts", "c", "cpp", "h", "java", "sql", "sh", "bat", "ps1", "eml", "css",
        "svg", "rtf", "lst", "dat", "",
    }),
    "empty": ("Empty file", set()),
    "unknown": ("Unknown binary", set()),
}

# extensions whose expected signature we know (used to report mismatches)
EXPECTED_BY_EXT: dict[str, str] = {}
for _label, (_desc, _exts) in SIGNATURE_INFO.items():
    for _e in _exts:
        if _e and _label not in ("text",):
            EXPECTED_BY_EXT.setdefault(_e, _label)
for _e in SIGNATURE_INFO["text"][1]:
    if _e:
        EXPECTED_BY_EXT.setdefault(_e, "text")


def describe(label: str) -> str:
    return SIGNATURE_INFO.get(label, (label, set()))[0]


def check_mismatch(label: str, ext: str) -> tuple[bool, str]:
    """Return (mismatch, explanation) for a detected signature vs. the file extension."""
    ext = ext.lower().lstrip(".")
    if label in ("empty",):
        return False, "Empty file - no signature to compare"
    if label == "unknown":
        expected = EXPECTED_BY_EXT.get(ext)
        if expected and expected != "text":
            return True, f"Extension .{ext} expects {describe(expected)} but no matching signature was found"
        return False, "No known signature"
    consistent = SIGNATURE_INFO.get(label, ("", set()))[1]
    if ext in consistent:
        return False, f"Signature matches .{ext}"
    if ext == "":
        # many genuine system files have no extension (Chrome "History", Android databases);
        # only a WRONG extension is treated as disguise
        return False, f"No extension; content is {describe(label)}"
    return True, f"Extension .{ext} but content is {describe(label)}"
