// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pulsesamples.h"

#include <pulse/pulseaudio.h>

#include <QtGlobal>
#include <algorithm>

namespace {
// PulseAudio refuses a sample name with anything but letters, digits, '.', '-' and '_'.
QByteArray sampleName(const QString &key) {
    QByteArray n = "taos-sound-" + key.toUtf8();
    for (char &c : n)
        if (!(QChar::isLetterOrNumber(uchar(c)) && uchar(c) < 128) && c != '.' && c != '-' && c != '_') c = '-';
    return n;
}
}  // namespace

void PulseSamples::attach(pa_context *ctx) {
    forget();
    m_ctx = ctx;
}

void PulseSamples::ready() {
    for (Sample &s : m_samples) upload(s);
}

void PulseSamples::forget() {
    for (Sample &s : m_samples) {
        if (s.upload) drop(s);
        s.onServer = s.wanted = false;
    }
    m_lastPlayed = PA_INVALID_INDEX;
}

PulseSamples::Sample &PulseSamples::entry(const QString &key, const QVector<qint16> &pcm) {
    Sample &s = m_samples[key];
    if (s.name.isEmpty()) {
        s.name = sampleName(key);
        s.pcm = QByteArray(reinterpret_cast<const char *>(pcm.constData()), pcm.size() * qsizetype(sizeof(qint16)));
    }
    return s;
}

void PulseSamples::prepare(const QString &key, const QVector<qint16> &pcm) { upload(entry(key, pcm)); }

bool PulseSamples::play(const QString &key, const QVector<qint16> &pcm, const QByteArray &sink, int percent, bool cut) {
    Sample &s = entry(key, pcm);
    s.sink = sink;
    s.volume = pa_volume_t(double(std::max(0, std::min(100, percent))) * double(PA_VOLUME_NORM) / 100.0);
    s.cut = cut;
    if (s.onServer) return playNow(s);
    s.wanted = true;  // before upload(): replaces an older wait for this sound
    if (upload(s)) return true;
    s.wanted = false;
    return false;
}

bool PulseSamples::waiting() const {
    return std::any_of(m_samples.cbegin(), m_samples.cend(), [](const Sample &s) { return s.wanted; });
}

// Starts the upload; uploadChanged() writes the data once the server has made the stream.
bool PulseSamples::upload(Sample &s) {
    if (!m_ctx || pa_context_get_state(m_ctx) != PA_CONTEXT_READY) return false;
    if (s.onServer || s.upload) return true;
    pa_sample_spec ss;
    ss.format = PA_SAMPLE_S16LE;
    ss.rate = 48000;
    ss.channels = 1;
    pa_proplist *pl = pa_proplist_new();
    pa_proplist_sets(pl, PA_PROP_MEDIA_ROLE, "event");
    s.upload = pa_stream_new_with_proplist(m_ctx, s.name.constData(), &ss, nullptr, pl);
    pa_proplist_free(pl);
    if (s.upload) {
        pa_stream_set_state_callback(s.upload, [](pa_stream *st, void *u) { static_cast<PulseSamples *>(u)->uploadChanged(st); }, this);
        if (pa_stream_connect_upload(s.upload, size_t(s.pcm.size())) == 0) return true;
        drop(s);
    }
    qWarning("sound: could not upload %s: %s", s.name.constData(), pa_strerror(pa_context_errno(m_ctx)));
    return false;
}

void PulseSamples::uploadChanged(pa_stream *st) {
    for (Sample &s : m_samples) {
        if (s.upload != st) continue;
        const pa_stream_state_t state = pa_stream_get_state(st);
        bool failed = state == PA_STREAM_FAILED;
        if (state == PA_STREAM_READY)  // only now may the data go; no free callback, so libpulse copies it
            failed = pa_stream_write(st, s.pcm.constData(), size_t(s.pcm.size()), nullptr, 0, PA_SEEK_RELATIVE) < 0
                     || pa_stream_finish_upload(st) < 0;
        if (failed) {
            qWarning("sound: could not upload %s: %s", s.name.constData(), pa_strerror(pa_context_errno(m_ctx)));
            drop(s);
            s.wanted = false;  // the next play tries again
        } else if (state == PA_STREAM_TERMINATED) {  // the server has the whole sample
            drop(s);
            // A connection that is closing ends its streams this way too.
            s.onServer = pa_context_get_state(m_ctx) == PA_CONTEXT_READY;
            if (s.onServer && s.wanted) playNow(s);
            s.wanted = false;
        }
        return;
    }
}

void PulseSamples::drop(Sample &s) {
    pa_stream_set_state_callback(s.upload, nullptr, nullptr);
    const pa_stream_state_t state = pa_stream_get_state(s.upload);
    if (state == PA_STREAM_CREATING || state == PA_STREAM_READY) pa_stream_disconnect(s.upload);
    pa_stream_unref(s.upload);
    s.upload = nullptr;
}

bool PulseSamples::playNow(const Sample &s) {
    if (s.cut && m_lastPlayed != PA_INVALID_INDEX) {
        pa_operation *k = pa_context_kill_sink_input(m_ctx, m_lastPlayed, nullptr, nullptr);
        if (k) pa_operation_unref(k);
        m_lastPlayed = PA_INVALID_INDEX;
    }
    pa_proplist *pl = pa_proplist_new();
    pa_proplist_sets(pl, PA_PROP_MEDIA_ROLE, "event");
    pa_proplist_sets(pl, PA_PROP_EVENT_ID, s.name.constData());
    pa_operation *o = pa_context_play_sample_with_proplist(m_ctx, s.name.constData(), s.sink.isEmpty() ? nullptr : s.sink.constData(), s.volume, pl,
        [](pa_context *, uint32_t idx, void *u) { if (idx != PA_INVALID_INDEX) static_cast<PulseSamples *>(u)->m_lastPlayed = idx; }, this);
    pa_proplist_free(pl);
    if (!o) return false;
    pa_operation_unref(o);
    return true;
}
