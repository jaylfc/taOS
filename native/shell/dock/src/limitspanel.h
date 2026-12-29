// SPDX-License-Identifier: AGPL-3.0-or-later
// The engine of the dock's AI limits panel (qml/LimitsPanel.qml). It asks nothing of its own: the plans are the
// island's (DockMetrics), turned into the words and numbers the panel and `taos-dock limits` show.
#pragma once
#include <QDBusConnection>
#include <QLocale>
#include <QObject>
#include <QString>
#include <QVariantList>

#include "lockwatch.h"

class DockController;
class DockMetrics;

class LimitsPanel : public QObject {
    Q_OBJECT
    // "closed", "ready", "empty", or DockMetrics::limitsState()
    Q_PROPERTY(QString status READ status NOTIFY changed)
    Q_PROPERTY(QString notice READ notice NOTIFY changed)   // the plain sentence for that state ("" when all is well)
    Q_PROPERTY(QVariantList plans READ plans NOTIFY changed)
public:
    LimitsPanel(DockController *dock, DockMetrics *metrics, const QDBusConnection &bus, QObject *parent = nullptr);

    bool canOpen() const;
    QString status() const { return m_status; }
    QString notice() const { return m_notice; }
    QVariantList plans() const { return m_plans; }
    // The same figures for `taos-dock limits [--json]`. *ok is false when nothing may be shown.
    QString report(bool json, bool *ok = nullptr) const;

    Q_INVOKABLE void opened();   // one per panel on screen
    Q_INVOKABLE void closed();
    Q_INVOKABLE void retry();

signals:
    void changed();

private:
    void rebuild();
    void leaveIfNotAllowed();
    void publish(const QString &status, const QString &notice, const QVariantList &plans);
    QVariantList rows() const;

    DockController *m_dock;
    DockMetrics *m_metrics;
    Taos::Pairing::LockWatch m_lock;
    QLocale m_locale;
    int m_views = 0;
    QString m_status = QStringLiteral("closed"), m_notice;
    QVariantList m_plans;
};
