// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The dialog appears without the keyboard, so that nothing being typed lands in it. This is the keyboard
// person's way in: a global key, registered with KWin's shortcut service, that hands the dialog the keyboard.
// It does nothing else.
#include <QDBusConnection>
#include <QObject>

namespace Taos::Pairing {

class FocusKey : public QObject
{
    Q_OBJECT
public:
    explicit FocusKey(const QDBusConnection &bus, QObject *parent = nullptr);
    void start();
Q_SIGNALS:
    void pressed();

private Q_SLOTS:
    void onPressed(const QString &component, const QString &action, qlonglong timestamp);

private:
    QDBusConnection m_bus;
};

} // namespace Taos::Pairing
