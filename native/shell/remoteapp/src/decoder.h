// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
extern "C" {
#include <libavcodec/avcodec.h>
#include <libavutil/frame.h>
}
#include <atomic>
#include <condition_variable>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

using FramePtr = std::shared_ptr<AVFrame>;

// H.264 or HEVC in, NV12 or YUV420P pictures out. The phone's video chip (V4L2)
// first, the processor when there is none.
class Decoder {
public:
    using Out = std::function<void(FramePtr)>;  // called from a thread of the decoder
    ~Decoder() { close(); }
    bool open(bool hevc, int width, int height, bool hardware, Out out);
    bool decode(const uint8_t *data, int size, int64_t pts);  // false: ask the host for a full picture
    void close();
    const std::string &name() const { return m_name; }
    bool hardware() const { return m_hw; }

private:
    bool drain();
    AVCodecContext *m_c = nullptr;
    AVPacket *m_p = nullptr;
    Out m_out;
    std::string m_name;
    bool m_hw = false;

    // The chip needs about a picture's time. A thread of its own fetches each picture when it is
    // ready: fetching only at the next decode() would hold the last one back while the screen is still.
    void fetch();
    std::thread m_fetch;
    std::mutex m_lock;
    std::condition_variable m_wake;
    int m_in = 0, m_given = 0;
    bool m_quit = false, m_bad = false;
};
