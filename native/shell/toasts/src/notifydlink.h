// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The toast surface's side of taos-notifyd's presenter interface (my.taos.Notifyd.Presenter1, see
// notifyd/src/presenter.h): registers as the presenter, turns Show and Hide into model changes, and sends what
// the person did back (InvokeAction, Reply, Dismiss). When taos-notifyd (re)appears on the bus it registers again
// and takes the live set afresh, so neither side has to start first.
#include <QDBusConnection>
#include <QDBusServiceWatcher>
#include <QObject>

class ToastModel;

class NotifydLink : public QObject
{
    Q_OBJECT
public:
    NotifydLink(const QDBusConnection &bus, ToastModel *model, QObject *parent = nullptr);
    void start();
    bool registered() const { return m_registered; }

Q_SIGNALS:
    void registeredChanged(bool on);

private Q_SLOTS:
    void onShow(const QString &json);
    void onHide(uint id, uint reason);

private:
    void registerNow();
    void call(const QString &method, const QVariantList &args);
    static bool ours(const QString &key, uint *id);

    QDBusConnection m_bus;
    ToastModel *m_model;
    QDBusServiceWatcher m_watch;
    bool m_registered = false;
    int m_retries = 0;
    static constexpr int kMaxRetries = 30;
    static constexpr int kRetryMs = 2000;
};
