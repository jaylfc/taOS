// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
extern "C" {
#include <libavcodec/avcodec.h>
#include <libavutil/frame.h>
}
#include <functional>
#include <memory>
#include <string>
#include <vector>

using FramePtr = std::shared_ptr<AVFrame>;

// H.264 or HEVC in, NV12 or YUV420P pictures out. The phone's video chip (V4L2)
// first, the processor when there is none.
class Decoder {
public:
    using Out = std::function<void(FramePtr)>;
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
    int m_in = 0, m_given = 0;
};
