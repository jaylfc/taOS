// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QStringList>

// The Meta+Alt+O key that toggles the desktop view, registered with the compositor's global shortcut service
// (org.kde.kglobalaccel, which KWin provides) under the component "taos-overview-desktop", action "toggle".
// Registered by this component itself, so it works as soon as the component starts (no bridge or compositor
// restart) and the person can rebind it in the shortcut settings. No such service (sway): `available` is
// false and the session's own key binding runs `taos-overview-desktop toggle` instead.
class GlobalShortcut : public QObject {
    Q_OBJECT
public:
    static constexpr int kDefaultKey = 0x10000000 | 0x08000000 | 0x4f;   // Qt::META | Qt::ALT | Qt::Key_O
    explicit GlobalShortcut(QObject *parent = nullptr);
    ~GlobalShortcut() override;
    bool registerKey(QString *error = nullptr);
    bool available() const { return m_ok; }
    static QStringList actionId();
signals:
    void pressed();
private slots:
    void onPressed(const QString &component, const QString &action, qlonglong timestamp);
private:
    bool m_ok = false;
};
