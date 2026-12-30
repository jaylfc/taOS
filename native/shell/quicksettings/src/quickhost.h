// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The few things quick settings asks of the shell that shows it (close the panel, run a program).
// The owner sets the functions; the QML calls the invokables.
#include <QObject>
#include <QString>
#include <QStringList>

#include <functional>

class QuickHost : public QObject {
    Q_OBJECT
public:
    using CloseMenu = std::function<void()>;
    using RunCommand = std::function<void(const QString &, const QStringList &)>;

    explicit QuickHost(QObject *parent = nullptr) : QObject(parent) {}

    void setCloseMenu(CloseMenu f) { m_close = std::move(f); }
    void setRunCommand(RunCommand f) { m_run = std::move(f); }

    Q_INVOKABLE void closeMenu() { if (m_close) m_close(); }
    Q_INVOKABLE void runCommand(const QString &program, const QStringList &args = {}) {
        if (m_run) m_run(program, args);
    }

private:
    CloseMenu m_close;
    RunCommand m_run;
};
