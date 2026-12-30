// SPDX-License-Identifier: AGPL-3.0-or-later
// KWin's ScreenShot2 for tests: made-up window pictures down the caller's pipe, the way KWin 6.3 sends them (the reply
// first, then the raw pixels).
#pragma once
#include <QDBusConnection>
#include <QDBusContext>
#include <QDBusUnixFileDescriptor>
#include <QImage>
#include <QObject>
#include <QPainter>
#include <QStringList>
#include <QTimer>
#include <thread>
#include <unistd.h>

#include "fakebus.h"

class FakeShot : public QObject, protected QDBusContext {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.kde.KWin.ScreenShot2")
public:
    QStringList asked;
    bool refuse = false;
    int delayMs = 0;
    int cut = 0;   // bytes of the end that never come, as KWin 6.3.6 loses them on a full pipe
    QSize size = QSize(960, 600);
    bool serve(QDBusConnection &bus) {
        return bus.registerService(QStringLiteral("org.kde.KWin"))
            && bus.registerObject(QStringLiteral("/org/kde/KWin/ScreenShot2"), this, QDBusConnection::ExportAllSlots);
    }
    static QImage picture(const QString &handle, const QSize &size = QSize(960, 600)) {
        QImage img(size, QImage::Format_ARGB32_Premultiplied);
        img.fill(QColor(21, 25, 27));
        QPainter p(&img);
        QFont f(QStringLiteral("monospace"));
        f.setPixelSize(30);
        p.setFont(f);
        p.setPen(QColor(197, 208, 210));
        const int n = handle.section(QLatin1Char('-'), 1).chopped(1).toInt();
        const QStringList pages = {
            QStringLiteral("Release 27.1\n\n[x] Wi-Fi in the bar\n[x] Ethernet switch\n[ ] Glass islands\n[ ] Phone pill\n[ ] Notes"),
            QStringLiteral("To do     Doing     Done\n-------   -------   ------\nIslands   Pill      Wi-Fi\nTimer     Panels    Switch\nCalendar"),
            QStringLiteral("$ make check\n[  12%] engine\n[  48%] dock\n[  91%] tests\nAll tests passed")};
        p.drawText(img.rect().adjusted(40, 40, -20, -20), Qt::TextExpandTabs, pages.at(n % pages.size()));
        return img;
    }
public slots:
    QVariantMap CaptureWindow(const QString &handle, const QVariantMap &, const QDBusUnixFileDescriptor &pipe) {
        asked << handle;
        if (refuse) {
            sendErrorReply(QStringLiteral("org.kde.KWin.ScreenShot2.Error.NoAuthorized"), QStringLiteral("not authorized"));
            return {};
        }
        const QImage img = picture(handle, size);
        const int fd = ::dup(pipe.fileDescriptor());
        const int wait = delayMs;
        const qsizetype send = img.sizeInBytes() - cut;
        std::thread([fd, img, wait, send] {
            if (wait) ::usleep(wait * 1000);
            qsizetype done = 0;
            while (done < send) {
                const ssize_t n = ::write(fd, img.constBits() + done, size_t(send - done));
                if (n <= 0) break;
                done += n;
            }
            ::close(fd);
        }).detach();
        return {{QStringLiteral("type"), QStringLiteral("raw")}, {QStringLiteral("format"), quint32(img.format())},
                {QStringLiteral("width"), quint32(img.width())}, {QStringLiteral("height"), quint32(img.height())},
                {QStringLiteral("stride"), quint32(img.bytesPerLine())}, {QStringLiteral("scale"), 1.0}};
    }
};
