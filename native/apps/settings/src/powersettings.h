// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonValue>
#include <QObject>
#include <QStringList>

#include "filesettings.h"

namespace TaosSettings {

// ~/.config/taos/power.json, owned by the taos-power service (native/kwin/power): when the display turns off, when a
// password is needed, when the computer sleeps. Seen only through the file, like the dock; the service re-reads it at
// once, so nothing here needs to tell it. The same keys and limits as `taos-power set`.
//   displayOff, sleepAc, sleepBattery: minutes, 0 is never.
//   saverStart: minutes before the screensaver starts, 0 is no screensaver.
//   requirePassword: minutes after the screensaver starts or the display turns off, whichever is first; 0 is
//   immediately, -1 is never.
// displayOff and requirePassword are what the service uses: with a screensaver on, a key that is not in the file
// reads as 0 (never) and 5.
class PowerSettings : public QObject {
    Q_OBJECT
    Q_PROPERTY(int displayOff READ displayOff NOTIFY changed)
    Q_PROPERTY(int requirePassword READ requirePassword NOTIFY changed)
    Q_PROPERTY(int saverStart READ saverStart NOTIFY changed)
    Q_PROPERTY(int sleepAc READ sleepAc NOTIFY changed)
    Q_PROPERTY(int sleepBattery READ sleepBattery NOTIFY changed)
    Q_PROPERTY(bool keepOnMedia READ keepOnMedia NOTIFY changed)
    Q_PROPERTY(bool dimBeforeOff READ dimBeforeOff NOTIFY changed)
    Q_PROPERTY(bool oled READ oled NOTIFY changed)
    // Which orbs with beams the screensaver draws: beamCpu is "one", "cores" or "off".
    Q_PROPERTY(QString beamCpu READ beamCpu NOTIFY changed)
    Q_PROPERTY(bool beamGpu READ beamGpu NOTIFY changed)
    Q_PROPERTY(bool beamRam READ beamRam NOTIFY changed)
    Q_PROPERTY(bool beamDisk READ beamDisk NOTIFY changed)
    Q_PROPERTY(bool beamNet READ beamNet NOTIFY changed)
    Q_PROPERTY(bool beamCore READ beamCore NOTIFY changed)
    Q_PROPERTY(bool hasBattery READ hasBattery CONSTANT)
    Q_PROPERTY(bool serviceRunning READ serviceRunning NOTIFY changed)
    Q_PROPERTY(QString displayNote READ displayNote NOTIFY changed)
    Q_PROPERTY(QString lockNote READ lockNote NOTIFY changed)
    Q_PROPERTY(QString saverNote READ saverNote NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
public:
    static QString defaultPath();   // $TAOS_POWER_CONFIG, else $XDG_CONFIG_HOME/taos/power.json
    static constexpr int kMaxMinutes = 1440;
    static constexpr int kSaverFallback = 10;   // a saver_start that cannot be understood, as `taos-power` reads it
    static constexpr int kRules = 3;            // settings.RULES: the service that keeps the lock time, with these defaults
    explicit PowerSettings(const QString &path = defaultPath(), bool watch = true,
                           const QString &supplyRoot = QStringLiteral("/sys/class/power_supply"),
                           const QStringList &lockCommand = {QStringLiteral("loginctl"), QStringLiteral("lock-session")},
                           QObject *parent = nullptr);
    int displayOff() const;
    int requirePassword() const;
    int saverStart() const;
    int sleepAc() const;
    int sleepBattery() const;
    bool keepOnMedia() const;
    bool dimBeforeOff() const;
    bool oled() const;
    QString beamCpu() const;
    bool beamGpu() const;
    bool beamRam() const;
    bool beamDisk() const;
    bool beamNet() const;
    bool beamCore() const;
    bool hasBattery() const { return m_hasBattery; }
    bool serviceRunning() const;
    // The page's footnotes. They promise a screensaver lock only when the running service counts one.
    QString displayNote() const;
    QString lockNote() const;
    QString saverNote() const;
    QString errorText() const { return m_file.lastError(); }
    // key: display_off, require_password, saver_start, sleep_ac, sleep_battery (int), keep_on_media, dim_before_off, oled,
    // beam_gpu, beam_ram, beam_disk, beam_net, beam_core (bool), beam_cpu ("one", "cores", "off").
    // False for a bad key or an out of range value (nothing is written), or a write error.
    Q_INVOKABLE bool set(const QString &key, const QVariant &value);
    Q_INVOKABLE void lockNow();
    // Look at the service again (the page calls this when it opens).
    Q_INVOKABLE void refresh() { emit changed(); }
signals:
    void changed();
private:
    int intKey(const QString &key, int def, int lo) const;
    bool boolKey(const QString &key, bool def) const;
    int waitKey(const QString &key, int def, int withSaver, int lo) const;
    bool save(const QString &key, const QJsonValue &value);
    // state.py's screensaver_lock(), and Counted when there is no screensaver at all.
    enum class SaverLock { Counted, NotConnected, SignIn };
    SaverLock saverLock() const;
    JsonFile m_file;
    bool m_hasBattery = false;
    QStringList m_lockCommand;
};

} // namespace TaosSettings
