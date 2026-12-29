// SPDX-License-Identifier: AGPL-3.0-or-later
#include "mprissource.h"

#include <QDBusArgument>
#include <QDBusObjectPath>
#include <QDBusPendingCall>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDBusVariant>
#include <QDateTime>

#include "pillstore.h"

using namespace Qt::StringLiterals;

namespace Taos::Pilld {

namespace {
constexpr auto kPrefix = "org.mpris.MediaPlayer2.";
constexpr auto kPath = "/org/mpris/MediaPlayer2";
constexpr auto kRootIface = "org.mpris.MediaPlayer2";
constexpr auto kPlayerIface = "org.mpris.MediaPlayer2.Player";
constexpr auto kProps = "org.freedesktop.DBus.Properties";
constexpr int kMaxText = 300;

// Untrusted player text: one line, bounded.
QString line(const QVariant &v) { return v.toString().simplified().left(kMaxText); }

QVariantMap asMap(const QVariant &v) {
    return v.metaType() == QMetaType::fromType<QDBusArgument>() ? qdbus_cast<QVariantMap>(v.value<QDBusArgument>())
                                                                : v.toMap();
}
QStringList asList(const QVariant &v) {
    if (v.metaType() == QMetaType::fromType<QDBusArgument>()) return qdbus_cast<QStringList>(v.value<QDBusArgument>());
    return v.toStringList();
}
// A theme/desktop id and nothing else: it ends up in an image provider URL.
QString safeIconId(const QString &raw) {
    if (raw.isEmpty() || raw.size() > 128) return {};
    for (const QChar c : raw)
        if (!(c.unicode() < 128 && (c.isLetterOrNumber() || c == u'.' || c == u'-' || c == u'_'))) return {};
    return raw;
}
}  // namespace

MprisSource::MprisSource(PillStore *store, QObject *parent) : QObject(parent), m_store(store) {}

void MprisSource::start(const QDBusConnection &bus) {
    m_bus = bus;
    if (!m_bus.isConnected()) return;
    m_bus.connect(u"org.freedesktop.DBus"_s, u"/org/freedesktop/DBus"_s, u"org.freedesktop.DBus"_s,
                  u"NameOwnerChanged"_s, this, SLOT(onNameOwnerChanged(QString,QString,QString)));
    m_bus.connect(QString(), QLatin1String(kPath), QLatin1String(kProps), u"PropertiesChanged"_s,
                  this, SLOT(onPropertiesChanged(QDBusMessage)));
    m_bus.connect(QString(), QLatin1String(kPath), QLatin1String(kPlayerIface), u"Seeked"_s,
                  this, SLOT(onSeeked(QDBusMessage)));

    QDBusMessage list = QDBusMessage::createMethodCall(u"org.freedesktop.DBus"_s, u"/org/freedesktop/DBus"_s,
                                                       u"org.freedesktop.DBus"_s, u"ListNames"_s);
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(list), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this](QDBusPendingCallWatcher *call) {
        call->deleteLater();
        const QDBusPendingReply<QStringList> reply = *call;
        if (reply.isError()) return;
        for (const QString &name : reply.value()) {
            if (!name.startsWith(QLatin1String(kPrefix))) continue;
            QDBusMessage who = QDBusMessage::createMethodCall(u"org.freedesktop.DBus"_s, u"/org/freedesktop/DBus"_s,
                                                              u"org.freedesktop.DBus"_s, u"GetNameOwner"_s);
            who.setArguments({name});
            auto *ow = new QDBusPendingCallWatcher(m_bus.asyncCall(who), this);
            connect(ow, &QDBusPendingCallWatcher::finished, this, [this, name](QDBusPendingCallWatcher *c) {
                c->deleteLater();
                const QDBusPendingReply<QString> owner = *c;
                if (!owner.isError() && m_players.count(name) == 0) add(name, owner.value());
            });
        }
    });
}

void MprisSource::onNameOwnerChanged(const QString &name, const QString &, const QString &newOwner) {
    if (!name.startsWith(QLatin1String(kPrefix))) return;
    drop(name);
    if (!newOwner.isEmpty()) add(name, newOwner);
}

void MprisSource::add(const QString &name, const QString &owner) {
    if (m_players.size() >= kMaxPlayers) return;
    Player p;
    p.owner = owner;
    p.itemId = u"player:%1"_s.arg(++m_next);  // opaque: a bus name would name the app on a locked screen
    m_players.insert_or_assign(name, p);
    fetch(name, QLatin1String(kRootIface));
    fetch(name, QLatin1String(kPlayerIface));
}

void MprisSource::drop(const QString &name) {
    const auto it = m_players.find(name);
    if (it == m_players.end()) return;
    const QString id = it->second.itemId;
    m_players.erase(it);
    m_store->remove(id);
}

void MprisSource::fetch(const QString &name, const QString &iface) {
    const auto it = m_players.find(name);
    if (it == m_players.end()) return;
    const QString id = it->second.itemId;
    QDBusMessage get = QDBusMessage::createMethodCall(it->second.owner, QLatin1String(kPath),
                                                      QLatin1String(kProps), u"GetAll"_s);
    get.setArguments({iface});
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(get), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, name, id, iface](QDBusPendingCallWatcher *call) {
        call->deleteLater();
        const QDBusPendingReply<QVariantMap> reply = *call;
        const auto found = m_players.find(name);
        // A late reply for a player that has gone (or been replaced) is dropped.
        if (reply.isError() || found == m_players.end() || found->second.itemId != id) return;
        Player &p = found->second;
        const QVariantMap map = reply.value();
        if (iface == QLatin1String(kRootIface)) {
            p.identity = line(map.value(u"Identity"_s));
            p.desktopEntry = safeIconId(map.value(u"DesktopEntry"_s).toString());
        } else {
            p.props = map;
            p.positionMs = qMax<qint64>(0, map.value(u"Position"_s).toLongLong() / 1000);
            p.positionAtMs = QDateTime::currentMSecsSinceEpoch();
            p.ready = true;
        }
        publish(name);
    });
}

void MprisSource::onPropertiesChanged(const QDBusMessage &msg) {
    if (msg.arguments().value(0).toString() != QLatin1String(kPlayerIface)) return;
    for (const auto &[name, p] : m_players) {
        // One GetAll rather than merging: it also covers invalidated properties and re-reads Position.
        if (p.owner == msg.service()) fetch(name, QLatin1String(kPlayerIface));
    }
}

void MprisSource::onSeeked(const QDBusMessage &msg) {
    for (auto &[name, p] : m_players) {
        if (p.owner != msg.service() || !p.ready) continue;
        p.positionMs = qMax<qint64>(0, msg.arguments().value(0).toLongLong() / 1000);
        p.positionAtMs = QDateTime::currentMSecsSinceEpoch();
        publish(name);
    }
}

void MprisSource::publish(const QString &name) {
    const auto it = m_players.find(name);
    if (it == m_players.end() || !it->second.ready) return;
    Player &p = it->second;
    const QString status = p.props.value(u"PlaybackStatus"_s).toString();
    if (status != u"Playing"_s && status != u"Paused"_s) {
        m_store->remove(p.itemId);
        return;
    }
    const QVariantMap meta = asMap(p.props.value(u"Metadata"_s));
    PillItem item;
    item.id = p.itemId;
    item.kind = PillKind::Media;
    item.appName = p.identity;
    item.icon = p.desktopEntry;
    item.title = line(meta.value(u"xesam:title"_s));
    if (item.title.isEmpty()) item.title = p.identity;
    item.artist = asList(meta.value(u"xesam:artist"_s)).join(u", "_s).simplified().left(kMaxText);
    item.artUrl = sanitizeArtUrl(meta.value(u"mpris:artUrl"_s).toString());
    item.playing = status == u"Playing"_s;
    item.canControl = p.props.value(u"CanControl"_s).toBool();
    item.canPlayPause = item.canControl
        && p.props.value(item.playing ? u"CanPause"_s : u"CanPlay"_s).toBool();
    item.canNext = item.canControl && p.props.value(u"CanGoNext"_s).toBool();
    item.canPrevious = item.canControl && p.props.value(u"CanGoPrevious"_s).toBool();
    item.lengthMs = qMax<qint64>(0, meta.value(u"mpris:length"_s).toLongLong() / 1000);
    const QVariant track = meta.value(u"mpris:trackid"_s);
    item.trackId = track.metaType() == QMetaType::fromType<QDBusObjectPath>()
                       ? track.value<QDBusObjectPath>().path() : track.toString();
    // Some players keep one track id for everything they play, so the title and the length count too.
    const QString key = item.trackId + u'\n' + item.title + u'\n' + QString::number(item.lengthMs);
    if (key != p.trackKey) {
        p.trackKey = key;
        p.track = ++m_tracks;
    }
    item.track = p.track;
    item.canSeek = item.canControl && p.props.value(u"CanSeek"_s).toBool() && item.lengthMs > 0
                   && item.trackId.startsWith(u'/');
    item.positionMs = item.lengthMs > 0 ? qMin(p.positionMs, item.lengthMs) : p.positionMs;
    item.positionAtMs = p.positionAtMs;
    // A re-read that agrees with what faces already count on from is not news.
    const PillItem old = m_store->item(p.itemId);
    if (!old.id.isEmpty() && old.playing == item.playing && old.track == item.track) {
        const qint64 expected = old.positionMs + (old.playing ? item.positionAtMs - old.positionAtMs : 0);
        if (qAbs(expected - item.positionMs) < 1500) {
            item.positionMs = old.positionMs;
            item.positionAtMs = old.positionAtMs;
        }
    }
    m_store->update(std::move(item));
}

MprisSource::Player *MprisSource::byItem(const QString &itemId, QString *name) {
    for (auto &[n, p] : m_players) {
        if (p.itemId != itemId) continue;
        if (name) *name = n;
        return &p;
    }
    return nullptr;
}

void MprisSource::send(const Player &p, const QString &method, const QVariantList &args) {
    QDBusMessage m = QDBusMessage::createMethodCall(p.owner, QLatin1String(kPath),
                                                    QLatin1String(kPlayerIface), method);
    m.setArguments(args);
    m_bus.asyncCall(m);
}

bool MprisSource::control(const QString &itemId, const QString &action) {
    const Player *p = byItem(itemId);
    const PillItem item = m_store->item(itemId);
    if (!p || item.id.isEmpty()) return false;
    if (action == u"playpause"_s && item.canPlayPause) send(*p, u"PlayPause"_s);
    else if (action == u"next"_s && item.canNext) send(*p, u"Next"_s);
    else if (action == u"previous"_s && item.canPrevious) send(*p, u"Previous"_s);
    else return false;
    return true;
}

bool MprisSource::seek(const QString &itemId, qint64 positionMs, quint32 track) {
    const Player *p = byItem(itemId);
    const PillItem item = m_store->item(itemId);
    if (!p || !item.canSeek || item.track != track) return false;
    const qint64 to = qBound<qint64>(0, positionMs, item.lengthMs);
    send(*p, u"SetPosition"_s, {QVariant::fromValue(QDBusObjectPath(item.trackId)), qlonglong(to * 1000)});
    return true;
}

bool MprisSource::refresh(const QString &itemId) {
    QString name;
    if (!byItem(itemId, &name)) return false;
    fetch(name, QLatin1String(kPlayerIface));
    return true;
}

}  // namespace Taos::Pilld
