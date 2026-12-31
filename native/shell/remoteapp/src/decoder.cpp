// SPDX-License-Identifier: GPL-3.0-or-later
#include "decoder.h"
#include <chrono>
#include <cstring>
#include <utility>

bool Decoder::open(bool hevc, int width, int height, bool hardware, Out out) {
    close();
    m_out = std::move(out);
    std::vector<const AVCodec *> list;
    if (hardware) list.push_back(avcodec_find_decoder_by_name(hevc ? "hevc_v4l2m2m" : "h264_v4l2m2m"));
    list.push_back(avcodec_find_decoder(hevc ? AV_CODEC_ID_HEVC : AV_CODEC_ID_H264));
    for (const AVCodec *codec : list) {
        if (!codec) continue;
        m_hw = std::strstr(codec->name, "v4l2m2m") != nullptr;
        m_c = avcodec_alloc_context3(codec);
        m_c->width = m_c->coded_width = width;
        m_c->height = m_c->coded_height = height;
        m_c->pix_fmt = m_hw ? AV_PIX_FMT_NV12 : AV_PIX_FMT_YUV420P;
        m_c->pkt_timebase = {1, 1000000};
        m_c->flags |= AV_CODEC_FLAG_LOW_DELAY;
        if (!m_hw) {
            m_c->thread_type = FF_THREAD_SLICE;
            m_c->thread_count = 4;
        }
        if (avcodec_open2(m_c, codec, nullptr) == 0) {
            m_name = codec->name;
            m_p = av_packet_alloc();
            m_in = m_given = 0;
            m_quit = m_bad = false;
            if (m_hw) m_fetch = std::thread([this] { fetch(); });
            return true;
        }
        avcodec_free_context(&m_c);
    }
    return false;
}

void Decoder::fetch() {
    std::unique_lock l(m_lock);
    while (!m_quit) {
        if (m_given >= m_in) { m_wake.wait(l); continue; }
        if (!drain()) { m_bad = true; m_given = m_in; }
        // Some pictures never come out (after an error); do not run hot for them.
        m_wake.wait_for(l, std::chrono::milliseconds(1));
    }
}

void Decoder::close() {
    if (m_fetch.joinable()) {
        { std::lock_guard l(m_lock); m_quit = true; }
        m_wake.notify_all();
        m_fetch.join();
    }
    av_packet_free(&m_p);
    avcodec_free_context(&m_c);
}

bool Decoder::drain() {
    for (;;) {
        FramePtr f(av_frame_alloc(), [](AVFrame *x) { av_frame_free(&x); });
        const int r = avcodec_receive_frame(m_c, f.get());
        if (r == AVERROR(EAGAIN) || r == AVERROR_EOF) return true;
        if (r < 0) return false;
        ++m_given;
        if (f->format == AV_PIX_FMT_NV12 || f->format == AV_PIX_FMT_YUV420P || f->format == AV_PIX_FMT_YUVJ420P) m_out(std::move(f));
    }
}

bool Decoder::decode(const uint8_t *data, int size, int64_t pts) {
    std::lock_guard l(m_lock);
    if (!m_c || av_new_packet(m_p, size) < 0) return false;
    std::memcpy(m_p->data, data, size_t(size));
    m_p->pts = m_p->dts = pts;
    int r = avcodec_send_packet(m_c, m_p);
    if (r == AVERROR(EAGAIN)) {
        if (!drain()) { av_packet_unref(m_p); return false; }
        r = avcodec_send_packet(m_c, m_p);
    }
    av_packet_unref(m_p);
    if (r != 0) return false;
    ++m_in;
    if (m_hw) {
        // Never wait for more than a few: the count would drift after a lost picture.
        if (m_in - m_given > 8) m_given = m_in - 8;
        m_wake.notify_one();
        return !std::exchange(m_bad, false);
    }
    return drain();
}
