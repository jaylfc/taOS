// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QObject>
#include <QStringList>

// Pauses the media players that are playing (MPRIS on the session bus) and later resumes exactly
// those, no others. Asynchronous.
class MediaPauser : public QObject {
    Q_OBJECT
public:
    explicit MediaPauser(const QDBusConnection &bus, QObject *parent = nullptr);
    void pausePlaying();
    void resumePaused();
    // Never resume them: the AirPods went back in the case, or away.
    void forget() { m_paused.clear(); }
    QStringList paused() const { return m_paused; }
private:
    QDBusConnection m_bus;
    QStringList m_paused;
};
