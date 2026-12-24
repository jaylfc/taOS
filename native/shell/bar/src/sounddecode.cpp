// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QCoreApplication>
#include <QElapsedTimer>
#include <QProcess>
#include <QStandardPaths>

#include "soundstore.h"
#include "wavfile.h"

namespace SoundDecode {

static QString tool(const char *n) { return QStandardPaths::findExecutable(QString::fromLatin1(n)); }

QStringList argv(const QString &ffmpeg, const QString &input, int maxSeconds) {
    // unshare: a new user and network namespace (no network at all); prlimit: 1 GiB of memory, 20 s of CPU, no file
    // bigger than 1 MiB; setpriv: no new privileges. ffmpeg: only the local file protocol, no stdin, mono 48 kHz PCM
    // to stdout, stopped after maxSeconds.
    return {QStringLiteral("unshare"), QStringLiteral("--user"), QStringLiteral("--map-root-user"), QStringLiteral("--net"),
            QStringLiteral("--"), QStringLiteral("prlimit"), QStringLiteral("--as=1073741824"), QStringLiteral("--cpu=20"),
            QStringLiteral("--fsize=1048576"), QStringLiteral("--core=0"), QStringLiteral("--"),
            QStringLiteral("setpriv"), QStringLiteral("--no-new-privs"), QStringLiteral("--"),
            ffmpeg, QStringLiteral("-nostdin"), QStringLiteral("-hide_banner"), QStringLiteral("-loglevel"), QStringLiteral("error"),
            QStringLiteral("-protocol_whitelist"), QStringLiteral("file"), QStringLiteral("-i"), input,
            QStringLiteral("-vn"), QStringLiteral("-t"), QString::number(maxSeconds), QStringLiteral("-ac"), QStringLiteral("1"),
            QStringLiteral("-ar"), QString::number(Wav::kRate), QStringLiteral("-f"), QStringLiteral("s16le"), QStringLiteral("pipe:1")};
}

bool available(QString *why) {
    for (const char *t : {"unshare", "prlimit", "setpriv", "ffmpeg"})
        if (tool(t).isEmpty()) { if (why) *why = QStringLiteral("the sound decoder needs %1, which is not installed").arg(QString::fromLatin1(t)); return false; }
    return true;
}

bool decode(const QString &input, QVector<qint16> *pcm, int maxMs, QString *error) {
    QString why;
    if (!available(&why)) { if (error) *error = why; return false; }
    QStringList a = argv(tool("ffmpeg"), input, maxMs / 1000 + 1);
    const QString prog = a.takeFirst();
    QProcess p;
    QProcessEnvironment env;  // nothing inherited but a search path for the wrappers
    env.insert(QStringLiteral("PATH"), QStringLiteral("/usr/local/bin:/usr/bin:/bin"));
    p.setProcessEnvironment(env);
    p.start(tool(prog.toLatin1().constData()), a);
    if (!p.waitForStarted(3000)) { if (error) *error = QStringLiteral("could not start the sound decoder"); return false; }
    p.closeWriteChannel();
    QByteArray out;
    QElapsedTimer t;
    t.start();
    const qint64 cap = qint64(maxMs + 1500) * Wav::kRate / 1000 * 2;  // a little over the limit, so "too long" is detectable
    while (p.state() != QProcess::NotRunning) {
        p.waitForReadyRead(200);
        out += p.readAllStandardOutput();
        if (out.size() > cap || t.elapsed() > 15000) { p.kill(); p.waitForFinished(1000); break; }
    }
    out += p.readAllStandardOutput();
    if (p.exitStatus() != QProcess::NormalExit || (p.exitCode() != 0 && out.isEmpty())) {
        if (error) *error = QStringLiteral("that file could not be read as sound");
        return false;
    }
    if (out.isEmpty()) { if (error) *error = QStringLiteral("that file has no sound in it"); return false; }
    const int n = int(out.size() / 2);
    pcm->resize(n);
    for (int i = 0; i < n; ++i)
        (*pcm)[i] = qint16(quint16(uchar(out[2 * i])) | quint16(uchar(out[2 * i + 1])) << 8);
    return true;
}

}  // namespace SoundDecode
