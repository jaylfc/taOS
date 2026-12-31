// SPDX-License-Identifier: GPL-3.0-or-later
// decbench <file.h265|file.h264> [fps] [--software]: how fast is a picture back from the decoder?
// Feeds one picture at a time at the given rate (0 = as fast as it goes), shows nothing.
#include "decoder.h"
#include <sys/resource.h>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iterator>
#include <map>
#include <thread>

using Clock = std::chrono::steady_clock;

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    const bool hevc = std::strstr(argv[1], "265") != nullptr, software = argc > 3 && !std::strcmp(argv[3], "--software");
    const int fps = argc > 2 ? std::atoi(argv[2]) : 60;
    std::ifstream in(argv[1], std::ios::binary);
    std::vector<uint8_t> d((std::istreambuf_iterator<char>(in)), {});
    d.resize(d.size() + AV_INPUT_BUFFER_PADDING_SIZE);
    // One access unit = up to and including a slice that starts a picture (one slice per picture in the test files).
    std::vector<std::pair<size_t, size_t>> units;
    size_t start = 0;
    bool haveSlice = false;
    for (size_t i = 0; i + 4 < d.size(); ++i) {
        if (d[i] || d[i + 1] || d[i + 2] != 1) continue;
        const int t = hevc ? (d[i + 3] >> 1) & 63 : d[i + 3] & 31;
        const bool slice = hevc ? t < 32 : t == 1 || t == 5;
        const size_t at = i && !d[i - 1] ? i - 1 : i;
        if (haveSlice) { units.push_back({start, at - start}); start = at; haveSlice = false; }
        haveSlice = slice;
        i += 3;
    }
    if (haveSlice) units.push_back({start, d.size() - AV_INPUT_BUFFER_PADDING_SIZE - start});
    std::map<int64_t, Clock::time_point> sent;
    std::vector<double> ms;
    std::mutex lock;
    int out = 0, held = 0, w = 0, h = 0;
    const char *fmt = "";
    Decoder dec;
    if (!dec.open(hevc, 1080, 2272, !software, [&](FramePtr f) {
            std::lock_guard l(lock);
            ++out;
            w = f->width; h = f->height;
            fmt = f->format == AV_PIX_FMT_NV12 ? "NV12" : "YUV420P";
            if (auto it = sent.find(f->pts); it != sent.end()) ms.push_back(std::chrono::duration<double, std::milli>(Clock::now() - it->second).count());
        })) { std::puts("no decoder"); return 1; }
    const std::string name = dec.name();
    const auto t0 = Clock::now();
    int bad = 0;
    for (size_t i = 0; i < units.size(); ++i) {
        if (fps) std::this_thread::sleep_until(t0 + std::chrono::microseconds(int64_t(i) * 1000000 / fps));
        const int64_t pts = int64_t(i) * 1000000 / 60;
        { std::lock_guard l(lock); sent[pts] = Clock::now(); }
        if (!dec.decode(d.data() + units[i].first, int(units[i].second), pts)) ++bad;
        std::lock_guard l(lock);
        held = std::max(held, int(i) + 1 - out);
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(fps ? 60 : 100));
    dec.close();
    const double s = std::chrono::duration<double>(Clock::now() - t0).count();
    rusage r;
    getrusage(RUSAGE_SELF, &r);
    const double cpu = double(r.ru_utime.tv_sec + r.ru_stime.tv_sec) + double(r.ru_utime.tv_usec + r.ru_stime.tv_usec) / 1e6;
    std::sort(ms.begin(), ms.end());
    auto q = [&](double p) { return ms.empty() ? -1.0 : ms[size_t(p * double(ms.size() - 1))]; };
    std::printf("%s %dx%d %s in %zu out %d refused %d most held %d | %.1f pictures/s | back after ms: middle %.1f, 95%% %.1f, worst %.1f | processor %.0f%% of one core\n",
                name.c_str(), w, h, fmt, units.size(), out, bad, held, out / s, q(.5), q(.95), q(1), 100 * cpu / s);
}
