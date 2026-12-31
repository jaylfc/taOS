// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
struct pa_simple;
struct OpusMSDecoder;
struct _OPUS_MULTISTREAM_CONFIGURATION;
#include <string>
#include <vector>
class Audio {
public:
    ~Audio() { close(); }
    bool open(const _OPUS_MULTISTREAM_CONFIGURATION *c, const std::string &title);
    void play(const char *data, int size);
    void close();
private:
    pa_simple *m_s = nullptr;
    OpusMSDecoder *m_d = nullptr;
    int m_channels = 2, m_frame = 240;
    std::vector<short> m_pcm;
    std::string m_title;
};
