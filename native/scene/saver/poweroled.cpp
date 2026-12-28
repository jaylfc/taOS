// SPDX-License-Identifier: AGPL-3.0-or-later
#include "poweroled.h"
#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QStandardPaths>

namespace saver {

QString PowerOled::defaultPath()
{
    if (qEnvironmentVariableIsSet("TAOS_POWER_CONFIG"))
        return qEnvironmentVariable("TAOS_POWER_CONFIG");
    const QString base = qEnvironmentVariable("XDG_CONFIG_HOME");
    const QString home = base.isEmpty()
        ? QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation)
        : base;
    return home + "/taos/power.json";
}

PowerOled::PowerOled(QObject *parent) : QObject(parent), m_path(defaultPath()) {}

bool PowerOled::read() const
{
    QFile f(m_path);
    if (!f.open(QIODevice::ReadOnly))
        return true;   // a missing or unreadable file reads as on
    const QJsonDocument doc = QJsonDocument::fromJson(f.readAll());
    if (!doc.isObject())
        return true;
    const QJsonValue v = doc.object().value("oled");
    return v.isBool() ? v.toBool() : true;   // a value that is not a bool reads as on
}

QVariantMap PowerOled::readBeams() const
{
    QVariantMap beams;
    QFile f(m_path);
    if (!f.open(QIODevice::ReadOnly))
        return beams;
    const QJsonObject all = QJsonDocument::fromJson(f.readAll()).object();
    const QString cpu = all.value("beam_cpu").toString();
    if (cpu == "one" || cpu == "cores" || cpu == "off")
        beams.insert("cpu", cpu);
    for (const char *name : {"gpu", "ram", "disk", "net", "core"}) {
        const QJsonValue v = all.value(QLatin1String("beam_") + QLatin1String(name));
        if (v.isBool())
            beams.insert(QLatin1String(name), v.toBool());
    }
    return beams;
}

void PowerOled::start()
{
    const QString dir = QFileInfo(m_path).absolutePath();
    if (QDir().mkpath(dir))
        m_watcher.addPath(dir);
    if (QFile::exists(m_path))
        m_watcher.addPath(m_path);
    connect(&m_watcher, &QFileSystemWatcher::fileChanged, this, &PowerOled::changed);
    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, &PowerOled::changed);
    m_last = read();   // after the watch began, so that no change falls between
    m_beams = readBeams();
}

void PowerOled::changed()
{
    // The file may have been removed and put back: watch it again.
    if (!m_watcher.files().contains(m_path) && QFile::exists(m_path))
        m_watcher.addPath(m_path);
    const bool now = read();
    if (now != m_last) {
        m_last = now;
        Q_EMIT oledChanged(now);
    }
    const QVariantMap beams = readBeams();
    if (beams != m_beams) {
        m_beams = beams;
        Q_EMIT beamsChanged(beams);
    }
}

} // namespace saver
