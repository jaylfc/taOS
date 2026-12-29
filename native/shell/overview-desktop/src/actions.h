// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QVariantList>

class DesktopView;

// The quick actions: fixed argv or desktop entries, started through taos::launchApp (clean environment,
// own scope); never a shell string. `actions` is what the face draws: [{id, label, hint}].
class QuickActions : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList actions READ actions CONSTANT)
public:
    explicit QuickActions(DesktopView *view, QObject *parent = nullptr);
    QVariantList actions() const;
    Q_INVOKABLE bool run(const QString &id);
private:
    bool launchEntry(const QString &desktopId, const QStringList &extra = {});
    DesktopView *m_view;
};
