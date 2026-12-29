// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <functional>
#include <QLocalServer>
#include <QObject>

// The running dock listens on $XDG_RUNTIME_DIR/taos-shell/dock.sock (the shell's folder). `taos-dock
// reveal|hide|toggle|focus|menu` writes one word to it, `taos-dock activate <key>` one line; Super+D runs `taos-dock focus`.
// `taos-dock limits [--json]` is the one question: the running dock answers it, with the panel's own lock gate.
class DockIpc : public QObject {
    Q_OBJECT
public:
    explicit DockIpc(QObject *parent = nullptr);
    static QString socketPath();
    static bool isCommand(const QString &w);
    bool listen(const QString &path = QString());
    // Answers "limits" lines: the text, and *ok false when nothing may be shown.
    void setAnswer(std::function<QString(const QString &line, bool *ok)> answer) { m_answer = std::move(answer); }
    // Client side: false (and `error`) when no dock answers. With `reply`, a question: false too when the dock
    // refuses, with what it said in `error`.
    static bool send(const QString &command, QString *error, const QString &path = QString(), QString *reply = nullptr);
signals:
    void command(const QString &word);
private:
    QLocalServer m_server;
    std::function<QString(const QString &, bool *)> m_answer;
};
