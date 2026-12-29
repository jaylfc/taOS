// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pillclient.h"

#include <QClipboard>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalSocket>
#include <QMimeData>
#include <QTimer>
#include <unistd.h>

using namespace Qt::StringLiterals;

namespace {
constexpr const char *kPillService = "my.taos.Pilld";
constexpr const char *kPillPath = "/my/taos/Pilld";
constexpr const char *kPillIface = "my.taos.Pilld1";
}  // namespace

PillClient::PillClient(const QDBusConnection &bus, QObject *parent)
    : QObject(parent), m_bus(bus) {}

// Clipboard histories that follow the KDE hint leave a secret out.
static void copyToClipboard(const QString &code) {
    auto *data = new QMimeData;
    data->setText(code);
    data->setData(QStringLiteral("x-kde-passwordManagerHint"), QByteArrayLiteral("secret"));
    QGuiApplication::clipboard()->setMimeData(data);
}

void PillClient::start() {
    if (!m_bus.isConnected()) return;
    if (!m_watcher) {
        m_watcher = new QDBusServiceWatcher(
            QString::fromLatin1(kPillService), m_bus,
            QDBusServiceWatcher::WatchForRegistration | QDBusServiceWatcher::WatchForUnregistration, this);
        connect(m_watcher, &QDBusServiceWatcher::serviceRegistered, this, &PillClient::onServiceRegistered);
        connect(m_watcher, &QDBusServiceWatcher::serviceUnregistered, this, &PillClient::onServiceUnregistered);
    }
    m_bus.connect(QString::fromLatin1(kPillService), QString::fromLatin1(kPillPath),
                  QString::fromLatin1(kPillIface), QStringLiteral("ItemsChanged"),
                  this, SLOT(onItemsChanged(QString)));
    m_bus.connect(QString::fromLatin1(kPillService), QString::fromLatin1(kPillPath),
                  QString::fromLatin1(kPillIface), QStringLiteral("LockedChanged"),
                  this, SLOT(onLockedChanged(bool)));
    if (m_bus.interface() && m_bus.interface()->isServiceRegistered(QString::fromLatin1(kPillService))) {
        registerAndFetch();
    }
}

void PillClient::registerAndFetch() {
    if (!m_bus.isConnected()) return;
    QDBusMessage reg = QDBusMessage::createMethodCall(
        QString::fromLatin1(kPillService), QString::fromLatin1(kPillPath),
        QString::fromLatin1(kPillIface), QStringLiteral("RegisterFace"));
    auto *rw = new QDBusPendingCallWatcher(m_bus.asyncCall(reg), this);
    connect(rw, &QDBusPendingCallWatcher::finished, this, [this](QDBusPendingCallWatcher *w) {
        w->deleteLater();
        QDBusPendingReply<QString> reply = *w;
        if (reply.isError()) return;
        m_connected = true;
        // LockedChanged only announces changes: ask for the state itself before showing anything.
        QDBusMessage lock = QDBusMessage::createMethodCall(
            QString::fromLatin1(kPillService), QString::fromLatin1(kPillPath),
            QString::fromLatin1(kPillIface), QStringLiteral("IsLocked"));
        auto *lw = new QDBusPendingCallWatcher(m_bus.asyncCall(lock), this);
        connect(lw, &QDBusPendingCallWatcher::finished, this, [this](QDBusPendingCallWatcher *w3) {
            w3->deleteLater();
            QDBusPendingReply<bool> r3 = *w3;
            if (!r3.isError()) setLockedState(r3.value());
        });
        QDBusMessage get = QDBusMessage::createMethodCall(
            QString::fromLatin1(kPillService), QString::fromLatin1(kPillPath),
            QString::fromLatin1(kPillIface), QStringLiteral("GetItems"));
        auto *gw = new QDBusPendingCallWatcher(m_bus.asyncCall(get), this);
        connect(gw, &QDBusPendingCallWatcher::finished, this, [this](QDBusPendingCallWatcher *w2) {
            w2->deleteLater();
            QDBusPendingReply<QString> r2 = *w2;
            if (!r2.isError()) applyItemsJson(r2.value());
        });
        emit changed();
    });
}

void PillClient::onServiceRegistered(const QString &) {
    registerAndFetch();
}

void PillClient::onServiceUnregistered(const QString &) {
    const bool wasConnected = m_connected;
    m_connected = false;
    m_open = false;
    const bool cleared = clearItem();
    if (wasConnected && !cleared) emit changed();
}

void PillClient::onItemsChanged(const QString &json) {
    const bool wasConnected = m_connected;
    m_connected = true;
    applyItemsJson(json);
    if (!wasConnected && m_kind == QLatin1String("rest")) emit changed();
}

void PillClient::onLockedChanged(bool locked) {
    setLockedState(locked);
}

void PillClient::setLockedState(bool locked) {
    if (m_locked == locked) return;
    m_locked = locked;
    m_copyFailed = false;
    if (locked) {
        // Drop the words at once: the filtered list from taos-pilld arrives a moment later.
        m_open = false;
        m_title.clear();
        m_body.clear();
        m_appName.clear();
        m_actions.clear();
        m_timer.clear();
        for (const char *key : {"title", "artist", "artUrl", "appName", "icon"}) m_media.remove(QLatin1String(key));
    }
    emit changed();
}

bool PillClient::clearItem() {
    const bool had = m_kind != QLatin1String("rest") || !m_itemId.isEmpty() || !m_media.isEmpty() || !m_timer.isEmpty();
    m_media.clear();
    m_timer.clear();
    m_kind = QStringLiteral("rest");
    m_itemId.clear();
    m_copyFailed = false;
    m_notifyId = 0;
    m_title.clear();
    m_body.clear();
    m_appName.clear();
    m_percent = 0;
    m_muted = false;
    m_actions.clear();
    if (had) emit changed();
    return had;
}

void PillClient::applyItemsJson(const QString &json) {
    const QJsonDocument doc = QJsonDocument::fromJson(json.toUtf8());
    if (!doc.isArray() || doc.array().isEmpty()) {
        clearItem();
        return;
    }
    const QJsonObject top = doc.array().first().toObject();
    const QString kind = top.value(u"kind"_s).toString();
    if (kind.isEmpty()) {
        clearItem();
        return;
    }
    const QString prevId = m_itemId;
    const quint32 prevNotifyId = m_notifyId;
    const QString prevTitle = m_title;
    const QString prevBody = m_body;
    const QVariantList prevActions = m_actions;
    m_kind = kind;
    m_itemId = top.value(u"id"_s).toString();
    if (m_itemId != prevId) m_copyFailed = false;  // it belongs to the code it happened to
    m_notifyId = quint32(top.value(u"notifyId"_s).toInteger(0));
    m_title = top.value(u"title"_s).toString();
    m_body = top.value(u"body"_s).toString();
    m_appName = top.value(u"appName"_s).toString();
    m_percent = top.value(u"percent"_s).toInt(0);
    m_muted = top.value(u"muted"_s).toBool(false);
    m_actions.clear();
    const QJsonArray acts = top.value(u"actions"_s).toArray();
    for (const QJsonValue &av : acts) {
        const QJsonObject ao = av.toObject();
        const QString key = ao.value(u"key"_s).toString();
        const QString label = ao.value(u"label"_s).toString();
        if (!key.isEmpty() || !label.isEmpty()) {
            // The question's id makes each question's buttons their own: the face reuses buttons for an equal list.
            m_actions << QVariantMap{{u"key"_s, key}, {u"label"_s, label.isEmpty() ? key : label}, {u"notifyId"_s, m_notifyId}};
        }
    }
    if (m_itemId != prevId || m_notifyId != prevNotifyId || m_title != prevTitle || m_body != prevBody || m_actions != prevActions) {
        m_itemChangedTimer.restart();
    }
    const QString prevMedia = m_media.value(u"id"_s).toString();
    m_media.clear();
    m_timer.clear();
    for (const QJsonValue &v : doc.array()) {
        const QJsonObject o = v.toObject();
        const QString k = o.value(u"kind"_s).toString();
        if (k == u"media"_s && m_media.isEmpty()) m_media = o.toVariantMap();
        if ((k == u"timer"_s || k == u"timer_end"_s) && m_timer.isEmpty()) m_timer = o.toVariantMap();
    }
    if (m_kind == u"question"_s) m_open = false;
    if (cardShown() && m_media.value(u"id"_s).toString() != prevMedia) refreshMedia();
    emit changed();

    // Announce each new agent question once for screen readers.
    if (m_kind == QLatin1String("question") && !m_itemId.isEmpty() && m_itemId != m_lastAnnouncedQuestionId) {
        m_lastAnnouncedQuestionId = m_itemId;
        m_announcement = m_body.isEmpty() ? m_title : (m_title + QStringLiteral(": ") + m_body);
        emit announcementChanged(m_announcement);
    }
}

void PillClient::invokeAction(quint32 notifyId, const QString &key) {
    if (!m_bus.isConnected() || notifyId == 0) return;
    // Never answer a different item than the one currently shown, or within 400 ms of an item swap.
    if (notifyId != m_notifyId) return;
    if (m_answerGuardMs > 0 && m_itemChangedTimer.isValid() && m_itemChangedTimer.elapsed() < m_answerGuardMs) return;
    QDBusMessage m = QDBusMessage::createMethodCall(
        QString::fromLatin1(kPillService), QString::fromLatin1(kPillPath),
        QString::fromLatin1(kPillIface), QStringLiteral("InvokeAction"));
    m.setArguments({notifyId, key});
    m_bus.asyncCall(m);
}

void PillClient::call(const QString &method, const QVariantList &args) {
    if (!m_bus.isConnected()) return;
    QDBusMessage m = QDBusMessage::createMethodCall(
        QString::fromLatin1(kPillService), QString::fromLatin1(kPillPath),
        QString::fromLatin1(kPillIface), method);
    m.setArguments(args);
    m_bus.asyncCall(m);
}

void PillClient::setOpen(bool open) {
    if (open && m_locked) return;
    if (m_open == open) return;
    m_open = open;
    if (open) refreshMedia();  // the position is read when it is about to be shown, never polled
    emit changed();
}

void PillClient::refreshMedia() {
    const QString id = m_media.value(u"id"_s).toString();
    if (!id.isEmpty()) call(u"RefreshMedia"_s, {id});
}

void PillClient::mediaControl(const QString &action) {
    const QString id = m_media.value(u"id"_s).toString();
    if (!id.isEmpty()) call(u"MediaControl"_s, {id, action});
}

void PillClient::seekMedia(double positionMs, double track) {
    const QString id = m_media.value(u"id"_s).toString();
    if (!id.isEmpty()) call(u"MediaSeek"_s, {id, qlonglong(positionMs), uint(track)});
}

void PillClient::openCard(quint32 notifyId, const QString &output) {
    if (notifyId == 0) return;
    if (m_openCardHandler) {
        m_openCardHandler(notifyId, output);
        return;
    }
    const QString run = qEnvironmentVariable("XDG_RUNTIME_DIR");
    const QString dir = run.isEmpty() ? QStringLiteral("/tmp/taos-shell-%1").arg(getuid())
                                      : run + QStringLiteral("/taos-shell");
    QLocalSocket s;
    s.connectToServer(dir + QStringLiteral("/toasts.sock"));
    if (!s.waitForConnected(500)) return;
    const QString cmd = output.isEmpty()
        ? QStringLiteral("open %1").arg(notifyId)
        : QStringLiteral("open %1 %2").arg(notifyId).arg(output);
    s.write(cmd.toUtf8());
    s.flush();
    s.waitForReadyRead(500);
}

void PillClient::dismiss(const QString &id) {
    if (!m_bus.isConnected() || id.isEmpty()) return;
    QDBusMessage m = QDBusMessage::createMethodCall(
        QString::fromLatin1(kPillService), QString::fromLatin1(kPillPath),
        QString::fromLatin1(kPillIface), QStringLiteral("Dismiss"));
    m.setArguments({id});
    m_bus.asyncCall(m);
}

void PillClient::copyCode(const QString &id) {
    if (!m_bus.isConnected() || id.isEmpty() || m_copying) return;
    m_copying = true;
    if (m_copyFailed) {
        m_copyFailed = false;
        emit changed();
    }
    QDBusMessage m = QDBusMessage::createMethodCall(
        QString::fromLatin1(kPillService), QString::fromLatin1(kPillPath),
        QString::fromLatin1(kPillIface), QStringLiteral("PeekCode"));
    m.setArguments({id});
    auto *watch = new QDBusPendingCallWatcher(m_bus.asyncCall(m), this);
    connect(watch, &QDBusPendingCallWatcher::finished, this, [this, id, watch] {
        watch->deleteLater();
        const QDBusPendingReply<QString> reply = *watch;
        const QString code = reply.isError() ? QString() : reply.value();
        if (code.isEmpty()) return copyDone(id, false);
        if (m_clipSet) m_clipSet(code);
        else copyToClipboard(code);
        // A compositor that refuses the selection cancels it a round trip later; ask after that.
        QTimer::singleShot(250, this, [this, id] {
            copyDone(id, m_clipHeld ? m_clipHeld() : QGuiApplication::clipboard()->ownsClipboard());
        });
    });
}

void PillClient::copyDone(const QString &id, bool held) {
    m_copying = false;
    if (held) return call(u"ConsumeCode"_s, {id});
    if (id != m_itemId) return;  // that code has left the pill
    m_copyFailed = true;
    emit changed();
}
