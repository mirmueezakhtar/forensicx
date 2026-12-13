// =============================================================================
//  ForensicX - parallel file-carving engine (OpenMP)
//
//  Recovers deleted or unallocated files from a raw disk image (.dd/.img/.raw)
//  by finding file headers and checking each file's internal structure:
//    JPEG (marker walk) · PNG (chunk walk) · GIF (block walk) · PDF (%%EOF)
//    ZIP/DOCX/XLSX (end-of-central-directory) · SQLite (page count) · BMP
//
//  The image is memory-mapped read-only. The byte range [start, start+length)
//  is split among OpenMP threads, and each thread looks for headers in its part.
//  A file may run past the end of a thread's part. Hits that lie inside a
//  larger carved file are removed afterwards, so the result does not depend on
//  the thread count. The image is never written.
//
//  Usage:
//    forensic_carve.exe --image disk.dd --out result.json [--threads N]
//                       [--start BYTES] [--length BYTES] [--max-size BYTES]
// =============================================================================
#define NOMINMAX
#include <windows.h>
#include <omp.h>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

struct Hit {
    uint64_t offset, length;
    const char* type;
    int thread;
};

static const uint8_t* D;   // mapped image
static uint64_t N;         // image size
static uint64_t MAXSZ = 64ull << 20;

static inline uint32_t be16(uint64_t p) { return (uint32_t(D[p]) << 8) | D[p + 1]; }
static inline uint32_t be32(uint64_t p) { return (uint32_t(D[p]) << 24) | (uint32_t(D[p + 1]) << 16) | (uint32_t(D[p + 2]) << 8) | D[p + 3]; }
static inline uint32_t le16(uint64_t p) { return D[p] | (uint32_t(D[p + 1]) << 8); }
static inline uint32_t le32(uint64_t p) { return D[p] | (uint32_t(D[p + 1]) << 8) | (uint32_t(D[p + 2]) << 16) | (uint32_t(D[p + 3]) << 24); }
static inline uint64_t lim(uint64_t o) { return std::min(N, o + MAXSZ); }

// ---- JPEG: walk the markers; after SOS, find the EOI (FF D9) in the entropy data
static uint64_t carve_jpeg(uint64_t o) {
    if (o + 4 > N || D[o] != 0xFF || D[o + 1] != 0xD8 || D[o + 2] != 0xFF) return 0;
    uint64_t end = lim(o), p = o + 2;
    bool sos = false, sof = false;
    while (p + 4 <= end) {
        if (D[p] != 0xFF) return 0;
        uint8_t m = D[p + 1];
        if (m == 0xFF) { p++; continue; }
        if (m == 0xD9) return (sos && sof) ? p + 2 - o : 0;
        if (m == 0x01 || (m >= 0xD0 && m <= 0xD7)) { p += 2; continue; }
        uint32_t len = be16(p + 2);
        if (len < 2) return 0;
        if ((m >= 0xC0 && m <= 0xC3) || (m >= 0xC5 && m <= 0xCB) || (m >= 0xCD && m <= 0xCF)) sof = true;
        p += 2 + len;
        if (m == 0xDA) {  // scan the entropy-coded data
            sos = true;
            while (p + 1 < end) {
                if (D[p] == 0xFF && D[p + 1] != 0x00 && !(D[p + 1] >= 0xD0 && D[p + 1] <= 0xD7)) break;
                p++;
            }
        }
    }
    return 0;
}

// ---- PNG: walk the chunks until IEND
static uint64_t carve_png(uint64_t o) {
    static const uint8_t sig[8] = {0x89, 'P', 'N', 'G', '\r', '\n', 0x1A, '\n'};
    if (o + 33 > N || memcmp(D + o, sig, 8) != 0 || memcmp(D + o + 12, "IHDR", 4) != 0) return 0;
    uint64_t end = lim(o), p = o + 8;
    while (p + 12 <= end) {
        uint32_t len = be32(p);
        for (int i = 4; i < 8; i++) {
            uint8_t c = D[p + i];
            if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z'))) return 0;
        }
        bool iend = memcmp(D + p + 4, "IEND", 4) == 0;
        p += 12ull + len;
        if (p > end) return 0;
        if (iend) return p - o;
    }
    return 0;
}

// ---- GIF: walk the blocks until the trailer (0x3B)
static uint64_t skip_subblocks(uint64_t p, uint64_t end) {
    while (p < end) {
        uint8_t n = D[p];
        p += 1ull + n;
        if (n == 0) return p;
    }
    return 0;
}
static uint64_t carve_gif(uint64_t o) {
    if (o + 13 > N || (memcmp(D + o, "GIF89a", 6) != 0 && memcmp(D + o, "GIF87a", 6) != 0)) return 0;
    uint64_t end = lim(o), p = o + 13;
    uint8_t flags = D[o + 10];
    if (flags & 0x80) p += 3ull * (1ull << ((flags & 7) + 1));
    int images = 0;
    while (p < end) {
        uint8_t b = D[p];
        if (b == 0x3B) return images ? p + 1 - o : 0;
        if (b == 0x21) {
            p = skip_subblocks(p + 2, end);
            if (!p) return 0;
        } else if (b == 0x2C) {
            if (p + 10 > end) return 0;
            uint8_t lf = D[p + 9];
            p += 10;
            if (lf & 0x80) p += 3ull * (1ull << ((lf & 7) + 1));
            p = skip_subblocks(p + 1, end);  // skip LZW min code size
            if (!p) return 0;
            images++;
        } else {
            return 0;
        }
    }
    return 0;
}

// ---- PDF: header, then the first %%EOF
static uint64_t carve_pdf(uint64_t o) {
    if (o + 8 > N || memcmp(D + o, "%PDF-1.", 7) != 0) return 0;
    uint64_t end = lim(o);
    for (uint64_t p = o + 8; p + 5 <= end; p++) {
        if (D[p] == '%' && memcmp(D + p, "%%EOF", 5) == 0) {
            uint64_t q = p + 5;
            if (q < N && D[q] == '\r') q++;
            if (q < N && D[q] == '\n') q++;
            return q - o;
        }
    }
    return 0;
}

// ---- ZIP (also DOCX/XLSX/PPTX): local header, then end-of-central-directory
static uint64_t carve_zip(uint64_t o) {
    if (o + 30 > N || memcmp(D + o, "PK\x03\x04", 4) != 0) return 0;
    uint32_t ver = le16(o + 4), name_len = le16(o + 26);
    if (ver > 63 || name_len == 0 || name_len > 512) return 0;
    uint64_t end = lim(o);
    for (uint64_t p = o + 30; p + 22 <= end; p++) {
        if (D[p] == 'P' && D[p + 1] == 'K' && D[p + 2] == 5 && D[p + 3] == 6) {
            uint64_t e = p + 22 + le16(p + 20);
            return e <= N ? e - o : 0;
        }
    }
    return 0;
}

// ---- SQLite: page size × page count from the header
static uint64_t carve_sqlite(uint64_t o) {
    if (o + 100 > N || memcmp(D + o, "SQLite format 3\0", 16) != 0) return 0;
    uint64_t ps = be16(o + 16);
    if (ps == 1) ps = 65536;
    if (ps < 512 || (ps & (ps - 1))) return 0;
    if (D[o + 21] != 64 || D[o + 22] != 32 || D[o + 23] != 32) return 0;
    uint64_t pages = be32(o + 28), len = ps * pages;
    if (pages == 0 || len > MAXSZ || o + len > N) return 0;
    return len;
}

// ---- BMP: header fields have to be consistent
static uint64_t carve_bmp(uint64_t o) {
    if (o + 54 > N || D[o] != 'B' || D[o + 1] != 'M') return 0;
    uint32_t size = le32(o + 2), off = le32(o + 10), dib = le32(o + 14);
    if (le32(o + 6) != 0) return 0;
    if (!(dib == 12 || dib == 40 || dib == 52 || dib == 56 || dib == 108 || dib == 124)) return 0;
    if (off < 26 || off > 2048 || size <= off || size > MAXSZ || o + size > N) return 0;
    return size;
}

static uint64_t try_carve(uint64_t o, const char*& type) {
    uint64_t L = 0;
    switch (D[o]) {
        case 0xFF: L = carve_jpeg(o); type = "jpeg"; break;
        case 0x89: L = carve_png(o); type = "png"; break;
        case 'G': L = carve_gif(o); type = "gif"; break;
        case '%': L = carve_pdf(o); type = "pdf"; break;
        case 'P': L = carve_zip(o); type = "zip"; break;
        case 'S': L = carve_sqlite(o); type = "sqlite"; break;
        case 'B': L = carve_bmp(o); type = "bmp"; break;
        default: return 0;
    }
    return L;
}

int main(int argc, char** argv) {
    std::string image, out;
    int threads = omp_get_max_threads();
    uint64_t start = 0, length = 0;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--image" && i + 1 < argc) image = argv[++i];
        else if (a == "--out" && i + 1 < argc) out = argv[++i];
        else if (a == "--threads" && i + 1 < argc) threads = std::max(1, atoi(argv[++i]));
        else if (a == "--start" && i + 1 < argc) start = _strtoui64(argv[++i], nullptr, 10);
        else if (a == "--length" && i + 1 < argc) length = _strtoui64(argv[++i], nullptr, 10);
        else if (a == "--max-size" && i + 1 < argc) MAXSZ = _strtoui64(argv[++i], nullptr, 10);
    }
    if (image.empty() || out.empty()) {
        fprintf(stderr, "usage: forensic_carve --image disk.dd --out result.json [--threads N] [--start B --length B]\n");
        return 2;
    }
    int wn = MultiByteToWideChar(CP_UTF8, 0, image.c_str(), -1, nullptr, 0);
    std::wstring wimg(wn, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, image.c_str(), -1, &wimg[0], wn);

    HANDLE f = CreateFileW(wimg.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, FILE_FLAG_RANDOM_ACCESS, nullptr);
    if (f == INVALID_HANDLE_VALUE) { fprintf(stderr, "cannot open image\n"); return 3; }
    LARGE_INTEGER sz;
    GetFileSizeEx(f, &sz);
    N = (uint64_t)sz.QuadPart;
    if (N == 0) { fprintf(stderr, "empty image\n"); return 3; }
    HANDLE m = CreateFileMappingW(f, nullptr, PAGE_READONLY, 0, 0, nullptr);
    D = (const uint8_t*)MapViewOfFile(m, FILE_MAP_READ, 0, 0, 0);
    if (!D) { fprintf(stderr, "cannot map image\n"); return 3; }

    if (start >= N) start = N;
    if (length == 0 || start + length > N) length = N - start;
    const uint64_t s0 = start, s1 = start + length;

    omp_set_num_threads(threads);
    std::vector<std::vector<Hit>> per(threads);
    std::vector<double> busy(threads, 0);
    auto t0 = std::chrono::steady_clock::now();

    // ===== OpenMP: each thread scans one contiguous part of the range =====
#pragma omp parallel
    {
        int t = omp_get_thread_num(), nt = omp_get_num_threads();
        uint64_t span = (s1 - s0 + nt - 1) / nt;
        uint64_t a = s0 + span * t, b = std::min(s1, a + span);
        auto tt = std::chrono::steady_clock::now();
        for (uint64_t o = a; o < b; o++) {
            const char* type = nullptr;
            uint64_t L = try_carve(o, type);
            if (L > 0) {
                per[t].push_back({o, L, type, t});
                o += L - 1;  // skip past the carved file (inside this thread's part)
            }
        }
        busy[t] = std::chrono::duration<double>(std::chrono::steady_clock::now() - tt).count();
    }
    auto t1 = std::chrono::steady_clock::now();

    // merge; drop hits that lie inside a larger carved file
    std::vector<Hit> all;
    for (auto& v : per) all.insert(all.end(), v.begin(), v.end());
    std::sort(all.begin(), all.end(), [](const Hit& x, const Hit& y) { return x.offset < y.offset || (x.offset == y.offset && x.length > y.length); });
    std::vector<Hit> keep;
    uint64_t reach = 0;
    for (auto& h : all) {
        if (!keep.empty() && h.offset + h.length <= reach) continue;
        keep.push_back(h);
        reach = std::max(reach, h.offset + h.length);
    }
    double scan_s = std::chrono::duration<double>(t1 - t0).count();

    FILE* o = nullptr;
    int on = MultiByteToWideChar(CP_UTF8, 0, out.c_str(), -1, nullptr, 0);
    std::wstring wout(on, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, out.c_str(), -1, &wout[0], on);
    o = _wfopen(wout.c_str(), L"wb");
    if (!o) { fprintf(stderr, "cannot write output\n"); return 4; }
    fprintf(o, "{\"engine\":\"forensic_carve\",\"threads\":%d,\"image_size\":%llu,\"start\":%llu,\"length\":%llu,\"scan_s\":%.6f,",
            threads, (unsigned long long)N, (unsigned long long)s0, (unsigned long long)length, scan_s);
    fprintf(o, "\"thread_stats\":[");
    for (int t = 0; t < threads; t++)
        fprintf(o, "%s{\"thread\":%d,\"hits\":%zu,\"busy_s\":%.6f}", t ? "," : "", t, per[t].size(), busy[t]);
    fprintf(o, "],\"files\":[");
    for (size_t i = 0; i < keep.size(); i++)
        fprintf(o, "%s\n{\"offset\":%llu,\"length\":%llu,\"type\":\"%s\",\"thread\":%d}", i ? "," : "",
                (unsigned long long)keep[i].offset, (unsigned long long)keep[i].length, keep[i].type, keep[i].thread);
    fprintf(o, "\n]}\n");
    fclose(o);
    UnmapViewOfFile(D);
    CloseHandle(m);
    CloseHandle(f);
    return 0;
}
