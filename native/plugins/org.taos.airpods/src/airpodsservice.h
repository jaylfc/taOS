// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusContext>
#include <QDBusVariant>
#include <QObject>
#include <QTimer>
#include <QVariantMap>
#include <functional>
#include <memory>

#include "aapsession.h"
#include "pluginmanifest.h"

class AudioBackend;
class BluezClient;
class MediaPauser;

// The AirPods plugin's engine: the one process that holds the AAP link. It watches BlueZ for a connected,
// paired device its manifest's matcher takes (the AirPods service UUID), runs the AAP session with it and
// offers the state and the settings over the taOS plugin engine contract (org.taos.Plugin1 at
// /org/taos/Plugin, on the bus name the plugin host gives it). The sound menu, Settings, taos-plugins and
// taos-airpods are its faces.
//
//   GetState() -> a{sv}
//   Invoke(s action, v value)    setMode (s) | setConversation (b) | setAutoPause (b) | rename (s) | retry
//   signal StateChanged(a{sv})
class AirPodsService : public QObject, protected QDBusContext {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.taos.Plugin1")
public:
    using TransportFactory = std::function<AapTransport *()>;
    struct Options {
        QDBusConnection system{QStringLiteral("none")};   // BlueZ
        QDBusConnection session{QStringLiteral("none")};  // the contract, and media players
        QString busName;                                  // empty: $TAOS_PLUGIN_BUS_NAME, else org.taos.plugin.org.taos.airpods
        DeviceMatcher matcher;                            // empty: the manifest's, else the AirPods service UUID
        TransportFactory transport;                       // null: L2CAP
        QString settingsPath;                             // empty: $TAOS_PLUGIN_DATA/airpods.conf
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
    QString busName() const { return m_o.busName; }
    // The matcher in the manifest next to this engine (TAOS_PLUGIN_DIR), the same one the faces use.
    static DeviceMatcher manifestMatcher();

public slots:
    Q_SCRIPTABLE QVariantMap GetState();
    Q_SCRIPTABLE void Invoke(const QString &action, const QDBusVariant &value);

signals:
    Q_SCRIPTABLE void StateChanged(const QVariantMap &state);

private:
    void setNoiseMode(const QString &mode);
    void setConversation(bool on);
    void setAutoPause(bool on);
    void rename(const QString &name);
    void retry();
    void scan();
    void startSession(const QString &path, const QString &address);
    void endSession();
    void publish();
    void onEar(Aap::EarState before, Aap::EarState now);
    bool refuse(const QString &name, const QString &text);
    bool airPodsAreOutput() const;

    Options m_o;
    std::unique_ptr<BluezClient> m_bluez;
    std::unique_ptr<AapSession> m_session;
    std::unique_ptr<MediaPauser> m_media;
    std::unique_ptr<AudioBackend> m_ownAudio;
    AudioBackend *m_audio = nullptr;
    QString m_device, m_address, m_bluezName;
    int m_attempts = 0;
    bool m_autoPause = false, m_registered = false;
    QTimer m_retry, m_publish;
    QVariantMap m_last;
};
