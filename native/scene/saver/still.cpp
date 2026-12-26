// SPDX-License-Identifier: AGPL-3.0-or-later
#include "still.h"
#include <QBuffer>
#include <QLocalSocket>
#include <QPointer>
#include <QThreadPool>

namespace saver {

Still::Still(std::function<QImage()> take, QObject *parent) : QObject(parent), m_take(std::move(take)) {
    m_server.setSocketOptions(QLocalServer::UserAccessOption);
    connect(&m_server, &QLocalServer::newConnection, this, &Still::answer);
}

QString Still::socketPath() {
    const QString runtime = qEnvironmentVariable("XDG_RUNTIME_DIR");
    return runtime.isEmpty() ? QString() : runtime + QStringLiteral("/taos-saver.sock");
}

bool Still::listen(const QString &path) {
    if (path.isEmpty()) return false;
    QLocalServer::removeServer(path);   // the one before was killed and left its file
    return m_server.listen(path);
}

void Still::answer() {
    while (!m_busy) {                   // who comes meanwhile waits
        QLocalSocket *socket = m_server.nextPendingConnection();
        if (!socket) return;
        connect(socket, &QLocalSocket::disconnected, socket, &QObject::deleteLater);
        const QImage image = m_take();
        if (image.isNull()) {
            socket->disconnectFromServer();
            continue;
        }
        m_busy = true;
        // Packing a large picture takes longer than a frame: not on the thread that keeps the windows going.
        QThreadPool::globalInstance()->start([this, image, to = QPointer<QLocalSocket>(socket)] {
            QByteArray png;
            QBuffer buffer(&png);
            buffer.open(QIODevice::WriteOnly);
            image.save(&buffer, "PNG");
            QMetaObject::invokeMethod(this, [this, png, to] {
                m_busy = false;
                if (to) {
                    to->write(png);
                    to->disconnectFromServer();     // after the last byte
                }
                answer();
            });
        });
    }
}

}
