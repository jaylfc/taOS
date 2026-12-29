// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The presenter side of taos-notifyd: what a popup surface (taos-toasts) talks to. The daemon keeps the
// live set (every notification shown and not yet closed) and hands each one to the ONE registered
// presenter; the presenter answers with what the person did (an action, a reply, a dismissal or an
// expiry) and the daemon turns that into the freedesktop signal the app is waiting for, sent to the app
// that raised it. Interface my.taos.Notifyd.Presenter1 on /my/taos/Notifyd:
//
//   s    Register()                     the caller becomes the presenter; returns the live set (JSON array)
//        InvokeAction(u id, s key)      -> ActionInvoked(id, key), then NotificationClosed(id, 2) unless resident
//        Reply(u id, s text)            -> NotificationReplied(id, text), then NotificationClosed(id, 2)
//        Dismiss(u id, u reason)        reason 1 expired or 2 dismissed -> NotificationClosed(id, reason)
//   signal Show(s json)                 a new or replaced notification (sent to the presenter only)
//   signal Hide(u id, u reason)         it is gone (the app closed it, or the presenter's own answer)
//
// Only the registered presenter may answer. The live set survives a presenter restart (it registers again
// and gets it back). It is bounded: past kMaxLive the oldest non-critical entry is dropped from it (the
// notification itself is already in the write-ahead buffer, so nothing is lost from the history).
#include <QDBusAbstractAdaptor>
#include <QDBusConnection>
#include <QDBusContext>
#include <QDBusServiceWatcher>
#include <QHash>
#include <QJsonObject>
#include <QObject>
#include <QStringList>
#include <QVariantMap>

#include "notification.h"

namespace Taos::Notifyd {

constexpr int kMaxLive = 256;

/// The JSON a presenter gets for one notification (pure, tested on its own).
QJsonObject presenterJson(const Notification &n, const QVariantMap &hints);

class PresenterHub : public QObject, public QDBusContext
{
    Q_OBJECT
public:
    explicit PresenterHub(QObject *parent = nullptr);
    /// Export /my/taos/Notifyd on `bus` and remember it for the signals. False when the path is taken.
    bool attach(const QDBusConnection &bus);
    void setTrustedDirs(const QStringList &dirs) { m_trustedDirs = dirs; }
    bool hasPresenter() const { return !m_presenter.isEmpty(); }
    QString presenter() const { return m_presenter; }
    int liveCount() const { return int(m_live.size()); }

    /// A notification was accepted (or a transient one is to be shown): add or replace it and show it.
    void show(const QString &sender, const Notification &n, const QVariantMap &hints);
    /// The app closed it (CloseNotification): hide it, no signal back to the app beyond the one the
    /// service already sends. False when it is on screen but not `sender`'s (another app's, or a controller item).
    bool appClosed(const QString &sender, quint32 id);

    // Called through the adaptor.
    QString registerPresenter();
    void invokeAction(quint32 id, const QString &key);
    void reply(quint32 id, const QString &text);
    void dismiss(quint32 id, quint32 reason);

    /// A controller item (taos-notifyd's controller feed): shown like any other, but its answers go to the feed
    /// (externalAction, externalReply) instead of an app, and it stays until the feed closes it.
    void showExternal(quint32 id, const QJsonObject &json);
    void closeExternal(quint32 id, quint32 reason);
    bool isLive(quint32 id) const { return m_live.contains(id); }

Q_SIGNALS:
    void presenterChanged();
    /// What the presenter is sent, for in-process observers (the tests).
    void shown(const QJsonObject &json);
    void hidden(quint32 id, quint32 reason);
    void externalAction(quint32 id, const QString &key);
    void externalReply(quint32 id, const QString &text);

private:
    struct Live
    {
        QString sender;      ///< the bus connection that raised it: where its answers go
        QJsonObject json;    ///< what the presenter was shown
        QStringList actionKeys;
        bool critical = false, resident = false, inlineReply = false;
        bool external = false; ///< a controller item: answers go to the feed, not to an app
    };
    void insert(quint32 id, const Live &l);
    bool callerIsPresenter();
    void toApp(const QString &sender, const QString &signal, const QVariantList &args);
    void toPresenter(const QString &signal, const QVariantList &args);
    void pushToPilld(quint32 id, const Live &l);
    void closeInPilld(quint32 id, quint32 reason);
    void refreshPilldOwner(const QString &newOwner);
    void close(quint32 id, quint32 reason);

    QDBusConnection m_bus{QString()};
    QDBusServiceWatcher m_watch;
    QDBusServiceWatcher m_pilldWatch;
    QString m_presenter;
    QString m_pilldUnique;
    QStringList m_trustedDirs;
    QHash<quint32, Live> m_live;
    QList<quint32> m_order; ///< oldest first
};

class PresenterAdaptor : public QDBusAbstractAdaptor
{
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "my.taos.Notifyd.Presenter1")
public:
    explicit PresenterAdaptor(PresenterHub *hub);

public Q_SLOTS:
    QString Register();
    void InvokeAction(uint id, const QString &key);
    void Reply(uint id, const QString &text);
    void Dismiss(uint id, uint reason);

Q_SIGNALS:
    void Show(const QString &json);
    void Hide(uint id, uint reason);

private:
    PresenterHub *m_hub;
};

} // namespace Taos::Notifyd
