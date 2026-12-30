// SPDX-License-Identifier: AGPL-3.0-or-later
#include "framesettings.h"

#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusInterface>
#include <QDBusMessage>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QHash>
#include <QSaveFile>
#include <QStandardPaths>
#include <QTextStream>
#include <QVariant>

using namespace Qt::StringLiterals;

namespace TaosSettings {

static QString parseStyle(const QString &raw)
{
    return raw.trimmed().toLower() == u"glass"_s ? u"glass"_s : u"islands"_s;
}

static bool parseBool(const QString &raw, bool fallback)
{
    const QString s = raw.trimmed().toLower();
    if (s == u"true"_s || s == u"1"_s || s == u"yes"_s || s == u"on"_s) return true;
    if (s == u"false"_s || s == u"0"_s || s == u"no"_s || s == u"off"_s) return false;
    return fallback;
}

QString FrameSettings::defaultPath()
{
    if (qEnvironmentVariableIsSet("TAOS_FRAME_CONFIG"))
        return qEnvironmentVariable("TAOS_FRAME_CONFIG");
    const QString cfg = qEnvironmentVariable("XDG_CONFIG_HOME");
    if (!cfg.isEmpty())
        return cfg + u"/auroraerc"_s;
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + u"/auroraerc"_s;
}

FrameSettings::FrameSettings(const QString &path, const QString &busAddress, bool watch, QObject *parent)
    : QObject(parent), m_path(path), m_busAddress(busAddress), m_watch(watch)
{
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(60);
    connect(&m_debounce, &QTimer::timeout, this, [this] { reload(); rewatch(); });
    if (watch) {
        connect(&m_watcher, &QFileSystemWatcher::fileChanged, &m_debounce, qOverload<>(&QTimer::start));
        connect(&m_watcher, &QFileSystemWatcher::directoryChanged, &m_debounce, qOverload<>(&QTimer::start));
        rewatch();
    }
    reload();
    m_kwinPresent = kwinOnBus();
}

void FrameSettings::rewatch()
{
    const QString dir = QFileInfo(m_path).absolutePath();
    QDir().mkpath(dir);
    if (!m_watcher.directories().contains(dir))
        m_watcher.addPath(dir);
    if (QFileInfo::exists(m_path) && !m_watcher.files().contains(m_path))
        m_watcher.addPath(m_path);
}

void FrameSettings::reload()
{
    QString style = u"islands"_s;
    bool hide = false;
    bool exists = false;
    QString err;
    QFile f(m_path);
    if (f.exists()) {
        exists = true;
        if (f.open(QIODevice::ReadOnly | QIODevice::Text)) {
            QString group;
            QTextStream ts(&f);
            while (!ts.atEnd()) {
                const QString line = ts.readLine();
                const QString t = line.trimmed();
                if (t.startsWith(u'[') && t.endsWith(u']')) {
                    group = t;
                    continue;
                }
                if (group == u"[taos]"_s) {
                    const int eq = t.indexOf(u'=');
                    if (eq > 0) {
                        const QString k = t.left(eq).trimmed();
                        const QString v = t.mid(eq + 1).trimmed();
                        if (k == u"style"_s) style = parseStyle(v);
                        else if (k == u"hideInactive"_s) hide = parseBool(v, false);
                    }
                }
            }
            f.close();
        } else {
            err = tr("The settings file could not be read, so defaults are shown.");
        }
    }
    const bool changed = (style != m_style || hide != m_hideInactive || err != m_error || exists != m_exists);
    m_style = style;
    m_hideInactive = hide;
    m_error = err;
    m_exists = exists;
    if (changed)
        emit this->changed();
    rewatch();
}

bool FrameSettings::writeFile(const QHash<QString, QString> &updates)
{
    QStringList lines;
    bool exists = QFile::exists(m_path);
    QString content;
    if (exists) {
        QFile f(m_path);
        if (f.open(QIODevice::ReadOnly | QIODevice::Text)) {
            content = QString::fromUtf8(f.readAll());
            f.close();
        } else {
            m_error = tr("The setting could not be saved: %1").arg(f.errorString());
            return false;
        }
    }
    lines = content.split(u'\n');
    if (exists && content.endsWith(u'\n') && !lines.isEmpty())
        lines.removeLast();
    if (!exists)
        lines.clear();

    static const QStringList keyOrder{u"style"_s, u"hideInactive"_s};
    QStringList keys;
    for (const QString &k : keyOrder)
        if (updates.contains(k)) keys << k;
    for (auto it = updates.keyBegin(); it != updates.keyEnd(); ++it)
        if (!keys.contains(*it)) keys << *it;

    int gStart = -1;
    for (int i = 0; i < lines.size(); ++i) {
        if (lines.at(i).trimmed() == u"[taos]"_s) {
            gStart = i;
            break;
        }
    }
    if (gStart == -1) {
        if (!lines.isEmpty() && !lines.last().trimmed().isEmpty())
            lines.append(QString());
        lines.append(u"[taos]"_s);
        gStart = lines.size() - 1;
        int gEnd = lines.size();
        for (const QString &k : keys)
            lines.insert(gEnd++, k + u'=' + updates.value(k));
    } else {
        int gEnd = lines.size();
        for (int i = gStart + 1; i < lines.size(); ++i) {
            const QString t = lines.at(i).trimmed();
            if (t.startsWith(u'[') && t.endsWith(u']')) {
                gEnd = i;
                break;
            }
        }
        for (const QString &k : keys) {
            int found = -1;
            QList<int> duplicates;
            for (int i = gStart + 1; i < gEnd; ++i) {
                const QString t = lines.at(i).trimmed();
                if (t.isEmpty() || t.startsWith(u'#') || t.startsWith(u';'))
                    continue;
                const int eq = t.indexOf(u'=');
                if (eq > 0 && t.left(eq).trimmed() == k) {
                    if (found == -1) found = i;
                    else duplicates.append(i);
                }
            }
            for (int i = duplicates.size() - 1; i >= 0; --i) {
                lines.removeAt(duplicates.at(i));
                --gEnd;
            }
            if (found != -1) {
                lines[found] = k + u'=' + updates.value(k);
            } else {
                lines.insert(gEnd, k + u'=' + updates.value(k));
                ++gEnd;
            }
        }
    }

    QDir().mkpath(QFileInfo(m_path).absolutePath());
    QSaveFile f(m_path);
    if (!f.open(QIODevice::WriteOnly | QIODevice::Text)) {
        m_error = tr("The setting could not be saved: %1").arg(f.errorString());
        return false;
    }
    QTextStream ts(&f);
    ts << lines.join(u'\n');
    if (!lines.isEmpty())
        ts << u'\n';
    if (!f.commit()) {
        m_error = tr("The setting could not be saved: %1").arg(f.errorString());
        return false;
    }
    m_error.clear();
    return true;
}

bool FrameSettings::set(const QString &key, const QVariant &value)
{
    const QString k = key.trimmed();
    QHash<QString, QString> updates;
    if (k == u"style"_s) {
        const QString s = value.toString().trimmed().toLower();
        if (s != u"islands"_s && s != u"glass"_s)
            return false;
        updates.insert(u"style"_s, s);
    } else if (k == u"hideInactive"_s) {
        QString v;
        if (value.typeId() == QMetaType::Bool) {
            v = value.toBool() ? u"true"_s : u"false"_s;
        } else {
            const QString s = value.toString().trimmed().toLower();
            if (s == u"true"_s || s == u"1"_s || s == u"yes"_s || s == u"on"_s)
                v = u"true"_s;
            else if (s == u"false"_s || s == u"0"_s || s == u"no"_s || s == u"off"_s || s.isEmpty())
                v = u"false"_s;
            else
                return false;
        }
        updates.insert(u"hideInactive"_s, v);
    } else {
        return false;
    }

    if (!writeFile(updates)) {
        emit changed();
        return false;
    }
    reload();
    m_kwinPresent = kwinOnBus();
    if (m_kwinPresent)
        reconfigureKWin();
    emit changed();
    return true;
}

// An address is given by tests and pictures. Qt keeps a connection by its name, so each address has its own name.
static QDBusConnection sessionBus(const QString &address)
{
    return address.isEmpty() ? QDBusConnection::sessionBus()
                             : QDBusConnection::connectToBus(address, u"taos-frame "_s + address);
}

bool FrameSettings::kwinOnBus() const
{
    const QDBusConnection bus = sessionBus(m_busAddress);
    return bus.isConnected() && bus.interface()->isServiceRegistered(u"org.kde.KWin"_s);
}

void FrameSettings::reconfigureKWin()
{
    const QDBusConnection bus = sessionBus(m_busAddress);
    if (!bus.isConnected())
        return;
    QDBusMessage msg = QDBusMessage::createMethodCall(u"org.kde.KWin"_s, u"/KWin"_s, u"org.kde.KWin"_s, u"reconfigure"_s);
    bus.asyncCall(msg);
}

} // namespace TaosSettings
