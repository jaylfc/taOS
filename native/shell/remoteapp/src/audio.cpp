// SPDX-License-Identifier: GPL-3.0-or-later
#include "audio.h"
#include <Limelight.h>
#include <opus_multistream.h>
#include <pulse/simple.h>
#include <cstdio>

bool Audio::open(const OPUS_MULTISTREAM_CONFIGURATION *c, const std::string &title) {
    close();
    int e = 0;
    m_d = opus_multistream_decoder_create(c->sampleRate, c->channelCount, c->streams, c->coupledStreams, c->mapping, &e);
    if (!m_d) return false;
    m_channels = c->channelCount;
    m_frame = c->samplesPerFrame;
    m_pcm.resize(size_t(m_channels) * 5760);
    m_title = title;
    const pa_sample_spec s{PA_SAMPLE_S16LE, uint32_t(c->sampleRate), uint8_t(c->channelCount)};
    const uint32_t bytes = uint32_t(m_frame * m_channels * 2);
    const pa_buffer_attr a{bytes * 16, bytes * 6, uint32_t(-1), bytes, uint32_t(-1)};
    m_s = pa_simple_new(nullptr, "taos-remote-app", PA_STREAM_PLAYBACK, nullptr, m_title.c_str(), &s, nullptr, &a, &e);
    if (!m_s) std::fprintf(stderr, "no sound output (%d), the picture goes on without it\n", e);
    return true;
}

void Audio::play(const char *data, int size) {
    if (!m_d) return;
    const int n = opus_multistream_decode(m_d, reinterpret_cast<const unsigned char *>(data), size, m_pcm.data(), data ? 5760 : m_frame, 0);
    if (n <= 0 || !m_s) return;
    int e = 0;
    // Sound that is late is dropped, not queued: it has to stay with the picture.
    if (LiGetPendingAudioDuration() > 60) return;
    if (pa_simple_write(m_s, m_pcm.data(), size_t(n * m_channels) * 2, &e) < 0) {
        std::fprintf(stderr, "sound output gone (%d)\n", e);
        pa_simple_free(m_s);
        m_s = nullptr;
    }
}

void Audio::close() {
    if (m_s) pa_simple_free(m_s);
    if (m_d) opus_multistream_decoder_destroy(m_d);
    m_s = nullptr;
    m_d = nullptr;
}
