// SPDX-License-Identifier: AGPL-3.0-or-later
#include "dockipc.h"

#include "dockvalues.h"

#include <QDir>
#include <QFile>
#include <QLocalSocket>
#include <sys/stat.h>
#include <unistd.h>

QString DockIpc::socketPath() { return DockValues::socketPath(); }

bool DockIpc::isCommand(const QString &line) {
    const QString w = line.section(QLatin1Char(' '), 0, 0);
    if (w == QLatin1String("preview")) {   // preview size 20..64 | preview magnify 0..100 | preview end
        const QStringList p = line.split(QLatin1Char(' '));
        if (p.size() == 2) return p.at(1) == QLatin1String("end");
        int v = 0;
        if (p.size() != 3 || !DockValues::isWholeNumber(p.at(2), &v)) return false;
        return (p.at(1) == QLatin1String("size") && DockValues::sizePx(p.at(2)) >= 0)
            || (p.at(1) == QLatin1String("magnify") && DockValues::magnifyLevel(p.at(2)) >= 0);
    }
    if (w == QLatin1String("limits")) return line == w || line == QLatin1String("limits --json");
    if (w == QLatin1String("activate")) return !line.section(QLatin1Char(' '), 1).trimmed().isEmpty();
    return line == w && (w == QLatin1String("reveal") || w == QLatin1String("hide") || w == QLatin1String("toggle") || w == QLatin1String("focus")
                         || w == QLatin1String("menu") || w == QLatin1String("customise"));
}

DockIpc::DockIpc(QObject *parent) : QObject(parent) {
    connect(&m_server, &QLocalServer::newConnection, this, [this] {
        while (QLocalSocket *s = m_server.nextPendingConnection()) {
            connect(s, &QLocalSocket::readyRead, this, [this, s] {
                const QString w = QString::fromUtf8(s->readAll()).trimmed();
                if (isCommand(w) && w.startsWith(QLatin1String("limits"))) {
                    bool ok = false;
                    const QString said = m_answer ? m_answer(w, &ok) : QString();
                    s->write((ok ? "ok\n" : "no\n") + said.toUtf8());
                } else {
                    if (isCommand(w)) emit command(w);
                    s->write("ok\n");
                }
                s->disconnectFromServer();
            });
            connect(s, &QLocalSocket::disconnected, s, &QObject::deleteLater);
        }
    });
}

bool DockIpc::listen(const QString &p) {
    const QString path = p.isEmpty() ? socketPath() : p;
    QDir().mkpath(QFileInfo(path).absolutePath());
    chmod(QFileInfo(path).absolutePath().toLocal8Bit().constData(), 0700);
    QLocalServer::removeServer(path);
    m_server.setSocketOptions(QLocalServer::UserAccessOption);
    return m_server.listen(path);
}

bool DockIpc::send(const QString &cmd, QString *error, const QString &p, QString *reply) {
    QLocalSocket s;
    s.connectToServer(p.isEmpty() ? socketPath() : p);
    if (!s.waitForConnected(1000)) { if (error) *error = QStringLiteral("no taos-dock is running"); return false; }
    s.write(cmd.toUtf8());
    s.flush();
    s.waitForReadyRead(1000);
    if (!reply) return true;
    QByteArray all = s.readAll();
    while (s.state() == QLocalSocket::ConnectedState && s.waitForReadyRead(1000)) all += s.readAll();
    all += s.readAll();
    const QString text = QString::fromUtf8(all.mid(3));
    if (all.startsWith("ok\n")) { *reply = text; return true; }
    if (error) *error = all.startsWith("no\n") ? text.trimmed() : QStringLiteral("the running taos-dock did not answer");
    return false;
}
