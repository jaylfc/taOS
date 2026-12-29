// SPDX-License-Identifier: AGPL-3.0-or-later
#include "presenter.h"

#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QJsonArray>
#include <QJsonDocument>

#include "shellcaller.h"

using namespace Qt::StringLiterals;

namespace Taos::Notifyd {

static const QString kPath = u"/my/taos/Notifyd"_s;
static const QString kIface = u"my.taos.Notifyd.Presenter1"_s;
static const QString kFdPath = u"/org/freedesktop/Notifications"_s;
static const QString kFdIface = u"org.freedesktop.Notifications"_s;
static const QString kDefault = u"default"_s;
static const QString kReply = u"inline-reply"_s; // the KDE inline-reply convention

QJsonObject presenterJson(const Notification &n, const QVariantMap &hints)
{
    QJsonArray buttons;
    bool hasDefault = false, inlineReply = false;
    for (const auto &a : n.actions) {
        if (a.first == kDefault) { hasDefault = true; continue; }       // a click on the toast itself
        if (a.first == kReply) { inlineReply = true; continue; }        // the reply field, not a button
        buttons.append(QJsonObject{{u"key"_s, a.first}, {u"label"_s, a.second}});
    }
    return QJsonObject{
        {u"id"_s, qint64(n.fdId)},
        {u"app"_s, n.appName},
        {u"app_key"_s, appKey(n)},
        {u"desktop_entry"_s, n.desktopEntry},
        {u"icon"_s, n.icon},
        {u"summary"_s, n.summary},
        {u"body"_s, n.body},
        {u"category"_s, n.category},
        {u"urgency"_s, n.urgency},
        {u"actions"_s, buttons},
        {u"has_default"_s, hasDefault},
        {u"inline_reply"_s, inlineReply},
        {u"reply_placeholder"_s, clip(stripMarkup(hints.value(u"x-kde-reply-placeholder-text"_s).toString()), 128)},
        {u"resident"_s, hints.value(u"resident"_s).toBool()},
        {u"transient"_s, n.transient},
        {u"expire_ms"_s, n.expireMs},
        {u"posted_at"_s, n.postedAt},
    };
}

PresenterHub::PresenterHub(QObject *parent)
    : QObject(parent), m_trustedDirs(Taos::ShellCaller::defaultTrustedDirs())
{
    new PresenterAdaptor(this);
    m_watch.setWatchMode(QDBusServiceWatcher::WatchForUnregistration);
    connect(&m_watch, &QDBusServiceWatcher::serviceUnregistered, this, [this](const QString &name) {
        if (name != m_presenter)
            return;
        m_presenter.clear(); // the live set stays: a restarted presenter gets it back
        m_watch.setWatchedServices({});
        Q_EMIT presenterChanged();
    });
    m_pilldWatch.setWatchMode(QDBusServiceWatcher::WatchForOwnerChange);
    m_pilldWatch.setWatchedServices({u"my.taos.Pilld"_s});
    connect(&m_pilldWatch, &QDBusServiceWatcher::serviceOwnerChanged, this,
            [this](const QString &, const QString &, const QString &newOwner) { refreshPilldOwner(newOwner); });
    // Single place for all four ways a notification ends (kMaxLive eviction, appClosed, close, closeExternal).
    connect(this, &PresenterHub::hidden, this, [this](quint32 id, quint32) { closeInPilld(id); });
}

bool PresenterHub::attach(const QDBusConnection &bus)
{
    m_bus = bus;
    m_watch.setConnection(bus);
    m_pilldWatch.setConnection(bus);
    const bool ok = m_bus.registerObject(kPath, this, QDBusConnection::ExportAdaptors);
    if (ok && m_bus.interface()) {
        refreshPilldOwner(m_bus.interface()->serviceOwner(u"my.taos.Pilld"_s).value());
    }
    return ok;
}

void PresenterHub::refreshPilldOwner(const QString &newOwner)
{
    if (newOwner.isEmpty()) {
        m_pilldUnique.clear();
        return;
    }
    if (newOwner == m_pilldUnique) return;
    m_pilldUnique.clear();
    if (!Taos::ShellCaller::isTrustedCaller(m_bus, newOwner, m_trustedDirs)) return;
    m_pilldUnique = newOwner;
    // Replay every live notification to the verified taos-pilld unique name.
    for (quint32 id : std::as_const(m_order)) {
        if (m_live.contains(id)) pushToPilld(id, m_live.value(id));
    }
}

bool PresenterHub::callerIsPresenter()
{
    if (!calledFromDBus())
        return true; // an in-process call (tests, the daemon itself)
    const QString who = message().service();
    if (!m_presenter.isEmpty() && who == m_presenter)
        return true;
    // Compare only against the unique name verified when my.taos.Pilld appeared (survives on-disk updates).
    if (!m_pilldUnique.isEmpty() && who == m_pilldUnique)
        return true;
    sendErrorReply(QDBusError::AccessDenied, u"only the registered presenter or taos-pilld may answer a notification"_s);
    return false;
}

void PresenterHub::toApp(const QString &sender, const QString &signal, const QVariantList &args)
{
    // Sent to the app that raised the notification, never broadcast: a reply's text is for that app only. A
    // notification without a bus sender (raised in process) has nobody to tell.
    if (sender.isEmpty())
        return;
    QDBusMessage m = QDBusMessage::createTargetedSignal(sender, kFdPath, kFdIface, signal);
    m.setArguments(args);
    m_bus.send(m);
}

void PresenterHub::toPresenter(const QString &signal, const QVariantList &args)
{
    if (m_presenter.isEmpty() || !m_bus.isConnected())
        return;
    QDBusMessage m = QDBusMessage::createTargetedSignal(m_presenter, kPath, kIface, signal);
    m.setArguments(args);
    m_bus.send(m);
}

void PresenterHub::show(const QString &sender, const Notification &n, const QVariantMap &hints)
{
    Live l;
    l.sender = sender;
    l.json = presenterJson(n, hints);
    l.critical = n.critical();
    l.resident = l.json[u"resident"_s].toBool();
    l.inlineReply = l.json[u"inline_reply"_s].toBool();
    for (const auto &a : n.actions)
        l.actionKeys << a.first;
    insert(n.fdId, l);
}

void PresenterHub::showExternal(quint32 id, const QJsonObject &json)
{
    Live l;
    l.external = true;
    l.json = json;
    l.critical = json[u"urgency"_s].toString() == u"critical"_s;
    l.inlineReply = json[u"inline_reply"_s].toBool();
    for (const QJsonValue &a : json[u"actions"_s].toArray())
        l.actionKeys << a[u"key"_s].toString();
    if (json[u"has_default"_s].toBool())
        l.actionKeys << kDefault;
    insert(id, l);
}

void PresenterHub::closeExternal(quint32 id, quint32 reason)
{
    if (m_live.contains(id))
        close(id, reason);
}

void PresenterHub::pushToPilld(quint32 id, const Live &l)
{
    if (!m_bus.isConnected() || m_pilldUnique.isEmpty()) return;
    QStringList encodedActions;
    const QJsonArray arr = l.json[u"actions"_s].toArray();
    for (const QJsonValue &av : arr) {
        const QJsonObject ao = av.toObject();
        const QString key = ao[u"key"_s].toString();
        const QString label = ao[u"label"_s].toString();
        if (!key.isEmpty() && key != kDefault && key != kReply) {
            encodedActions << (key + QLatin1Char('\t') + (label.isEmpty() ? key : label));
        }
    }
    const bool isQuestion = (l.external && (!encodedActions.isEmpty() || l.inlineReply)) || l.inlineReply;
    const QString appName = l.json[u"app"_s].toString();
    QString appKey = l.json[u"app_key"_s].toString();
    if (appKey.isEmpty()) appKey = appName.toLower();
    const QString urgency = l.json[u"urgency"_s].toString();
    QDBusMessage pm = QDBusMessage::createMethodCall(m_pilldUnique, u"/my/taos/Pilld"_s, u"my.taos.Pilld1"_s, u"PushNotification"_s);
    pm.setArguments({id, appName, l.json[u"summary"_s].toString(),
                     l.json[u"body"_s].toString(), encodedActions, isQuestion,
                     appKey, urgency.isEmpty() ? u"normal"_s : urgency});
    m_bus.asyncCall(pm);
}

void PresenterHub::closeInPilld(quint32 id)
{
    if (!m_bus.isConnected() || m_pilldUnique.isEmpty()) return;
    QDBusMessage pm = QDBusMessage::createMethodCall(m_pilldUnique, u"/my/taos/Pilld"_s, u"my.taos.Pilld1"_s, u"CloseNotification"_s);
    pm.setArguments({id});
    m_bus.asyncCall(pm);
}

void PresenterHub::insert(quint32 id, const Live &l)
{
    if (!m_live.contains(id))
        m_order.append(id);
    m_live.insert(id, l);
    // Bounded: the oldest non-critical entry goes first (its row is in the buffer, so the history keeps it).
    while (m_live.size() > kMaxLive) {
        qsizetype victim = -1;
        for (qsizetype i = 0; i < m_order.size(); ++i)
            if (!m_live.value(m_order[i]).critical) { victim = i; break; }
        if (victim < 0)
            victim = 0;
        const quint32 gone = m_order.takeAt(victim);
        m_live.remove(gone);
        toPresenter(u"Hide"_s, {gone, 2u});
        Q_EMIT hidden(gone, 2u);
    }
    toPresenter(u"Show"_s, {QString::fromUtf8(QJsonDocument(l.json).toJson(QJsonDocument::Compact))});
    pushToPilld(id, l);
    Q_EMIT shown(l.json);
}

bool PresenterHub::appClosed(const QString &sender, quint32 id)
{
    const auto it = m_live.constFind(id);
    if (it == m_live.constEnd())
        return true; // not on screen (expired, dismissed, or never shown): the close is still the app's to report
    if (it->external || (!sender.isEmpty() && it->sender != sender))
        return false;
    m_live.erase(it);
    m_order.removeAll(id);
    toPresenter(u"Hide"_s, {id, 3u});
    Q_EMIT hidden(id, 3u);
    return true;
}

void PresenterHub::close(quint32 id, quint32 reason)
{
    const Live l = m_live.take(id);
    m_order.removeAll(id);
    toApp(l.sender, u"NotificationClosed"_s, {id, reason});
    toPresenter(u"Hide"_s, {id, reason});
    Q_EMIT hidden(id, reason);
}

QString PresenterHub::registerPresenter()
{
    if (calledFromDBus()) {
        const QString who = message().service();
        if (who != m_presenter) {
            // One presenter, first come: while it is still on the bus nobody else may take its place (and so read
            // every notification or answer for it). A restarted toast surface gets in once the old one has gone.
            if (!m_presenter.isEmpty() && m_bus.interface() && m_bus.interface()->isServiceRegistered(m_presenter)) {
                sendErrorReply(QDBusError::AccessDenied, u"a presenter is already registered"_s);
                return {};
            }
            m_presenter = who;
            m_watch.setWatchedServices({who});
            Q_EMIT presenterChanged();
        }
    }
    QJsonArray live;
    for (quint32 id : std::as_const(m_order))
        live.append(m_live.value(id).json);
    return QString::fromUtf8(QJsonDocument(live).toJson(QJsonDocument::Compact));
}

void PresenterHub::invokeAction(quint32 id, const QString &key)
{
    if (!callerIsPresenter())
        return;
    const auto it = m_live.constFind(id);
    if (it == m_live.constEnd() || key == kReply || !it->actionKeys.contains(key)) {
        if (calledFromDBus())
            sendErrorReply(QDBusError::InvalidArgs, u"no such notification or action"_s);
        return;
    }
    const Live l = *it;
    if (l.external) { // the feed answers the controller and closes it once the answer is taken
        Q_EMIT externalAction(id, key);
        return;
    }
    toApp(l.sender, u"ActionInvoked"_s, {id, key});
    if (!l.resident)
        close(id, 2);
}

void PresenterHub::reply(quint32 id, const QString &text)
{
    if (!callerIsPresenter())
        return;
    const auto it = m_live.constFind(id);
    if (it == m_live.constEnd() || !it->inlineReply || text.trimmed().isEmpty()) {
        if (calledFromDBus())
            sendErrorReply(QDBusError::InvalidArgs, u"this notification takes no reply"_s);
        return;
    }
    if (it->external) {
        Q_EMIT externalReply(id, text.left(4096));
        return;
    }
    toApp(it->sender, u"NotificationReplied"_s, {id, text.left(4096)});
    close(id, 2);
}

void PresenterHub::dismiss(quint32 id, quint32 reason)
{
    if (!callerIsPresenter())
        return;
    if ((reason != 1 && reason != 2) || !m_live.contains(id)) {
        if (calledFromDBus())
            sendErrorReply(QDBusError::InvalidArgs, u"reason must be 1 (expired) or 2 (dismissed) for a live notification"_s);
        return;
    }
    close(id, reason);
}

PresenterAdaptor::PresenterAdaptor(PresenterHub *hub) : QDBusAbstractAdaptor(hub), m_hub(hub) {}
QString PresenterAdaptor::Register() { return m_hub->registerPresenter(); }
void PresenterAdaptor::InvokeAction(uint id, const QString &key) { m_hub->invokeAction(id, key); }
void PresenterAdaptor::Reply(uint id, const QString &text) { m_hub->reply(id, text); }
void PresenterAdaptor::Dismiss(uint id, uint reason) { m_hub->dismiss(id, reason); }

} // namespace Taos::Notifyd
