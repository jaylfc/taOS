// SPDX-License-Identifier: AGPL-3.0-or-later
// The per-session socket devices (wl-*, pa-*) of an app group: who made each one, where they listen, and when a
// launch may remove one. Moved out of appgroups.cpp unchanged.
#include "sessiondevices.h"
#include "appgroups.h"

#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QSaveFile>

using namespace Qt::StringLiterals;

namespace TaosAppGroups {

// Who made each per-session socket device (wl-*, pa-*). The device itself cannot carry it (incus rejects unknown proxy
// keys), so it is kept beside the data, one file per container: device -> {session, runtime, connect, created_at}.
// A device without a record (made by an earlier version) is never removed automatically.
QString sessionRecordPath(const QString &ct) { return Engine::dataRoot() + u"/sessions/"_s + ct + u".json"_s; }

QJsonObject readSessionRecords(const QString &ct)
{
    QFile f(sessionRecordPath(ct));
    return f.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(f.readAll()).object() : QJsonObject();
}

bool writeSessionRecords(const QString &ct, const QJsonObject &o, QString *err)
{
    QDir().mkpath(Engine::dataRoot() + u"/sessions"_s);
    QSaveFile f(sessionRecordPath(ct));
    if (!f.open(QIODevice::WriteOnly) || f.write(QJsonDocument(o).toJson()) < 0 || !f.commit()) {
        *err = u"cannot write %1"_s.arg(sessionRecordPath(ct));
        return false;
    }
    return true;
}

// Every removal of a session socket device leaves a line saying why (what: "removed" or "removal failed").
void logDeviceEvent(const QString &ct, const QString &name, const QString &what, const QString &reason)
{
    QDir().mkpath(Engine::dataRoot() + u"/logs"_s);
    QFile f(Engine::dataRoot() + u"/logs/devices.log"_s);
    if (f.open(QIODevice::WriteOnly | QIODevice::Append))
        f.write(u"%1 %2 %3 %4: %5\n"_s.arg(QDateTime::currentDateTimeUtc().toString(Qt::ISODate), ct, name, what, reason).toUtf8());
}

bool isSessionDevice(const QString &name) { return name.startsWith(u"wl-"_s) || name.startsWith(u"pa-"_s); }

// The session directory the proxy devices listen in. It is the LISTEN path INSIDE each container (every session
// device is bind=container), so the host never creates it; redirected under a temp dir for tests.
QString sessionDir()
{
    const QString e = qEnvironmentVariable("TAOS_APPGROUPS_SESSION_DIR");
    if (!e.isEmpty())
        return e;
    return QStringLiteral("/var/lib/taos/session");
}

// A session socket device's listen path must live in the session dir: never under the container's /run (a proxy
// that listens under /run dies with the container's tmpfs, which is how a reboot took the group's Wayland socket).
bool listenUnderSessionDir(const QString &path)
{
    const QString sd = sessionDir();
    return path.startsWith(sd + u"/"_s) || path == sd;
}

// A session socket device's host end must be a runtime socket of the person's session, never a path under /run of
// the container (the strata-engine failure: its proxy listened under the container's empty /run).
bool hostEndIsSessionSocket(const QString &conn)
{
    if (!conn.startsWith(u"unix:"_s))
        return false;
    const QString p = conn.mid(5);
    if (p.startsWith(u"/run/"_s))
        return false;
    return true;
}

// A session socket device may be removed by a launch only when this launch's own session made it (same runtime dir) and
// the socket is verifiably missing from that runtime dir. A caller that cannot see the runtime dir, or a device that
// another session made, or one with no record, is never touched. Returns the reason to log, or empty to keep it.
QString removableByThisSession(const QJsonObject &record, const QString &conn, const QString &runtime)
{
    if (record.isEmpty() || runtime.isEmpty())
        return {};
    if (record.value(u"runtime"_s).toString() != runtime || record.value(u"connect"_s).toString() != conn)
        return {};
    const QFileInfo rt(runtime);
    if (!rt.isDir() || !rt.isReadable() || !rt.isExecutable() || !conn.startsWith(runtime + u"/"_s))
        return {};
    if (QFileInfo::exists(conn) || QFileInfo(conn).isSymLink())
        return {};
    return u"the socket %1 is missing from the runtime dir %2 of the session that made it"_s.arg(conn, runtime);
}

} // namespace TaosAppGroups
