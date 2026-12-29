// SPDX-License-Identifier: AGPL-3.0-or-later
// One still picture of one window from KWin (org.kde.KWin.ScreenShot2.CaptureWindow), and the place the pictures are
// held while the preview panel is open. Memory only: pixels come down a pipe and are never written or logged.
#pragma once
#include <QDBusConnection>
#include <QHash>
#include <QImage>
#include <QMutex>
#include <QQuickImageProvider>
#include <functional>
#include <memory>

struct PreviewStore {
    QMutex lock;
    QHash<QString, QImage> pictures;   // by the name in image://dockpreview/<name>
    void put(const QString &name, const QImage &img) { QMutexLocker l(&lock); pictures.insert(name, img); }
    void drop(const QString &name) { QMutexLocker l(&lock); pictures.remove(name); }
    void clear() { QMutexLocker l(&lock); pictures.clear(); }
    QImage get(const QString &name) { QMutexLocker l(&lock); return pictures.value(name); }
    int size() { QMutexLocker l(&lock); return pictures.size(); }
};

class PreviewImages : public QQuickImageProvider {
public:
    explicit PreviewImages(std::shared_ptr<PreviewStore> store) : QQuickImageProvider(QQuickImageProvider::Image), m_store(std::move(store)) {}
    QImage requestImage(const QString &name, QSize *size, const QSize &) override {
        const QImage img = m_store->get(name);
        if (size) *size = img.size();
        return img;
    }
private:
    std::shared_ptr<PreviewStore> m_store;
};

namespace PreviewShot {
constexpr int kMaxWidth = 440, kMaxHeight = 264;   // what is kept of a window, at most
// Asks for the window with KWin's uuid. `done` runs later on the thread of `context` (never, when that is gone) with a
// null image when there is no picture: no KWin, not allowed (`refused`), an error, or a picture with nothing in it.
void take(const QDBusConnection &bus, const QString &uuid, QObject *context,
          std::function<void(const QImage &picture, bool refused)> done);
}
