// SPDX-License-Identifier: AGPL-3.0-or-later
#include "notifydlink.h"

#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QJsonArray>
#include <QJsonDocument>
#include <QTimer>
#include <QJsonObject>
#include <cstdio>

#include "toastmodel.h"

using namespace Qt::StringLiterals;

static const QString kName = u"org.freedesktop.Notifications"_s;
static const QString kPath = u"/my/taos/Notifyd"_s;
static const QString kIface = u"my.taos.Notifyd.Presenter1"_s;
static const QString kSource = u"fd"_s;

NotifydLink::NotifydLink(const QDBusConnection &bus, ToastModel *model, QObject *parent)
    : QObject(parent), m_bus(bus), m_model(model)
{
    connect(m_model, &ToastModel::actionRequested, this, [this](const QString &key, const QString &action) {
        uint id = 0;
        if (ours(key, &id))
            call(u"InvokeAction"_s, {id, action});
    });
    connect(m_model, &ToastModel::replyRequested, this, [this](const QString &key, const QString &text) {
        uint id = 0;
        if (ours(key, &id))
            call(u"Reply"_s, {id, text});
    });
    connect(m_model, &ToastModel::dismissRequested, this, [this](const QString &key, int reason) {
        uint id = 0;
        if (ours(key, &id))
            call(u"Dismiss"_s, {id, uint(reason)});
    });
}

bool NotifydLink::ours(const QString &key, uint *id)
{
    if (!key.startsWith(u"fd:"_s))
        return false;
    bool ok = false;
    *id = key.mid(3).toUInt(&ok);
    return ok;
}

void NotifydLink::start()
{
    // Show and Hide are sent to the presenter only; subscribe before registering so nothing falls in between.
    m_bus.connect(kName, kPath, kIface, u"Show"_s, this, SLOT(onShow(QString)));
    m_bus.connect(kName, kPath, kIface, u"Hide"_s, this, SLOT(onHide(uint, uint)));
    m_watch.setConnection(m_bus);
    m_watch.setWatchMode(QDBusServiceWatcher::WatchForRegistration | QDBusServiceWatcher::WatchForUnregistration);
    m_watch.addWatchedService(kName);
    connect(&m_watch, &QDBusServiceWatcher::serviceRegistered, this, [this] { m_retries = 0; registerNow(); });
    connect(&m_watch, &QDBusServiceWatcher::serviceUnregistered, this, [this] {
        // taos-notifyd went away: its toasts can no longer be answered.
        m_model->clearSource(kSource);
        if (m_registered) {
            m_registered = false;
            Q_EMIT registeredChanged(false);
        }
    });
    if (m_bus.interface() && m_bus.interface()->isServiceRegistered(kName))
        registerNow();
}

void NotifydLink::registerNow()
{
    const QDBusMessage m = QDBusMessage::createMethodCall(kName, kPath, kIface, u"Register"_s);
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(m, 5000), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w] {
        w->deleteLater();
        const QDBusPendingReply<QString> r = *w;
        if (r.isError()) {
            // A presenter that is still on the bus (a previous taos-toasts on its way out) holds the place: try again
            // for a minute. Anything else: another notification server owns the name, there is nothing to present.
            fprintf(stderr, "taos-toasts: cannot register with the notification server: %s\n", qPrintable(r.error().message()));
            if (r.error().type() == QDBusError::AccessDenied && m_retries++ < kMaxRetries)
                QTimer::singleShot(kRetryMs, this, [this] { registerNow(); });
            return;
        }
        m_model->clearSource(kSource); // the live set below is the whole truth now
        for (const QJsonValue &v : QJsonDocument::fromJson(r.value().toUtf8()).array())
            m_model->add(toastFromPresenter(v.toObject()));
        if (!m_registered) {
            m_registered = true;
            Q_EMIT registeredChanged(true);
        }
    });
}

void NotifydLink::onShow(const QString &json)
{
    const QJsonObject o = QJsonDocument::fromJson(json.toUtf8()).object();
    if (o.isEmpty())
        return;
    m_model->add(toastFromPresenter(o));
}

void NotifydLink::onHide(uint id, uint)
{
    m_model->remove(u"fd:%1"_s.arg(id));
}

void NotifydLink::call(const QString &method, const QVariantList &args)
{
    QDBusMessage m = QDBusMessage::createMethodCall(kName, kPath, kIface, method);
    m.setArguments(args);
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(m, 5000), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [w, method] {
        w->deleteLater();
        if (w->isError()) // the notification was already gone, or the server restarted: say so, never silently
            fprintf(stderr, "taos-toasts: %s refused: %s\n", qPrintable(method), qPrintable(w->error().message()));
    });
}
