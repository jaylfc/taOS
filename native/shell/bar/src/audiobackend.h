// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QVector>

#include "audiotypes.h"

// What the audio controller needs from a sound server. PulseBackend is the
// real one (libpulse, which PipeWire serves through pipewire-pulse); the tests
// also use a recording fake.
class AudioBackend : public QObject {
    Q_OBJECT
public:
    using QObject::QObject;
    virtual const AudioState &state() const = 0;
    // Make `name` the default and move the streams that are already playing (or recording) to it.
    virtual void setDefault(bool sink, const QString &name) = 0;
    virtual void setVolume(bool sink, quint32 index, int percent) = 0;
    virtual void setMute(bool sink, quint32 index, bool mute) = 0;
    virtual void setPort(bool sink, quint32 index, const QString &port) = 0;
    virtual void setCardProfile(quint32 card, const QString &profile) = 0;
    // Play a short sound once on a sink. `key` names the sound (the backend may keep it ready for next time),
    // `percent` is its own gain (0..100) on top of the sink's volume, `cutPrevious` stops the sound this call played
    // before. Returns true when the sound was started or queued behind its upload, false when nothing could be started.
    // A sound with no sink plays on the default one.
    virtual bool playSample(const QString &key, const QVector<qint16> &pcm48k, quint32 sinkIndex, int percent, bool cutPrevious) {
        Q_UNUSED(key) Q_UNUSED(pcm48k) Q_UNUSED(sinkIndex) Q_UNUSED(percent) Q_UNUSED(cutPrevious)
        return false;
    }
    // Get a sound ready on the server before it is needed (so the first play has nothing left to do).
    virtual void prepareSample(const QString &key, const QVector<qint16> &pcm48k) { Q_UNUSED(key) Q_UNUSED(pcm48k) }
    // Live input level, only while asked for (the menu is open).
    virtual void startMeter(const QString &sourceName) = 0;
    virtual void stopMeter() = 0;
signals:
    void stateChanged();
    void failed(const QString &what);  // something the person asked for did not work
    void meterLevel(double level);     // 0..1
};
