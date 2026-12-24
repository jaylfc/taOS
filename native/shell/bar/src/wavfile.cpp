// SPDX-License-Identifier: AGPL-3.0-or-later
#include "wavfile.h"

#include <algorithm>
#include <cmath>
#include <cstring>

namespace {
quint32 rd32(const uchar *p) { return quint32(p[0]) | quint32(p[1]) << 8 | quint32(p[2]) << 16 | quint32(p[3]) << 24; }
quint16 rd16(const uchar *p) { return quint16(p[0] | p[1] << 8); }
}  // namespace

namespace Wav {

bool parse(const QByteArray &b, QVector<qint16> *out, QString *error) {
    auto fail = [&](const char *m) { if (error) *error = QString::fromLatin1(m); return false; };
    const uchar *d = reinterpret_cast<const uchar *>(b.constData());
    const qint64 n = b.size();
    if (n < 12 || std::memcmp(d, "RIFF", 4) != 0 || std::memcmp(d + 8, "WAVE", 4) != 0) return fail("not a WAV file");
    int channels = 0, rate = 0, bits = 0, format = 0;
    qint64 pos = 12, dataOff = -1, dataLen = 0;
    while (pos + 8 <= n) {
        const quint32 len = rd32(d + pos + 4);
        const qint64 body = pos + 8;
        if (std::memcmp(d + pos, "fmt ", 4) == 0) {
            if (len < 16 || body + 16 > n) return fail("damaged WAV header");
            format = rd16(d + body); channels = rd16(d + body + 2); rate = int(rd32(d + body + 4)); bits = rd16(d + body + 14);
        } else if (std::memcmp(d + pos, "data", 4) == 0) {
            dataOff = body;
            dataLen = std::min<qint64>(len, n - body);  // a short file is read as far as it goes
            break;
        }
        pos = body + qint64(len) + (len & 1);
    }
    if (dataOff < 0 || channels == 0) return fail("damaged WAV header");
    if (format != 1 || bits != 16 || channels > 2 || rate < 8000 || rate > 192000) return fail("only 16 bit PCM WAV is supported");
    const qint64 frames = dataLen / (2 * channels);
    QVector<qint16> chan(static_cast<qsizetype>(frames));
    for (qint64 i = 0; i < frames; ++i) {
        const uchar *p = d + dataOff + i * 2 * channels;
        int v = qint16(rd16(p));
        if (channels == 2) v = (v + qint16(rd16(p + 2))) / 2;
        chan[int(i)] = qint16(v);
    }
    if (rate != kRate && frames > 1) {
        const qint64 outN = frames * kRate / rate;
        QVector<qint16> r(static_cast<qsizetype>(outN));
        for (qint64 i = 0; i < outN; ++i) {
            const double src = double(i) * rate / kRate;
            const qint64 a = std::min<qint64>(frames - 1, qint64(src));
            const qint64 c = std::min<qint64>(frames - 1, a + 1);
            const double f = src - double(a);
            r[int(i)] = qint16(std::lround(chan[int(a)] * (1 - f) + chan[int(c)] * f));
        }
        chan = r;
    }
    *out = chan;
    return true;
}

QByteArray write(const QVector<qint16> &pcm) {
    const quint32 bytes = quint32(pcm.size()) * 2;
    QByteArray o;
    auto w32 = [&](quint32 v) { for (int i = 0; i < 4; ++i) o.append(char((v >> (8 * i)) & 0xFF)); };
    auto w16 = [&](quint16 v) { o.append(char(v & 0xFF)); o.append(char(v >> 8)); };
    o.append("RIFF", 4); w32(36 + bytes); o.append("WAVEfmt ", 8);
    w32(16); w16(1); w16(1); w32(kRate); w32(kRate * 2); w16(2); w16(16);
    o.append("data", 4); w32(bytes);
    for (qint16 s : pcm) w16(quint16(s));
    return o;
}

QVector<qint16> withLeadIn(const QVector<qint16> &pcm, int ms) {
    QVector<qint16> o(ms * kRate / 1000, 0);
    o += pcm;
    return o;
}

void limitPeak(QVector<qint16> *pcm) {
    int peak = 0;
    for (qint16 s : *pcm) peak = std::max(peak, std::abs(int(s)));
    const int ceil = int(32767 * 0.891);  // -1 dBFS
    if (peak <= ceil) return;
    const double g = double(ceil) / peak;
    for (qint16 &s : *pcm) s = qint16(std::lround(s * g));
}

int durationMs(const QVector<qint16> &pcm) { return int(qint64(pcm.size()) * 1000 / kRate); }

}  // namespace Wav
