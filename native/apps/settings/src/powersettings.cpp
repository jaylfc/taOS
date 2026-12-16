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

int PowerSettings::displayOff() const { return intKey(u"display_off"_s, 10, 0); }
int PowerSettings::requirePassword() const { return intKey(u"require_password"_s, 0, -1); }
int PowerSettings::sleepAc() const { return intKey(u"sleep_ac"_s, 0, 0); }
int PowerSettings::sleepBattery() const { return intKey(u"sleep_battery"_s, 0, 0); }
bool PowerSettings::keepOnMedia() const { return boolKey(u"keep_on_media"_s, true); }
bool PowerSettings::dimBeforeOff() const { return boolKey(u"dim_before_off"_s, true); }

bool PowerSettings::serviceRunning() const
{
    const QString runtime = qEnvironmentVariable("XDG_RUNTIME_DIR");
    QFile f(runtime + u"/taos-power/state.json"_s);
    if (runtime.isEmpty() || !f.open(QIODevice::ReadOnly))
        return false;
    const int pid = QJsonDocument::fromJson(f.readAll()).object().value(u"pid"_s).toInt();
    return pid > 0 && QFileInfo::exists(u"/proc/"_s + QString::number(pid));
}

bool PowerSettings::set(const QString &key, const QVariant &value)
{
    if (key == u"display_off" || key == u"sleep_ac" || key == u"sleep_battery" || key == u"require_password") {
        bool ok = false;
        const int n = value.toInt(&ok);
        const int lo = key == u"require_password" ? -1 : 0;
        if (!ok || n < lo || n > kMaxMinutes)
            return false;
        return m_file.merge({{key, n}});
    }
    if (key == u"keep_on_media" || key == u"dim_before_off")
        return m_file.merge({{key, value.toBool()}});
    return false;
}

void PowerSettings::lockNow()
{
    if (!m_lockCommand.isEmpty())
        QProcess::startDetached(m_lockCommand.first(), m_lockCommand.mid(1));
}

} // namespace TaosSettings
