// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QProcess>
#include <QTimer>
#include <QVariantList>

// The container storage pools of this machine (`incus storage list --format json`), every 60 s while
// active, one process at a time. No incus, or no access: `available` is false and the face says so.
class Pools : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList pools READ pools NOTIFY changed)
    Q_PROPERTY(bool available READ available NOTIFY changed)
public:
    explicit Pools(QObject *parent = nullptr);
    void setActive(bool on);
    QVariantList pools() const { return m_pools; }
    bool available() const { return m_available; }
    // [{name, driver, state, usedBy}] from the JSON incus prints; false when it is not that.
    static bool parse(const QByteArray &json, QVariantList *out);
    // Takes an answer as incus would print it (the offscreen renderer uses this).
    void adopt(const QByteArray &json) { QVariantList l; m_available = parse(json, &l); m_pools = l; emit changed(); }
public slots:
    void tick();
signals:
    void changed();
private:
    QTimer m_timer;
    QProcess m_proc;
    QVariantList m_pools;
    bool m_available = false;
};
