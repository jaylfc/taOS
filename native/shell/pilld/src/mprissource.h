// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusMessage>
#include <QObject>
#include <QString>
#include <QVariantMap>
#include <functional>
#include <map>

namespace Taos::Pilld {
class PillStore;

constexpr int kMaxPlayers = 16;

// Follows every MPRIS player on the session bus and keeps one pill item per player that is playing or paused.
// Every call to a player is asynchronous (a hung player never stalls questions or the lock screen), position is
// never polled, and the store is only touched when something shown actually changed.
class MprisSource : public QObject {
    Q_OBJECT
public:
    explicit MprisSource(PillStore *store, QObject *parent = nullptr);
    void start(const QDBusConnection &bus);

    // action: "playpause", "next" or "previous". The player is found by our own item id, never by a bus name a
    // caller supplies, and the capability is checked again here.
    bool control(const QString &itemId, const QString &action);
    // `track` is the number the item showed when the position was picked: a later track is left alone.
    bool seek(const QString &itemId, qint64 positionMs, quint32 track);
    // Re-reads the position (and the rest) once, for a face that is about to show a seek bar.
    bool refresh(const QString &itemId);

private Q_SLOTS:
    void onNameOwnerChanged(const QString &name, const QString &oldOwner, const QString &newOwner);
    void onPropertiesChanged(const QDBusMessage &msg);
    void onSeeked(const QDBusMessage &msg);

private:
    struct Player {
        QString owner;
        QString itemId;
        QVariantMap props;  // org.mpris.MediaPlayer2.Player
        QString identity;
        QString desktopEntry;
        qint64 positionMs = 0;
        qint64 positionAtMs = 0;
        QString trackKey;  // what `track` was numbered for
        quint32 track = 0;
        bool ready = false;
    };
    void add(const QString &name, const QString &owner);
    void drop(const QString &name);
    void fetch(const QString &name, const QString &iface);
    void publish(const QString &name);
    void send(const Player &p, const QString &method, const QVariantList &args = {});
    Player *byItem(const QString &itemId, QString *name = nullptr);

    PillStore *m_store;
    QDBusConnection m_bus{QString()};
    std::map<QString, Player> m_players;  // by well-known name
    quint64 m_next = 0;
    quint32 m_tracks = 0;
};

}  // namespace Taos::Pilld
