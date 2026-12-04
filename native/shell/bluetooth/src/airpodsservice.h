// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusContext>
#include <QObject>
#include <QTimer>
#include <QVariantMap>
#include <functional>
#include <memory>

#include "aapsession.h"
#include "airpodsbus.h"

class AudioBackend;
class BluezClient;
class MediaPauser;

// The AirPods engine: the one process that holds the AAP link. It watches BlueZ for a connected
// pair of AirPods, runs the AAP session with it and offers the state and the settings on the
// session bus (org.taos.AirPods). The bar, Settings and the taos-airpods command are its faces.
//
//   GetState() -> a{sv}                 everything below, in one map
//   SetNoiseMode(s)                     off | anc | transparency | adaptive
//   SetConversationalAwareness(b)
//   SetAutoPause(b)                     pause media when a pod comes out (kept in a settings file)
//   Rename(s)                           on the AirPods and in BlueZ
//   signal StateChanged(a{sv})
class AirPodsService : public QObject, protected QDBusContext {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.taos.AirPods1")
public:
    using TransportFactory = std::function<AapTransport *()>;
    struct Options {
        QDBusConnection system{QStringLiteral("none")};   // BlueZ
        QDBusConnection session{QStringLiteral("none")};  // the API, and media players
        TransportFactory transport;                       // null: L2CAP
        QString settingsPath;                             // empty: $XDG_CONFIG_HOME/taos/airpods.conf
        AapSession::Timeouts timeouts;
        int retryMs = 3000, retries = 3;                  // the wait doubles after each failed try
        // The sound server: media is paused only while the AirPods are the sound output. Borrowed;
        // null: the engine connects to the person's sound server itself.
        AudioBackend *audio = nullptr;
    };
    explicit AirPodsService(const Options &o, QObject *parent = nullptr);
    ~AirPodsService() override;
    // Takes the bus name and exports the object. False when another copy already runs.
    bool start(QString *error = nullptr);
    QVariantMap state() const;

public slots:
    Q_SCRIPTABLE QVariantMap GetState();
    Q_SCRIPTABLE void SetNoiseMode(const QString &mode);
    Q_SCRIPTABLE void SetConversationalAwareness(bool on);
    Q_SCRIPTABLE void SetAutoPause(bool on);
    Q_SCRIPTABLE void Rename(const QString &name);
    Q_SCRIPTABLE void Retry();  // try the AirPods link again after it gave up

signals:
    Q_SCRIPTABLE void StateChanged(const QVariantMap &state);

private:
    void scan();
    void startSession(const QString &path, const QString &address);
    void endSession();
    void publish();
    void onEar(Aap::EarState before, Aap::EarState now);
    bool refuse(const QString &name, const QString &text);

    Options m_o;
    std::unique_ptr<BluezClient> m_bluez;
    std::unique_ptr<AapSession> m_session;
    std::unique_ptr<MediaPauser> m_media;
    std::unique_ptr<AudioBackend> m_ownAudio;
    AudioBackend *m_audio = nullptr;
    bool airPodsAreOutput() const;
    QString m_device, m_address, m_bluezName;
    int m_attempts = 0;
    bool m_autoPause = false, m_registered = false;
    QTimer m_retry, m_publish;
    QVariantMap m_last;
};
