// =============================================================================
//  ForensicX - OpenMP shared-memory forensic engine
//
//  For every evidence file in a list it does, in parallel (one OpenMP loop):
//    * metadata extraction  (size, creation / modification / access time)
//    * SHA-256 hashing       (Windows CNG / BCrypt, hardware accelerated)
//    * file-signature read   (magic bytes -> detected type)
//    * keyword scan          (case-insensitive, plain-text files only)
//  then groups duplicate files by hash.
//
//  Run with --threads 1 for the sequential C++ baseline. The time this program
//  reports covers only the processing; it leaves out process start-up.
//
//  Usage:
//    forensic_omp.exe --list files.txt --out result.json --threads N
//                     [--keywords keywords.txt] [--no-keywords]
//
//  files.txt    : UTF-8, one absolute path per line
//  keywords.txt : UTF-8, one keyword per line
// =============================================================================
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <omp.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdint>
#include <fstream>
#include <map>
#include <string>
#include <unordered_map>
#include <vector>

#pragma comment(lib, "bcrypt.lib")

static const size_t READ_BUF = 1 << 20;                    // 1 MiB read blocks
static const uint64_t MAX_TEXT_SCAN = 64ull * 1024 * 1024;  // keyword-scan limit
static const int MAX_SNIPPETS = 3;
static const int SNIPPET_CTX = 60;

struct KeywordHit {
    std::string keyword;
    long long count = 0;
    std::vector<std::string> snippets;
};

struct FileResult {
    std::string path;
    uint64_t size = 0;
    double created = 0, modified = 0, accessed = 0;  // unix epoch seconds
    std::string sha256;
    std::string signature;
    std::string text_status;  // searched | not_text | too_large | skipped
    std::vector<KeywordHit> hits;
    std::string error;
    int thread = -1;
    double ms = 0;
};

// ---------------------------------------------------------------- utilities
static std::wstring utf8_to_wide(const std::string& s) {
    if (s.empty()) return L"";
    int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), nullptr, 0);
    std::wstring w(n, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), &w[0], n);
    return w;
}

static double filetime_to_unix(const FILETIME& ft) {
    ULARGE_INTEGER u;
    u.LowPart = ft.dwLowDateTime;
    u.HighPart = ft.dwHighDateTime;
    if (u.QuadPart == 0) return 0;
    // 100-ns intervals since 1601-01-01 -> seconds since 1970-01-01
    return (double)(u.QuadPart - 116444736000000000ULL) / 1e7;
}

static std::string json_escape(const std::string& s) {
    std::string o;
    o.reserve(s.size() + 8);
    for (unsigned char c : s) {
        switch (c) {
            case '"': o += "\\\""; break;
            case '\\': o += "\\\\"; break;
            case '\n': o += "\\n"; break;
            case '\r': o += "\\r"; break;
            case '\t': o += "\\t"; break;
            default:
                if (c < 0x20) {
                    char b[8];
                    snprintf(b, sizeof b, "\\u%04x", c);
                    o += b;
                } else {
                    o += (char)c;
                }
        }
    }
    return o;
}

static std::vector<std::string> read_lines(const std::string& path) {
    std::vector<std::string> out;
    std::ifstream in(utf8_to_wide(path), std::ios::binary);
    std::string line;
    bool first = true;
    while (std::getline(in, line)) {
        if (first && line.size() >= 3 && (unsigned char)line[0] == 0xEF &&
            (unsigned char)line[1] == 0xBB && (unsigned char)line[2] == 0xBF)
            line.erase(0, 3);  // strip BOM
        first = false;
        while (!line.empty() && (line.back() == '\r' || line.back() == '\n')) line.pop_back();
        if (!line.empty()) out.push_back(line);
    }
    return out;
}

// --------------------------------------------------------- file signatures
// Must stay in step with backend/forensicx/engine/signatures.py
static bool starts(const unsigned char* h, size_t n, const char* magic, size_t m, size_t off = 0) {
    return n >= off + m && memcmp(h + off, magic, m) == 0;
}

static bool looks_like_text(const unsigned char* h, size_t n) {
    if (n == 0) return false;
    size_t bad = 0;
    for (size_t i = 0; i < n; i++) {
        unsigned char c = h[i];
        if (c == 0) return false;
        if (c < 0x09 || (c > 0x0D && c < 0x20 && c != 0x1B)) bad++;
    }
    return bad * 100 / n < 5;
}

static std::string detect_signature(const unsigned char* h, size_t n) {
    if (n == 0) return "empty";
    if (starts(h, n, "%PDF-", 5)) return "pdf";
    if (starts(h, n, "\x89PNG\r\n\x1a\n", 8)) return "png";
    if (starts(h, n, "\xFF\xD8\xFF", 3)) return "jpeg";
    if (starts(h, n, "GIF87a", 6) || starts(h, n, "GIF89a", 6)) return "gif";
    if (starts(h, n, "BM", 2) && n >= 26) return "bmp";
    if (starts(h, n, "II*\0", 4) || starts(h, n, "MM\0*", 4)) return "tiff";
    if (starts(h, n, "RIFF", 4) && starts(h, n, "WEBP", 4, 8)) return "webp";
    if (starts(h, n, "RIFF", 4) && starts(h, n, "WAVE", 4, 8)) return "wav";
    if (starts(h, n, "RIFF", 4) && starts(h, n, "AVI ", 4, 8)) return "avi";
    if (starts(h, n, "ftyp", 4, 4)) return "mp4";
    if (starts(h, n, "ID3", 3)) return "mp3";
    if (starts(h, n, "PK\x03\x04", 4) || starts(h, n, "PK\x05\x06", 4)) return "zip";
    if (starts(h, n, "Rar!\x1a\x07", 6)) return "rar";
    if (starts(h, n, "7z\xBC\xAF\x27\x1C", 6)) return "7z";
    if (starts(h, n, "\x1F\x8B", 2)) return "gzip";
    if (starts(h, n, "\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1", 8)) return "ole2";
    if (starts(h, n, "SQLite format 3\0", 16)) return "sqlite";
    if (starts(h, n, "MZ", 2)) return "exe";
    if (starts(h, n, "\x7F" "ELF", 4)) return "elf";
    if (starts(h, n, "{\\rtf", 5)) return "rtf";
    if (starts(h, n, "\x4C\0\0\0\x01\x14\x02\0", 8)) return "lnk";
    if (looks_like_text(h, n)) return "text";
    return "unknown";
}

// ------------------------------------------------------------ keyword scan
static std::string make_snippet(const std::string& data, size_t pos, size_t klen) {
    size_t a = pos > (size_t)SNIPPET_CTX ? pos - SNIPPET_CTX : 0;
    size_t b = std::min(data.size(), pos + klen + SNIPPET_CTX);
    std::string s;
    bool space = false;
    for (size_t i = a; i < b; i++) {
        unsigned char c = (unsigned char)data[i];
        if (c == '\r' || c == '\n' || c == '\t' || c == ' ') {
            if (!space) s += ' ';
            space = true;
        } else if (c >= 0x20 || c >= 0x80) {
            s += (char)c;
            space = false;
        }
    }
    // never cut a UTF-8 sequence at the left edge
    size_t k = 0;
    while (k < s.size() && ((unsigned char)s[k] & 0xC0) == 0x80) k++;
    s.erase(0, k);
    while (!s.empty() && ((unsigned char)s.back() & 0x80)) {
        // drop a trailing partial sequence (keep it simple: trim continuation run)
        size_t i = s.size() - 1;
        while (i > 0 && ((unsigned char)s[i] & 0xC0) == 0x80) i--;
        unsigned char lead = (unsigned char)s[i];
        size_t need = (lead >= 0xF0) ? 4 : (lead >= 0xE0) ? 3 : (lead >= 0xC0) ? 2 : 1;
        if (s.size() - i < need) s.erase(i); else break;
    }
    return s;
}

static void scan_keywords(const std::string& data, const std::vector<std::string>& kw_lower,
                          std::vector<KeywordHit>& hits) {
    std::string lower(data);
    for (auto& ch : lower)
        if (ch >= 'A' && ch <= 'Z') ch = (char)(ch - 'A' + 'a');
    for (const auto& kw : kw_lower) {
        if (kw.empty()) continue;
        KeywordHit hit;
        hit.keyword = kw;
        size_t pos = lower.find(kw);
        while (pos != std::string::npos) {
            hit.count++;
            if ((int)hit.snippets.size() < MAX_SNIPPETS) hit.snippets.push_back(make_snippet(data, pos, kw.size()));
            pos = lower.find(kw, pos + kw.size());
        }
        if (hit.count > 0) hits.push_back(std::move(hit));
    }
}

// --------------------------------------------------------- per-file worker
static void process_file(FileResult& r, const std::vector<std::string>& kw_lower, bool do_keywords,
                         BCRYPT_ALG_HANDLE alg, std::vector<unsigned char>& buf) {
    auto t0 = std::chrono::steady_clock::now();
    std::wstring wpath = utf8_to_wide(r.path);

    // --- metadata
    WIN32_FILE_ATTRIBUTE_DATA fad;
    if (!GetFileAttributesExW(wpath.c_str(), GetFileExInfoStandard, &fad)) {
        r.error = "cannot stat file (error " + std::to_string(GetLastError()) + ")";
        return;
    }
    r.size = ((uint64_t)fad.nFileSizeHigh << 32) | fad.nFileSizeLow;
    r.created = filetime_to_unix(fad.ftCreationTime);
    r.modified = filetime_to_unix(fad.ftLastWriteTime);
    r.accessed = filetime_to_unix(fad.ftLastAccessTime);

    // --- open read-only, shared, sequential scan hint
    HANDLE h = CreateFileW(wpath.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                           nullptr, OPEN_EXISTING, FILE_FLAG_SEQUENTIAL_SCAN, nullptr);
    if (h == INVALID_HANDLE_VALUE) {
        r.error = "cannot open file (error " + std::to_string(GetLastError()) + ")";
        return;
    }

    BCRYPT_HASH_HANDLE hh = nullptr;
    BCryptCreateHash(alg, &hh, nullptr, 0, nullptr, 0, 0);

    unsigned char header[4096];
    size_t header_len = 0;
    std::string text;  // content kept for the keyword scan
    bool keep_text = do_keywords && r.size <= MAX_TEXT_SCAN;
    bool first_block = true;
    bool is_text = false;

    DWORD got = 0;
    while (ReadFile(h, buf.data(), (DWORD)buf.size(), &got, nullptr) && got > 0) {
        BCryptHashData(hh, buf.data(), got, 0);
        if (first_block) {
            header_len = std::min<size_t>(got, sizeof header);
            memcpy(header, buf.data(), header_len);
            r.signature = detect_signature(header, header_len);
            is_text = (r.signature == "text");
            if (is_text && keep_text) text.reserve((size_t)r.size);
            first_block = false;
        }
        if (is_text && keep_text) text.append((const char*)buf.data(), got);
    }
    CloseHandle(h);
    if (first_block) r.signature = "empty";

    unsigned char digest[32];
    BCryptFinishHash(hh, digest, 32, 0);
    BCryptDestroyHash(hh);
    static const char* hex = "0123456789abcdef";
    r.sha256.resize(64);
    for (int i = 0; i < 32; i++) {
        r.sha256[i * 2] = hex[digest[i] >> 4];
        r.sha256[i * 2 + 1] = hex[digest[i] & 15];
    }

    // --- keyword scan
    if (!do_keywords) r.text_status = "skipped";
    else if (!is_text) r.text_status = "not_text";
    else if (!keep_text) r.text_status = "too_large";
    else {
        r.text_status = "searched";
        scan_keywords(text, kw_lower, r.hits);
    }

    r.ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
}

// --------------------------------------------------------------------- main
int main(int argc, char** argv) {
    std::string list_path, out_path, kw_path;
    int threads = omp_get_max_threads();
    bool do_keywords = true;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--list" && i + 1 < argc) list_path = argv[++i];
        else if (a == "--out" && i + 1 < argc) out_path = argv[++i];
        else if (a == "--keywords" && i + 1 < argc) kw_path = argv[++i];
        else if (a == "--threads" && i + 1 < argc) threads = std::max(1, atoi(argv[++i]));
        else if (a == "--no-keywords") do_keywords = false;
        else if (a == "--info") {
            printf("{\"engine\":\"forensic_omp\",\"openmp\":%d,\"max_threads\":%d,\"procs\":%d}\n",
                   (int)_OPENMP, omp_get_max_threads(), omp_get_num_procs());
            return 0;
        }
    }
    if (list_path.empty() || out_path.empty()) {
        fprintf(stderr, "usage: forensic_omp --list files.txt --out result.json [--threads N] [--keywords kw.txt]\n");
        return 2;
    }

    std::vector<std::string> paths = read_lines(list_path);
    std::vector<std::string> kw_lower;
    if (!kw_path.empty()) {
        for (auto k : read_lines(kw_path)) {
            for (auto& ch : k)
                if (ch >= 'A' && ch <= 'Z') ch = (char)(ch - 'A' + 'a');
            kw_lower.push_back(k);
        }
    }
    if (kw_lower.empty()) do_keywords = false;

    BCRYPT_ALG_HANDLE alg = nullptr;
    if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, nullptr, 0) != 0) {
        fprintf(stderr, "BCryptOpenAlgorithmProvider failed\n");
        return 3;
    }

    const long long n = (long long)paths.size();
    std::vector<FileResult> results(n);
    for (long long i = 0; i < n; i++) results[i].path = paths[i];

    omp_set_num_threads(threads);
    auto t0 = std::chrono::steady_clock::now();

    // ===== OpenMP parallel region: metadata + SHA-256 + signature + keywords =====
    // dynamic scheduling: file sizes vary a lot, so threads take the next
    // file as soon as they are free (load balancing).
#pragma omp parallel
    {
        std::vector<unsigned char> buf(READ_BUF);  // private per-thread buffer
        int tid = omp_get_thread_num();
#pragma omp for schedule(dynamic, 1)
        for (long long i = 0; i < n; i++) {
            process_file(results[i], kw_lower, do_keywords, alg, buf);
            results[i].thread = tid;
        }
    }

    auto t1 = std::chrono::steady_clock::now();

    // ===== duplicate detection: group by hash =====
    std::unordered_map<std::string, std::vector<long long>> groups;
    for (long long i = 0; i < n; i++)
        if (results[i].error.empty() && !results[i].sha256.empty()) groups[results[i].sha256].push_back(i);
    std::vector<std::vector<long long>> dups;
    for (auto& g : groups)
        if (g.second.size() > 1) dups.push_back(g.second);
    std::sort(dups.begin(), dups.end());

    auto t2 = std::chrono::steady_clock::now();
    BCryptCloseAlgorithmProvider(alg, 0);

    double parallel_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    double total_ms = std::chrono::duration<double, std::milli>(t2 - t0).count();

    // per-thread statistics
    std::map<int, std::pair<long long, uint64_t>> per_thread;
    std::map<int, double> per_thread_ms;
    uint64_t total_bytes = 0;
    for (auto& r : results) {
        per_thread[r.thread].first++;
        per_thread[r.thread].second += r.size;
        per_thread_ms[r.thread] += r.ms;
        total_bytes += r.size;
    }

    // ===== write JSON =====
    FILE* f = _wfopen(utf8_to_wide(out_path).c_str(), L"wb");
    if (!f) {
        fprintf(stderr, "cannot write %s\n", out_path.c_str());
        return 4;
    }
    fprintf(f, "{\"engine\":\"openmp\",\"threads\":%d,\"files_count\":%lld,\"total_bytes\":%llu,", threads, n,
            (unsigned long long)total_bytes);
    fprintf(f, "\"parallel_ms\":%.3f,\"total_ms\":%.3f,\"thread_stats\":[", parallel_ms, total_ms);
    bool first = true;
    for (auto& kv : per_thread) {
        fprintf(f, "%s{\"thread\":%d,\"files\":%lld,\"bytes\":%llu,\"busy_ms\":%.3f}", first ? "" : ",", kv.first,
                kv.second.first, (unsigned long long)kv.second.second, per_thread_ms[kv.first]);
        first = false;
    }
    fprintf(f, "],\"duplicates\":[");
    for (size_t g = 0; g < dups.size(); g++) {
        fprintf(f, "%s[", g ? "," : "");
        for (size_t j = 0; j < dups[g].size(); j++) fprintf(f, "%s%lld", j ? "," : "", dups[g][j]);
        fprintf(f, "]");
    }
    fprintf(f, "],\"files\":[");
    for (long long i = 0; i < n; i++) {
        const FileResult& r = results[i];
        fprintf(f, "%s\n{\"path\":\"%s\",\"size\":%llu,\"created\":%.3f,\"modified\":%.3f,\"accessed\":%.3f,",
                i ? "," : "", json_escape(r.path).c_str(), (unsigned long long)r.size, r.created, r.modified,
                r.accessed);
        fprintf(f, "\"sha256\":\"%s\",\"signature\":\"%s\",\"text_status\":\"%s\",\"thread\":%d,\"ms\":%.3f,",
                r.sha256.c_str(), r.signature.c_str(), r.text_status.c_str(), r.thread, r.ms);
        fprintf(f, "\"error\":%s%s%s,\"hits\":[", r.error.empty() ? "" : "\"",
                r.error.empty() ? "null" : json_escape(r.error).c_str(), r.error.empty() ? "" : "\"");
        for (size_t k = 0; k < r.hits.size(); k++) {
            const KeywordHit& h = r.hits[k];
            fprintf(f, "%s{\"keyword\":\"%s\",\"count\":%lld,\"snippets\":[", k ? "," : "",
                    json_escape(h.keyword).c_str(), h.count);
            for (size_t s = 0; s < h.snippets.size(); s++)
                fprintf(f, "%s\"%s\"", s ? "," : "", json_escape(h.snippets[s]).c_str());
            fprintf(f, "]}");
        }
        fprintf(f, "]}");
    }
    fprintf(f, "\n]}\n");
    fclose(f);
    return 0;
}
