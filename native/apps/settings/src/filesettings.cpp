// SPDX-License-Identifier: AGPL-3.0-or-later
#include "filesettings.h"

#include "dockvalues.h"
#include <QLocalSocket>

#include <QDir>
#include <QElapsedTimer>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QSaveFile>
#include <QStandardPaths>
#include <QThread>
#include <QVariantMap>

#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

#include "core/desktopmodes.h"

using namespace Qt::StringLiterals;

namespace TaosSettings {

JsonFile::JsonFile(const QString &path, bool watch, QObject *parent) : QObject(parent), m_path(path)
{
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(60);
    connect(&m_debounce, &QTimer::timeout, this, [this] { reload(); rewatch(); });
    if (watch) {
        connect(&m_watch, &QFileSystemWatcher::fileChanged, &m_debounce, qOverload<>(&QTimer::start));
        connect(&m_watch, &QFileSystemWatcher::directoryChanged, &m_debounce, qOverload<>(&QTimer::start));
        rewatch();
    }
    reload();
}

void JsonFile::rewatch()
{
    const QString dir = QFileInfo(m_path).absolutePath();
    QDir().mkpath(dir);
    if (!m_watch.directories().contains(dir))
        m_watch.addPath(dir);
    if (QFileInfo::exists(m_path) && !m_watch.files().contains(m_path))
        m_watch.addPath(m_path);
}

void JsonFile::reload()
{
    QJsonObject obj;
    bool exists = false;
    QString err;
    QFile f(m_path);
    if (f.open(QIODevice::ReadOnly)) {
        exists = true;
        QJsonParseError pe;
        const QJsonDocument d = QJsonDocument::fromJson(f.readAll(), &pe);
        if (pe.error == QJsonParseError::NoError && d.isObject())
            obj = d.object();
        else
            err = tr("The settings file could not be read, so defaults are shown.");
    }
    if (obj != m_obj || exists != m_exists || err != m_error) {
        m_obj = obj;
        m_exists = exists;
        m_error = err;
        emit changed();
    }
}

bool JsonFile::merge(const QJsonObject &patch)
{
    QJsonObject next = m_obj;
    for (auto it = patch.begin(); it != patch.end(); ++it) {
        if (it.value().isNull())
            next.remove(it.key());
        else
            next.insert(it.key(), it.value());
    }
    QDir().mkpath(QFileInfo(m_path).absolutePath());
    QSaveFile f(m_path);   // temp file in the same folder, then rename
    if (!f.open(QIODevice::WriteOnly)) {
        m_error = tr("The setting could not be saved: %1").arg(f.errorString());
        emit changed();
        return false;
    }
    f.write(QJsonDocument(next).toJson(QJsonDocument::Indented));
    if (!f.commit()) {
        m_error = tr("The setting could not be saved: %1").arg(f.errorString());
        emit changed();
        return false;
    }
    m_error.clear();
    m_obj = next;
    m_exists = true;
    rewatch();
    emit changed();
    return true;
}

// The descriptor holding the lock, or -1 after `waitMs`. The holder removes the file before letting go (as
// taos_power/settings.py does), so a lock on a removed file does not count.
static int takeLock(const QByteArray &name, int waitMs)
{
    QElapsedTimer t;
    t.start();
    do {
        const int fd = ::open(name.constData(), O_RDWR | O_CREAT | O_CLOEXEC, 0600);
        if (fd < 0)
            return -1;
        struct stat held, there;
        if (::flock(fd, LOCK_EX | LOCK_NB) == 0 && ::fstat(fd, &held) == 0 && ::stat(name.constData(), &there) == 0
            && held.st_ino == there.st_ino)
            return fd;
        ::close(fd);
        QThread::msleep(10);
    } while (t.elapsed() < waitMs);
    return -1;
}

bool JsonFile::mergeLocked(const QJsonObject &patch, const QJsonObject &whenBroken)
{
    QDir().mkpath(QFileInfo(m_path).absolutePath());
    const QByteArray name = QFile::encodeName(m_path + u".lock"_s);
    const int fd = takeLock(name, 1000);
    if (fd < 0) {
        m_saveError = tr("The setting could not be saved: another program is changing the settings. Try again.");
        emit changed();
        return false;
    }
    reload();   // the copy in memory may be older than the file
    QJsonObject full = patch;
    if (!m_error.isEmpty() || (!m_exists && QFileInfo::exists(m_path))) {
        for (auto it = whenBroken.begin(); it != whenBroken.end(); ++it) {
            if (!full.contains(it.key()))
                full.insert(it.key(), it.value());
        }
    }
    m_saveError.clear();
    const bool ok = merge(full);
    if (!ok)
        m_saveError = m_error;
    ::unlink(name.constData());
    ::close(fd);
    return ok;
}

// ---- dock -----------------------------------------------------------------------------------

QString DockSettings::defaultPath()
{
    if (qEnvironmentVariableIsSet("TAOS_DOCK_CONFIG"))
        return qEnvironmentVariable("TAOS_DOCK_CONFIG");
    return QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + u"/taos/dock.json"_s;
}

DockSettings::DockSettings(const QString &path, bool watch, QObject *parent) : QObject(parent), m_file(path, watch)
{
    connect(&m_file, &JsonFile::changed, this, &DockSettings::changed);
}

static bool boolKey(const QJsonObject &o, const QString &k, bool def)
{
    const QJsonValue v = o.value(k);
    return v.isBool() ? v.toBool() : def;
}

QString DockSettings::position() const
{
    const QString v = m_file.object().value(u"position"_s).toString();
    return v == u"left" || v == u"right" || v == u"bottom" ? v : u"bottom"_s;
}
int DockSettings::size() const { return DockValues::sizePx(DockValues::sizeToken(m_file.object().value(u"size"_s))); }
bool DockSettings::attached() const { return boolKey(m_file.object(), u"attached"_s, false); }
bool DockSettings::autohide() const { return boolKey(m_file.object(), u"autohide"_s, false); }
bool DockSettings::minimiseIntoIcon() const { return boolKey(m_file.object(), u"minimiseIntoIcon"_s, false); }
int DockSettings::magnify() const { return DockValues::magnifyLevel(DockValues::magnifyToken(m_file.object().value(u"magnify"_s))); }
bool DockSettings::hideInTiling() const { return boolKey(m_file.object(), u"hideInTiling"_s, true); }
bool DockSettings::previews() const { return boolKey(m_file.object(), u"previews"_s, true); }
bool DockSettings::previewPictures() const { return boolKey(m_file.object(), u"previewPictures"_s, true); }
int DockSettings::previewDelay() const
{
    const QJsonValue v = m_file.object().value(u"previewDelay"_s);   // as the dock reads it: else the usual delay
    return v.isDouble() && v.toDouble() >= 0 && v.toDouble() <= 2000 ? v.toInt(450) : 450;
}
bool DockSettings::dockInstalled() const { return !QStandardPaths::findExecutable(u"taos-dock"_s).isEmpty(); }

bool DockSettings::set(const QString &key, const QVariant &value)
{
    if (key == u"position") {
        const QString v = value.toString();
        if (v != u"bottom" && v != u"left" && v != u"right")
            return false;
        return m_file.merge({{key, v}});
    }
    if (key == u"size" || key == u"magnify") {
        const QString v = value.toString();   // a number, a bool or a word
        const bool isSize = key == u"size";
        const int meant = isSize ? DockValues::sizePx(v) : DockValues::magnifyLevel(v);
        if (meant < 0)
            return false;
        const bool ok = meant == (isSize ? size() : magnify())
            || m_file.merge({{key, isSize ? DockValues::sizeJson(v) : DockValues::magnifyJson(v)}});
        tellDock(u"preview end"_s);   // after the write: the dock reads the file, then drops what it was showing
        return ok;
    }
    if (key == u"attached" || key == u"autohide" || key == u"minimiseIntoIcon" || key == u"hideInTiling" || key == u"previews" || key == u"previewPictures")
        return m_file.merge({{key, value.toBool()}});
    if (key == u"previewDelay") {
        bool number = false;
        const int ms = value.toInt(&number);
        return number && ms >= 0 && ms <= 2000 && m_file.merge({{key, ms}});
    }
    return false;
}

void DockSettings::preview(const QString &key, int value)
{
    tellDock(u"preview %1 %2"_s.arg(key).arg(value));   // the dock checks the words and the range
}

// One line to the running dock's socket; no dock running is not an error, and nothing waits for an answer.
bool DockSettings::tellDock(const QString &line)
{
    auto *s = new QLocalSocket(this);
    connect(s, &QLocalSocket::disconnected, s, &QObject::deleteLater);
    s->connectToServer(DockValues::socketPath());
    if (s->state() != QLocalSocket::ConnectedState) {
        s->deleteLater();
        return false;
    }
    s->write(line.toUtf8());
    s->flush();
    s->disconnectFromServer();
    return true;
}

// ---- desktop modes ------------------------------------------------------------------------

QString DesktopSettings::defaultPath() { return TaosWin::Modes::path(); }

DesktopSettings::DesktopSettings(const QString &path, bool watch, QObject *parent) : QObject(parent), m_file(path, watch)
{
    connect(&m_file, &JsonFile::changed, this, &DesktopSettings::changed);
}

QString DesktopSettings::defaultMode() const
{
    const QString v = m_file.object().value(u"default"_s).toString();
    return TaosWin::Modes::valid(v) ? v : u"desktop"_s;
}

QVariantList DesktopSettings::workspaces() const
{
    QVariantList out;
    const QJsonObject ws = m_file.object().value(u"workspaces"_s).toObject();
    QStringList names = ws.keys();
    names.sort();
    for (const QString &n : names) {
        const QString m = ws.value(n).toString();
        if (TaosWin::Modes::valid(m))
            out << QVariantMap{{u"name"_s, n}, {u"mode"_s, m}};
    }
    return out;
}

bool DesktopSettings::setDefaultMode(const QString &mode)
{
    if (!TaosWin::Modes::valid(mode))
        return false;
    return m_file.merge({{u"default"_s, mode}});
}

bool DesktopSettings::useDefaultFor(const QString &workspace)
{
    QJsonObject ws = m_file.object().value(u"workspaces"_s).toObject();
    if (!ws.contains(workspace))
        return true;
    ws.remove(workspace);
    return m_file.merge({{u"workspaces"_s, ws}});
}

} // namespace TaosSettings
