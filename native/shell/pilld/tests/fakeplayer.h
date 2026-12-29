// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusMetaType>
#include <QDBusObjectPath>
#include <QDBusVirtualObject>
#include <QStringList>
#include <QVariantMap>

// A scripted MPRIS player on its own private-bus connection. full() offers everything a player can,
// lacking() cannot skip, seek or report a length. calls records every control method received.
class FakePlayer : public QDBusVirtualObject {
public:
    FakePlayer(const QString &address, const QString &suffix)
        : m_connName(QStringLiteral("player-") + suffix),
          m_bus(QDBusConnection::connectToBus(address, m_connName)),
          m_name(QStringLiteral("org.mpris.MediaPlayer2.") + suffix) {
        identity = suffix;
    }
    ~FakePlayer() override { quit(); }

    static FakePlayer *full(const QString &address, const QString &suffix) {
        auto *p = new FakePlayer(address, suffix);
        p->title = QStringLiteral("Low Tide");
        p->artist = QStringLiteral("Harbour Lights");
        p->lengthUs = 200000000;
        return p;
    }
    static FakePlayer *lacking(const QString &address, const QString &suffix) {
        FakePlayer *p = full(address, suffix);
        p->title = QStringLiteral("Night Radio");
        p->canNext = p->canPrevious = p->canSeek = false;
        p->lengthUs = 0;
        return p;
    }

    bool appear() {
        return m_bus.registerVirtualObject(QStringLiteral("/org/mpris/MediaPlayer2"), this)
            && m_bus.registerService(m_name);
    }
    // The process ends: its connection drops and the bus releases the name.
    void quit() {
        if (!m_bus.isConnected()) return;
        m_bus = QDBusConnection(QString());
        QDBusConnection::disconnectFromBus(m_connName);
    }

    QVariantMap playerProps() const {
        QVariantMap meta{{QStringLiteral("mpris:trackid"), QVariant::fromValue(QDBusObjectPath(trackId))},
                         {QStringLiteral("xesam:title"), title},
                         {QStringLiteral("xesam:artist"), QStringList{artist}},
                         {QStringLiteral("mpris:artUrl"), artUrl}};
        if (lengthUs > 0) meta.insert(QStringLiteral("mpris:length"), lengthUs);
        return {{QStringLiteral("PlaybackStatus"), status}, {QStringLiteral("Metadata"), meta},
                {QStringLiteral("Position"), positionUs}, {QStringLiteral("CanControl"), canControl},
                {QStringLiteral("CanPlay"), true}, {QStringLiteral("CanPause"), true},
                {QStringLiteral("CanGoNext"), canNext}, {QStringLiteral("CanGoPrevious"), canPrevious},
                {QStringLiteral("CanSeek"), canSeek}};
    }
    void changed() {
        QVariantMap props = playerProps();
        props.remove(QStringLiteral("Position"));  // MPRIS never announces Position this way
        QDBusMessage s = QDBusMessage::createSignal(QStringLiteral("/org/mpris/MediaPlayer2"),
            QStringLiteral("org.freedesktop.DBus.Properties"), QStringLiteral("PropertiesChanged"));
        s.setArguments({QStringLiteral("org.mpris.MediaPlayer2.Player"), props, QStringList()});
        m_bus.send(s);
    }
    void setStatus(const QString &s) { status = s; changed(); }

    QString introspect(const QString &) const override { return QString(); }
    bool handleMessage(const QDBusMessage &m, const QDBusConnection &c) override {
        const QString member = m.member();
        if (member == QLatin1String("GetAll")) {
            const QString iface = m.arguments().value(0).toString();
            const QVariantMap map = iface == QLatin1String("org.mpris.MediaPlayer2.Player")
                ? playerProps()
                : QVariantMap{{QStringLiteral("Identity"), identity},
                              {QStringLiteral("DesktopEntry"), desktopEntry}};
            return c.send(m.createReply(QVariant::fromValue(map)));
        }
        if (member == QLatin1String("Get"))
            return c.send(m.createReply(QVariant::fromValue(
                QDBusVariant(playerProps().value(m.arguments().value(1).toString())))));
        if (m.interface() != QLatin1String("org.mpris.MediaPlayer2.Player")) return false;
        QString call = member;
        if (member == QLatin1String("SetPosition"))
            call += QLatin1Char(' ') + QString::number(m.arguments().value(1).toLongLong());
        calls << call;
        if (member == QLatin1String("PlayPause"))
            status = status == QLatin1String("Playing") ? QStringLiteral("Paused") : QStringLiteral("Playing");
        c.send(m.createReply());
        if (member == QLatin1String("SetPosition")) {  // as the spec asks: say where it jumped to
            positionUs = m.arguments().value(1).toLongLong();
            QDBusMessage seeked = QDBusMessage::createSignal(QStringLiteral("/org/mpris/MediaPlayer2"),
                QStringLiteral("org.mpris.MediaPlayer2.Player"), QStringLiteral("Seeked"));
            seeked.setArguments({positionUs});
            m_bus.send(seeked);
        }
        if (member == QLatin1String("PlayPause")) changed();
        return true;
    }

    QString identity, desktopEntry, title, artist, artUrl;
    QString status = QStringLiteral("Playing");
    QString trackId = QStringLiteral("/track/1");
    qlonglong lengthUs = 0, positionUs = 78000000;
    bool canControl = true, canNext = true, canPrevious = true, canSeek = true;
    QStringList calls;

private:
    QString m_connName;
    QDBusConnection m_bus;
    QString m_name;
};
