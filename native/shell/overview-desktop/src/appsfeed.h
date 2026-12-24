// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QPointer>
#include <QVariantList>
#include <QVector>

#include "desktopentry.h"
#include "windowinfo.h"

class CliEngine;

// Running apps, grouped by where they run (this computer, each app group, ...). Windows come from the
// window engine through the dock's own client (`taos-window subscribe` + `list`, event driven); names and
// locations from the installed desktop entries. The engine client exists only while active.
class AppsFeed : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList groups READ groups NOTIFY changed)
    Q_PROPERTY(int windowCount READ windowCount NOTIFY changed)
public:
    explicit AppsFeed(QObject *parent = nullptr);
    ~AppsFeed() override;
    void setActive(bool on);
    QVariantList groups() const { return m_groups; }
    int windowCount() const { return m_count; }
    Q_INVOKABLE void focus(int windowId);
    // [{location, label, kind, apps: [{name, icon, windows, firstId, focused}]}]: host first, then by label.
    static QVariantList group(const QVector<WindowInfo> &windows, const DesktopIndex &idx);
signals:
    void changed();
private:
    void rebuild();
    DesktopIndex m_idx;
    QPointer<CliEngine> m_engine;
    QVariantList m_groups;
    int m_count = 0;
};
