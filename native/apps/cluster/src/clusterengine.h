// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QTimer>
#include <QVariantMap>
#include "taosqt/client.h"
#include "taosqt/error.h"
#include "taosqt/jsonmodel.h"

namespace Taos::Apps {

/// Read-only face over the cluster roster: `GET /api/cluster/workers`, refreshed
/// while the window is visible. A stub for `native/taos-client`'s cluster module
/// (C01, not yet merged): it speaks the workers route directly over the existing
/// client until the typed client lands.
class ClusterEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool loading READ loading NOTIFY loadingChanged)
    Q_PROPERTY(bool loaded READ loaded NOTIFY loadedChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorChanged)
    Q_PROPERTY(QString errorKind READ errorKind NOTIFY errorChanged)
    Q_PROPERTY(QObject *model READ model CONSTANT)
public:
    explicit ClusterEngine(QObject *parent = nullptr);
    bool running() const { return m_running; }
    bool loading() const { return m_loading; }
    bool loaded() const { return m_loaded; }
    QString errorText() const { return m_errorText; }
    QString errorKind() const { return m_errorKind; }
    Taos::JsonListModel *model() const { return m_model; }
    Q_INVOKABLE void start();
    Q_INVOKABLE void stop();
    Q_INVOKABLE void refresh();
    /// The row for `name`, or an empty map when unknown.
    Q_INVOKABLE QVariantMap machine(const QString &name) const;
public Q_SLOTS:
    void setRunning(bool on);
Q_SIGNALS:
    void runningChanged();
    void loadingChanged();
    void loadedChanged();
    void errorChanged();
    void loaded();
    void failed(const Taos::Error &error);
private:
    void onReply(quint64 requestId, const Taos::Result &r);
    void setLoading(bool);
    void setLoaded(bool);
    Taos::Client *client() const;
    QTimer m_poll;
    Taos::JsonListModel *m_model;
    quint64 m_requestId = 0;
    bool m_running = false, m_loading = false, m_loaded = false;
    QString m_errorText, m_errorKind;
};

}
