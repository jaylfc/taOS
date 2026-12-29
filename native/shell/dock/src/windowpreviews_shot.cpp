// SPDX-License-Identifier: AGPL-3.0-or-later
#include "windowpreviews_shot.h"

#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDBusUnixFileDescriptor>
#include <QElapsedTimer>
#include <QPointer>
#include <QThread>
#include <fcntl.h>
#include <poll.h>
#include <unistd.h>

namespace PreviewShot {
namespace {

constexpr int kCallMs = 3000, kReadMs = 3000;
constexpr int kMaxSide = 16384;
// KWin 6.3.6 writes the pixels through a 16 KiB buffer onto a non-blocking pipe and loses what is left in it when the
// pipe is full at the end: the last rows of a picture then never come.
constexpr qint64 kMayBeLost = 16384;
constexpr qint64 kMaxBytes = 256 * 1024 * 1024;

// Exactly `n` bytes, or false after `kReadMs` without them.
bool readAll(int fd, char *to, qint64 n) {
    QElapsedTimer t;
    t.start();
    qint64 done = 0;
    while (done < n) {
        const int left = kReadMs - int(t.elapsed());
        if (left <= 0) return false;
        pollfd p{fd, POLLIN, 0};
        if (::poll(&p, 1, left) <= 0) return false;
        const ssize_t got = ::read(fd, to + done, size_t(n - done));
        if (got <= 0) return false;
        done += got;
    }
    return true;
}

bool anything(const QImage &img) {   // a window that was not drawn comes back fully transparent
    if (!img.hasAlphaChannel()) return true;
    for (int y = 0; y < img.height(); y += 4)
        for (int x = 0; x < img.width(); x += 4)
            if (qAlpha(img.pixel(x, y)) != 0) return true;
    return false;
}

QImage fromPipe(int fd, int w, int h, int stride, int format) {
    QImage full(w, h, QImage::Format(format));
    if (full.isNull() || full.depth() != 32 || stride < w * 4) return {};
    QByteArray row(stride, Qt::Uninitialized);
    for (int y = 0; y < h; ++y) {
        if (!readAll(fd, row.data(), stride)) {
            if (y <= h / 2 || qint64(h - y) * stride > kMayBeLost + stride) return {};
            full = full.copy(0, 0, w, y);   // the rows that came are the picture
            break;
        }
        memcpy(full.scanLine(y), row.constData(), size_t(w) * 4);
    }
    const QImage small = w > kMaxWidth || full.height() > kMaxHeight
        ? full.scaled(kMaxWidth, kMaxHeight, Qt::KeepAspectRatio, Qt::SmoothTransformation) : full;
    return anything(small) ? small : QImage();
}

}  // namespace

void take(const QDBusConnection &bus, const QString &uuid, QObject *context,
          std::function<void(const QImage &picture, bool refused)> done) {
    int fds[2];
    if (::pipe2(fds, O_CLOEXEC) != 0) { done(QImage(), false); return; }
    QDBusMessage m = QDBusMessage::createMethodCall(QStringLiteral("org.kde.KWin"), QStringLiteral("/org/kde/KWin/ScreenShot2"),
                                                    QStringLiteral("org.kde.KWin.ScreenShot2"), QStringLiteral("CaptureWindow"));
    m << uuid << QVariantMap{{QStringLiteral("native-resolution"), true}} << QVariant::fromValue(QDBusUnixFileDescriptor(fds[1]));
    auto *watch = new QDBusPendingCallWatcher(bus.asyncCall(m, kCallMs), context);
    ::close(fds[1]);
    const int fd = fds[0];
    QObject::connect(watch, &QDBusPendingCallWatcher::finished, context, [watch, fd, context, done] {
        watch->deleteLater();
        const QDBusPendingReply<QVariantMap> reply = *watch;
        const QVariantMap info = reply.isError() ? QVariantMap() : reply.value();
        const int w = info.value(QStringLiteral("width")).toInt(), h = info.value(QStringLiteral("height")).toInt();
        const int stride = info.value(QStringLiteral("stride")).toInt(), format = info.value(QStringLiteral("format")).toInt();
        if (reply.isError() || info.value(QStringLiteral("type")).toString() != QLatin1String("raw") || w <= 0 || h <= 0
            || w > kMaxSide || h > kMaxSide || qint64(stride) * h > kMaxBytes || format <= QImage::Format_Invalid || format >= QImage::NImageFormats) {
            ::close(fd);
            done(QImage(), reply.isError() && reply.error().name().endsWith(QLatin1String("NoAuthorized")));
            return;
        }
        // A large window is megabytes: read and scaled off the UI thread, only the small picture comes back.
        auto picture = std::make_shared<QImage>();
        QThread *t = QThread::create([picture, fd, w, h, stride, format] {
            *picture = fromPipe(fd, w, h, stride, format);
            ::close(fd);
        });
        QObject::connect(t, &QThread::finished, context, [picture, done] { done(*picture, false); });
        QObject::connect(t, &QThread::finished, t, &QObject::deleteLater);
        t->start();
    });
}

}  // namespace PreviewShot
