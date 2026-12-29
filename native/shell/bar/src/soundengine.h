// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QElapsedTimer>
#include <QHash>
#include <QObject>
#include <QTimer>
#include <QVariantList>
#include <functional>

#include "audiobackend.h"
#include "soundstore.h"

// Plays the system sounds: volume feedback, the notification alert and the other events. All the rules live here
// (which sound, how loud, when to stay quiet); the sound server only starts the sample it is given.
class SoundEngine : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString theme READ theme NOTIFY changed)
    Q_PROPERTY(QString alert READ alert NOTIFY changed)             // the alert sound in use (id)
    Q_PROPERTY(bool alertIsDefault READ alertIsDefault NOTIFY changed)  // true: the person never chose, the theme decides
    Q_PROPERTY(int alertVolume READ alertVolume NOTIFY changed)
    Q_PROPERTY(bool volumeFeedback READ volumeFeedback NOTIFY changed)
    Q_PROPERTY(bool allowOnLock READ allowOnLock NOTIFY changed)
    Q_PROPERTY(bool respectDnd READ respectDnd NOTIFY changed)
    Q_PROPERTY(QVariantList themes READ themes NOTIFY changed)      // [{id, name, comment, active}]
    Q_PROPERTY(QVariantList alerts READ alerts NOTIFY changed)      // [{id, name, kind, active}]
    Q_PROPERTY(QVariantList events READ events NOTIFY changed)      // [{id, title, enabled}]
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorChanged)
    Q_PROPERTY(bool decoderAvailable READ decoderAvailable CONSTANT)
public:
    SoundEngine(AudioBackend *backend, SoundSettings *settings, SoundCatalog *catalog, QObject *parent = nullptr);

    // Things only the session knows. Unset: assumed false (no Do Not Disturb and no lock screen is known to this process).
    void setProbes(std::function<bool()> dnd, std::function<bool()> locked) { m_dnd = std::move(dnd); m_locked = std::move(locked); }
    void setSettleMs(int ms) { m_settle.setInterval(ms); }
    static constexpr int kLeadInMs = 120;  // silence in front when the sink is asleep (Bluetooth, HDMI)

    QString theme() const { return m_s->theme(); }
    QString alert() const;
    bool alertIsDefault() const;
    int alertVolume() const { return m_s->alertVolume(); }
    bool volumeFeedback() const { return m_s->volumeFeedback(); }
    bool allowOnLock() const { return m_s->allowOnLock(); }
    bool respectDnd() const { return m_s->respectDnd(); }
    QVariantList themes() const;
    QVariantList alerts() const;
    QVariantList events() const;
    QString errorText() const { return m_error; }
    bool decoderAvailable() const;

    // The person changed the volume (key, wheel or slider). `percent` is the new level. Keys and the wheel (immediate)
    // play at once and cut the sound before; the slider plays once it stops moving.
    void volumeChangedByPerson(int percent, bool muted, bool immediate);
    // Why an event would be silent right now: "" means it would play. `justUnmuted`: the person's own change has just
    // left the output unmuted, which the server's state here may not show yet.
    QString blockedReason(const QString &event, bool justUnmuted = false) const;
    // Plays an event if the rules allow; returns the reason it did not ("" when started).
    Q_INVOKABLE QString playEvent(const QString &event);

    Q_INVOKABLE void preview(const QString &alertId);       // plays regardless of the rules, so a person can hear a choice
    Q_INVOKABLE void chooseAlert(const QString &alertId);    // keeps it and plays it
    Q_INVOKABLE void useThemeAlert();                         // forget the choice, the theme decides again
    Q_INVOKABLE void setTheme(const QString &id);
    Q_INVOKABLE void setAlertVolume(int percent);
    Q_INVOKABLE void setVolumeFeedback(bool on);
    Q_INVOKABLE void setEventEnabled(const QString &event, bool on);
    Q_INVOKABLE void setAllowOnLock(bool on);
    Q_INVOKABLE void setRespectDnd(bool on);
    Q_INVOKABLE bool importFile(const QString &path);       // false: see errorText
    Q_INVOKABLE void removeImported(const QString &id);
    Q_INVOKABLE void resetAll();
    Q_INVOKABLE void clearError() { setError({}); }

signals:
    void changed();
    void errorChanged();
    void played(const QString &what);  // an event or alert that was started

private:
    QString play(const QString &event, bool justUnmuted);
    QString soundPathFor(const QString &event) const;
    QString soundPathUncached(const QString &event) const;
    QString keyFor(const QString &path);
    bool start(const QString &path, int gain, bool cut);
    void settleTimeout();
    void onBackendState();
    void apply(const QString &err);
    void setError(const QString &t);

    AudioBackend *m_b;
    SoundSettings *m_s;
    SoundCatalog *m_c;
    std::function<bool()> m_dnd, m_locked;
    static constexpr int kFeedbackGapMs = 80;   // the least time between two volume sounds from the keys or the wheel
    void playFeedback();
    QTimer m_gap;
    QElapsedTimer m_lastFeedback;
    QTimer m_settle;
    int m_pendingPercent = 0;
    bool m_pendingMuted = false, m_pending = false;
    QHash<QString, QVector<qint16>> m_pcm;  // sample key -> samples (decoded once)
    mutable QHash<QString, QString> m_paths;  // event -> file, so a key press never has to look through folders
    QHash<QString, QString> m_keys;           // file -> sample key
    QString m_error;
    QStringList m_sinkNames;
    bool m_seeded = false;
};
