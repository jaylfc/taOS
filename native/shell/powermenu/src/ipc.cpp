// SPDX-License-Identifier: AGPL-3.0-or-later
#include "ipc.h"

#include <QDeadlineTimer>
#include <QDir>
#include <QFile>
#include <QLocalSocket>
#include <QThread>
#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

namespace taos::powermenu {

static QString socketIn(const QString &dir) { return dir + QStringLiteral("/power-menu.sock"); }
static QByteArray lockIn(const QString &dir) { return QFile::encodeName(dir + QStringLiteral("/power-menu.lock")); }

QString runtimeDir() {
    const QString d = qEnvironmentVariable("XDG_RUNTIME_DIR");
    return d.isEmpty() ? QString() : d + QStringLiteral("/taos");
}

// Does a menu process live? A shared lock that cannot be had means one holds it.
static bool menuLives(const QString &dir) {
    const int fd = ::open(lockIn(dir).constData(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    const bool held = ::flock(fd, LOCK_SH | LOCK_NB) != 0;
    ::close(fd);
    return held;
}

Sent send(const QString &dir, const QString &word, QString *reply, int timeoutMs) {
    QDeadlineTimer left(timeoutMs);
    do {
        if (!menuLives(dir)) return Sent::NoMenu;
        QLocalSocket s;
        s.connectToServer(socketIn(dir));
        if (s.waitForConnected(int(left.remainingTime()))) {
            s.write(word.toUtf8() + '\n');
            while (!s.canReadLine() && s.waitForReadyRead(int(left.remainingTime()))) { }
            if (s.canReadLine()) {
                if (reply) *reply = QString::fromUtf8(s.readLine()).trimmed();
                return Sent::Answered;
            }
        }
        QThread::msleep(20);   // it has just started and does not listen yet, or it is just ending
    } while (!left.hasExpired());
    return menuLives(dir) ? Sent::Failed : Sent::NoMenu;
}

Server::~Server() {
    m_server.close();
    if (m_lock >= 0) ::close(m_lock);
}

bool Server::take(const QString &dir, bool *taken, QString *error) {
    *taken = false;
    QDir().mkpath(dir);
    ::chmod(QFile::encodeName(dir).constData(), 0700);
    m_lock = ::open(lockIn(dir).constData(), O_RDWR | O_CREAT | O_CLOEXEC, 0600);
    if (m_lock < 0) { *error = QStringLiteral("cannot write in %1").arg(dir); return false; }
    // A client that is just looking holds a shared lock for a moment: try again before calling it taken.
    for (int i = 0; ::flock(m_lock, LOCK_EX | LOCK_NB) != 0; ++i) {
        if (i == 10) { *taken = true; return false; }
        QThread::msleep(5);
    }
    return true;
}

bool Server::listen(const QString &dir, Handler h, QString *error) {
    m_handler = std::move(h);
    QLocalServer::removeServer(socketIn(dir));   // the socket of a menu that was killed
    m_server.setSocketOptions(QLocalServer::UserAccessOption);
    if (!m_server.listen(socketIn(dir))) { *error = m_server.errorString(); return false; }
    connect(&m_server, &QLocalServer::newConnection, this, [this] {
        while (QLocalSocket *s = m_server.nextPendingConnection()) {
            connect(s, &QLocalSocket::disconnected, s, &QObject::deleteLater);
            const auto answer = [this, s] {
                if (!s->canReadLine()) return;
                s->write(m_handler(QString::fromUtf8(s->readLine()).trimmed()).toUtf8() + '\n');
                s->flush();
                s->disconnectFromServer();
            };
            connect(s, &QLocalSocket::readyRead, s, answer);
            answer();
        }
    });
    return true;
}

}  // namespace taos::powermenu
