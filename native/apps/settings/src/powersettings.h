// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QStringList>

#include "filesettings.h"

namespace TaosSettings {

// ~/.config/taos/power.json, owned by the taos-power service (native/kwin/power): when the display turns off, when a
// password is needed, when the computer sleeps. Seen only through the file, like the dock; the service re-reads it at
// once, so nothing here needs to tell it. The same keys and limits as `taos-power set`.
//   displayOff, sleepAc, sleepBattery: minutes, 0 is never.
//   requirePassword: minutes after the display turns off; 0 is immediately, -1 is never.
class PowerSettings : public QObject {
    Q_OBJECT
    Q_PROPERTY(int displayOff READ displayOff NOTIFY changed)
    Q_PROPERTY(int requirePassword READ requirePassword NOTIFY changed)
    Q_PROPERTY(int sleepAc READ sleepAc NOTIFY changed)
    Q_PROPERTY(int sleepBattery READ sleepBattery NOTIFY changed)
    Q_PROPERTY(bool keepOnMedia READ keepOnMedia NOTIFY changed)
    Q_PROPERTY(bool dimBeforeOff READ dimBeforeOff NOTIFY changed)
    Q_PROPERTY(bool hasBattery READ hasBattery CONSTANT)
    Q_PROPERTY(bool serviceRunning READ serviceRunning NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
public:
    static QString defaultPath();   // $TAOS_POWER_CONFIG, else $XDG_CONFIG_HOME/taos/power.json
    static constexpr int kMaxMinutes = 1440;
    explicit PowerSettings(const QString &path = defaultPath(), bool watch = true,
                           const QString &supplyRoot = QStringLiteral("/sys/class/power_supply"),
                           const QStringList &lockCommand = {QStringLiteral("loginctl"), QStringLiteral("lock-session")},
                           QObject *parent = nullptr);
    int displayOff() const;
    int requirePassword() const;
    int sleepAc() const;
    int sleepBattery() const;
    bool keepOnMedia() const;
    bool dimBeforeOff() const;
    bool hasBattery() const { return m_hasBattery; }
    bool serviceRunning() const;
    QString errorText() const { return m_file.lastError(); }
    // key: display_off, require_password, sleep_ac, sleep_battery (int), keep_on_media, dim_before_off (bool).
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
    JsonFile m_file;
    bool m_hasBattery = false;
    QStringList m_lockCommand;
};

} // namespace TaosSettings
