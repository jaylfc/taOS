// SPDX-License-Identifier: AGPL-3.0-or-later
#include "powersettings.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QProcess>
#include <QStandardPaths>

using namespace Qt::StringLiterals;

namespace TaosSettings {

QString PowerSettings::defaultPath()
{
    if (qEnvironmentVariableIsSet("TAOS_POWER_CONFIG"))
        return qEnvironmentVariable("TAOS_POWER_CONFIG");
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + u"/taos/power.json"_s;
}

static QString readLine(const QString &path)
{
    QFile f(path);
    return f.open(QIODevice::ReadOnly) ? QString::fromUtf8(f.readAll()).trimmed() : QString();
}

PowerSettings::PowerSettings(const QString &path, bool watch, const QString &supplyRoot, const QStringList &lockCommand, QObject *parent)
    : QObject(parent), m_file(path, watch), m_lockCommand(lockCommand)
{
    connect(&m_file, &JsonFile::changed, this, &PowerSettings::changed);
    for (const QString &name : QDir(supplyRoot).entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
        const QString dir = supplyRoot + u'/' + name;
        if (readLine(dir + u"/type"_s) == u"Battery" && readLine(dir + u"/scope"_s) != u"Device")
            m_hasBattery = true;
    }
}

// A wrong type or a value out of range in the file reads as the default, as `taos-power` does.
int PowerSettings::intKey(const QString &key, int def, int lo) const
{
    const QJsonValue v = m_file.object().value(key);
    if (!v.isDouble())
        return def;
    const double d = v.toDouble();
    const int i = int(d);
    return d == i && i >= lo && i <= kMaxMinutes ? i : def;
}

bool PowerSettings::boolKey(const QString &key, bool def) const
{
    const QJsonValue v = m_file.object().value(key);
    return v.isBool() ? v.toBool() : def;
}

int PowerSettings::saverStart() const
{
    return m_file.object().contains(u"saver_start"_s) ? intKey(u"saver_start"_s, kSaverFallback, 0) : 0;
}

// The screensaver's defaults stand in only for a key that is not there, and only for a saver_start that is good.
int PowerSettings::waitKey(const QString &key, int def, int withSaver, int lo) const
{
    const bool saverOn = intKey(u"saver_start"_s, 0, 0) > 0;
    return intKey(key, saverOn && !m_file.object().contains(key) ? withSaver : def, lo);
}

int PowerSettings::displayOff() const { return waitKey(u"display_off"_s, 10, 0, 0); }
int PowerSettings::requirePassword() const { return waitKey(u"require_password"_s, 0, 5, -1); }
int PowerSettings::sleepAc() const { return intKey(u"sleep_ac"_s, 0, 0); }
int PowerSettings::sleepBattery() const { return intKey(u"sleep_battery"_s, 0, 0); }
bool PowerSettings::keepOnMedia() const { return boolKey(u"keep_on_media"_s, true); }
bool PowerSettings::dimBeforeOff() const { return boolKey(u"dim_before_off"_s, true); }
bool PowerSettings::oled() const { return boolKey(u"oled"_s, true); }

static bool isBeamCpu(const QString &v) { return v == u"one" || v == u"cores" || v == u"off"; }

QString PowerSettings::beamCpu() const
{
    const QString v = m_file.object().value(u"beam_cpu"_s).toString();
    return isBeamCpu(v) ? v : u"one"_s;
}

bool PowerSettings::beamGpu() const { return boolKey(u"beam_gpu"_s, true); }
bool PowerSettings::beamRam() const { return boolKey(u"beam_ram"_s, true); }
bool PowerSettings::beamDisk() const { return boolKey(u"beam_disk"_s, true); }
bool PowerSettings::beamNet() const { return boolKey(u"beam_net"_s, false); }
bool PowerSettings::beamCore() const { return boolKey(u"beam_core"_s, true); }

// When process `pid` started (field 22 of /proc/<pid>/stat), or -1. The name before it may hold spaces and brackets.
static qint64 startTime(int pid)
{
    QFile f(u"/proc/"_s + QString::number(pid) + u"/stat"_s);
    if (!f.open(QIODevice::ReadOnly))
        return -1;
    const QByteArray line = f.readAll();
    const QList<QByteArray> rest = line.mid(line.lastIndexOf(')') + 1).simplified().split(' ');
    bool ok = false;
    const qint64 start = rest.value(19).toLongLong(&ok);
    return ok ? start : -1;
}

// The running service's state.json, or nothing: a file left by a dead process does not count, also when another
// process has its id now.
static QJsonObject liveService()
{
    const QString runtime = qEnvironmentVariable("XDG_RUNTIME_DIR");
    QFile f(runtime + u"/taos-power/state.json"_s);
    if (runtime.isEmpty() || !f.open(QIODevice::ReadOnly))
        return {};
    const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
    const int pid = o.value(u"pid"_s).toInt();
    if (pid <= 0 || !QFileInfo::exists(u"/proc/"_s + QString::number(pid)))
        return {};
    if (o.contains(u"start"_s) && (startTime(pid) < 0 || o.value(u"start"_s).toInteger(-1) != startTime(pid)))
        return {};
    return o;
}

bool PowerSettings::serviceRunning() const { return !liveService().isEmpty(); }

PowerSettings::SaverLock PowerSettings::saverLock() const
{
    if (saverStart() == 0)
        return SaverLock::Counted;
    const QJsonObject s = liveService();
    if (s.value(u"rules"_s).toInt() < kRules || !s.contains(u"start"_s))
        return SaverLock::SignIn;
    return s.value(u"engine"_s).toString() == u"running" ? SaverLock::Counted : SaverLock::NotConnected;
}

QString PowerSettings::displayNote() const
{
    const SaverLock lock = saverLock();
    QStringList parts;
    if (displayOff() == 0 && (saverStart() == 0 || lock != SaverLock::Counted))
        parts << tr("The display stays on, so the screen never locks by itself.");
    if (lock == SaverLock::SignIn)
        parts << tr("Sign out and in once, so that the screensaver start counts towards the lock.");
    if (lock == SaverLock::NotConnected)
        parts << tr("The screen timer is not connected, so the screensaver start does not count towards the lock yet.");
    return parts.join(u' ');
}

QString PowerSettings::lockNote() const
{
    const QString from = saverStart() > 0 && saverLock() == SaverLock::Counted
        ? tr("Counted from when the screensaver starts or the display turns off, whichever comes first.")
        : tr("Counted from when the display turns off.");
    return from + u' ' + tr("The computer always asks before it wakes from sleep, unless this is Never.");
}

QString PowerSettings::saverNote() const
{
    if (saverStart() == 0)
        return {};
    if (saverLock() != SaverLock::Counted)
        return {};
    if (requirePassword() < 0)
        return tr("Your password is not asked for.");
    int trigger = saverStart();
    if (displayOff() > 0 && displayOff() < trigger)
        trigger = displayOff();
    const int n = trigger + requirePassword();
    return tr("Your password is needed after %1 minutes without use.").arg(n);
}

bool PowerSettings::set(const QString &key, const QVariant &value)
{
    if (key == u"display_off" || key == u"sleep_ac" || key == u"sleep_battery" || key == u"require_password"
        || key == u"saver_start") {
        bool ok = false;
        const int n = value.toInt(&ok);
        const int lo = key == u"require_password" ? -1 : 0;
        if (!ok || n < lo || n > kMaxMinutes)
            return false;
        return save(key, n);
    }
    if (key == u"beam_cpu")
        return isBeamCpu(value.toString()) && save(key, value.toString());
    if (key == u"keep_on_media" || key == u"dim_before_off" || key == u"oled" || key == u"beam_gpu" || key == u"beam_ram"
        || key == u"beam_disk" || key == u"beam_net" || key == u"beam_core")
        return save(key, value.toBool());
    return false;
}

// A broken file is replaced with the password asked at once: the person's delay is not known any more, and with a
// screensaver on a missing key means later.
bool PowerSettings::save(const QString &key, const QJsonValue &value)
{
    return m_file.mergeLocked({{key, value}}, {{u"require_password"_s, 0}});
}

void PowerSettings::lockNow()
{
    if (!m_lockCommand.isEmpty())
        QProcess::startDetached(m_lockCommand.first(), m_lockCommand.mid(1));
}

} // namespace TaosSettings
