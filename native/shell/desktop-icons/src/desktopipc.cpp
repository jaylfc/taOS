// SPDX-License-Identifier: AGPL-3.0-or-later
#include "desktopipc.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QLocalSocket>
#include <QPointer>

DesktopIpc::DesktopIpc(Handler h, QObject *parent) : QObject(parent), m_handler(std::move(h)) {
    connect(&m_server, &QLocalServer::newConnection, this, [this] {
        while (QLocalSocket *s = m_server.nextPendingConnection()) {
            connect(s, &QLocalSocket::disconnected, s, &QObject::deleteLater);
            connect(s, &QLocalSocket::readyRead, this, [this, s] {
                if (!s->canReadLine()) { if (s->bytesAvailable() > 4096) s->abort(); return; }
                const QString line = QString::fromUtf8(s->readLine(4096)).trimmed();
                QString reply;
                m_handler(line, &reply);
                s->write(reply.toUtf8() + '\n');
                s->flush();
                s->disconnectFromServer();
            });
        }
    });
}

QString DesktopIpc::socketPath() {
    QString base = qEnvironmentVariable("XDG_RUNTIME_DIR");
    if (base.isEmpty()) base = QDir::tempPath();
    return base + QStringLiteral("/taos-shell/desktop-icons.sock");
}

bool DesktopIpc::listen(const QString &pathIn) {
    const QString path = pathIn.isEmpty() ? socketPath() : pathIn;
    QDir().mkpath(QFileInfo(path).absolutePath());
    QFile::setPermissions(QFileInfo(path).absolutePath(), QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner);
    QLocalServer::removeServer(path);   // a socket left by a copy that crashed; a live copy would have answered the CLI
    m_server.setSocketOptions(QLocalServer::UserAccessOption);
    return m_server.listen(path);
}

bool DesktopIpc::send(const QString &line, QString *reply, const QString &pathIn) {
    QLocalSocket s;
    s.connectToServer(pathIn.isEmpty() ? socketPath() : pathIn);
    if (!s.waitForConnected(1000)) { *reply = QStringLiteral("the desktop is not running"); return false; }
    s.write(line.toUtf8() + '\n');
    if (!s.waitForBytesWritten(1000) || !s.waitForReadyRead(3000)) { *reply = QStringLiteral("the desktop did not answer"); return false; }
    *reply = QString::fromUtf8(s.readLine()).trimmed();
    return reply->startsWith(u"ok");
}
