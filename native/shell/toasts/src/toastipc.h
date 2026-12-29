// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QLocalServer>
#include <QObject>

// The running taos-toasts listens on $XDG_RUNTIME_DIR/taos-shell/toasts.sock (the shell's folder). `taos-toasts
// focus` writes one word to it (the key, an agent, or a script); a running instance answers and takes the keyboard
// for the cards. With no instance running, sending fails and the caller says so.
class ToastIpc : public QObject {
    Q_OBJECT
public:
    explicit ToastIpc(QObject *parent = nullptr);
    static QString socketPath();
    static bool isCommand(const QString &w);
    bool listen(const QString &path = QString());
    // Client side: false (and `error`) when no running instance answers.
    static bool send(const QString &command, QString *error, const QString &path = QString());
signals:
    void command(const QString &word);
private:
    QLocalServer m_server;
};