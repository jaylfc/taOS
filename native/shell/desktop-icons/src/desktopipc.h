// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QLocalServer>
#include <QObject>
#include <functional>

// The running desktop listens on $XDG_RUNTIME_DIR/taos-shell/desktop-icons.sock (the shell's folder, mode 0700).
// A client writes one line ("menu Notes.txt", "rename file:Plan.md", "select home") and reads one line back
// ("ok" or "error: <why>"). Only things that need the screen go through it; everything else the CLI does itself.
class DesktopIpc : public QObject {
    Q_OBJECT
public:
    using Handler = std::function<bool(const QString &line, QString *reply)>;
    explicit DesktopIpc(Handler h, QObject *parent = nullptr);
    static QString socketPath();
    bool listen(const QString &path = QString());
    // Client side: false (and `reply` says why) when no desktop answers or it refused.
    static bool send(const QString &line, QString *reply, const QString &path = QString());
private:
    QLocalServer m_server;
    Handler m_handler;
};
