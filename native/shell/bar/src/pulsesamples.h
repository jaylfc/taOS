// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QByteArray>
#include <QHash>
#include <QString>
#include <QVector>

struct pa_context;
struct pa_stream;

// The server's sample cache for one connection: upload each short sound once, then only say "play it".
// Nothing here waits for the server. Every call needs the mainloop lock held; the libpulse callbacks have it.
class PulseSamples {
public:
    void attach(pa_context *ctx);  // the connection used from now on (nothing is on it yet)
    void ready();                  // that connection is READY: upload every sound known so far
    void forget();                 // the connection is going: drop open uploads and waiting plays, nothing is uploaded
    void prepare(const QString &key, const QVector<qint16> &pcm48k);
    // True: playing, or it will as soon as the upload is done. Only the newest wait per sound is kept.
    bool play(const QString &key, const QVector<qint16> &pcm48k, const QByteArray &sink, int percent, bool cutPrevious);
    bool waiting() const;          // a play is still waiting for its upload

private:
    struct Sample {
        QByteArray name, pcm, sink;
        pa_stream *upload = nullptr;
        bool onServer = false, wanted = false, cut = false;
        quint32 volume = 0;
    };
    Sample &entry(const QString &key, const QVector<qint16> &pcm48k);
    bool upload(Sample &s);
    bool playNow(const Sample &s);
    void drop(Sample &s);
    void uploadChanged(pa_stream *st);

    pa_context *m_ctx = nullptr;
    QHash<QString, Sample> m_samples;
    quint32 m_lastPlayed = 0xFFFFFFFFu;
};
