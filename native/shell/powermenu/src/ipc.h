// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QLocalServer>
#include <QObject>
#include <QString>
#include <functional>

namespace taos::powermenu {

// `show` is the menu: it holds a lock file for as long as it lives and answers hide, status and show on a unix
// socket beside it, one line in, one line out ("ok", "ok <text>" or "error: <text>").
QString runtimeDir();   // $XDG_RUNTIME_DIR/taos, empty without XDG_RUNTIME_DIR

enum class Sent { Answered, NoMenu, Failed };
// NoMenu: nobody holds the lock file, so there is no menu. Failed: there is one, but it gave no answer in time.
Sent send(const QString &dir, const QString &word, QString *reply, int timeoutMs = 1500);

class Server : public QObject {
    Q_OBJECT
public:
    using Handler = std::function<QString(const QString &)>;
    ~Server() override;
    // First thing in the program: from here on a hide waits for the socket instead of finding no menu.
    // False when another menu holds the lock file (*taken = true) or it cannot be made.
    bool take(const QString &dir, bool *taken, QString *error);
    bool listen(const QString &dir, Handler h, QString *error);
private:
    QLocalServer m_server;
    Handler m_handler;
    int m_lock = -1;
};

}  // namespace taos::powermenu
