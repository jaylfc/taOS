// SPDX-License-Identifier: AGPL-3.0-or-later
#include "mediapauser.h"

#include <QDBusConnectionInterface>
#include <QDBusVariant>

#include "dbusutil.h"

namespace {
const QString kPath = QStringLiteral("/org/mpris/MediaPlayer2");
const QString kPlayer = QStringLiteral("org.mpris.MediaPlayer2.Player");
const QString kPrefix = QStringLiteral("org.mpris.MediaPlayer2.");
}  // namespace

MediaPauser::MediaPauser(const QDBusConnection &bus, QObject *parent) : QObject(parent), m_bus(bus) {}

void MediaPauser::pausePlaying() {
    dbusutil::call(m_bus, QStringLiteral("org.freedesktop.DBus"), QStringLiteral("/org/freedesktop/DBus"),
                   QStringLiteral("org.freedesktop.DBus"), QStringLiteral("ListNames"), {}, this, [this](const QDBusMessage &r) {
        if (dbusutil::isError(r)) return;
        for (const QString &name : r.arguments().value(0).toStringList()) {
            if (!name.startsWith(kPrefix)) continue;
            dbusutil::call(m_bus, name, kPath, QStringLiteral("org.freedesktop.DBus.Properties"), QStringLiteral("Get"),
                           {kPlayer, QStringLiteral("PlaybackStatus")}, this, [this, name](const QDBusMessage &s) {
                if (dbusutil::isError(s)) return;
                if (dbusutil::unwrap(s.arguments().value(0)).toString() != QLatin1String("Playing")) return;
                // Noted before the answer: a pod put back at once still resumes this player.
                if (!m_paused.contains(name)) m_paused << name;
                dbusutil::call(m_bus, name, kPath, kPlayer, QStringLiteral("Pause"), {}, this, [this, name](const QDBusMessage &p) {
                    if (dbusutil::isError(p)) m_paused.removeAll(name);
                });
            });
        }
    });
}

void MediaPauser::resumePaused() {
    const QStringList names = m_paused;
    m_paused.clear();
    for (const QString &name : names) dbusutil::call(m_bus, name, kPath, kPlayer, QStringLiteral("Play"), {}, this);
}
