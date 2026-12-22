// SPDX-License-Identifier: AGPL-3.0-or-later
// One display link per launch: names, the in-group scripts, finding the host's forkproxy, the watch. See launchdisplay.h.
#include "launchdisplay.h"
#include "sessiondevices.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QRandomGenerator>
#include <QRegularExpression>

#include <cstdlib>
#include <dirent.h>
#include <unistd.h>

using namespace Qt::StringLiterals;

namespace TaosAppGroups {

QString newLaunchId()
{
    return QString::number(QRandomGenerator::system()->generate() | 0x10000000u, 16).right(8);
}

QString launchDisplayDevice(const QString &sessionHash, const QString &launchId)
{
    return u"wl-"_s + sessionHash + u"-"_s + launchId;
}

QString launchIdOf(const QString &device)
{
    static const QRegularExpression re(u"^wl-[0-9a-f]{8}-([0-9a-f]{8})$"_s);
    const auto m = re.match(device);
    return m.hasMatch() ? m.captured(1) : QString();
}

namespace {
// Every pid in the group whose environment holds the exact line TAOS_APPGROUPS_LAUNCH=<id> ($1). The script's own
// environment never has it (incus exec starts with a clean one), so it never lists itself.
QString scanScript(const QString &action)
{
    return u"tag=\"TAOS_APPGROUPS_LAUNCH=$1\"; case \"$1\" in *[!0-9a-f]*|'') exit 2;; esac; n=0; "
           u"for d in /proc/[0-9]*; do p=${d#/proc/}; "
           u"if tr '\\0' '\\n' < \"$d/environ\" 2>/dev/null | grep -qxF \"$tag\"; then %1; fi; done"_s.arg(action);
}
} // namespace

QString launchProcsScript() { return scanScript(u"echo \"$p\""_s); }

QString launchKillScript() { return scanScript(u"kill -KILL \"$p\" 2>/dev/null && n=$((n+1))"_s) + u"; echo \"$n\""_s; }

namespace {
QByteArray procRoot() { return QFile::encodeName(qEnvironmentVariable("TAOS_APPGROUPS_PROXY_PROC", u"/proc"_s)); }
QByteArray listenArg(const QString &listen) { return "unix:" + QFile::encodeName(listen); }

// 1: pid is the forkproxy listening on want; 0: it is another process (or gone); -1: its cmdline cannot be read.
int proxyAt(const QByteArray &root, const QByteArray &pid, const QByteArray &want)
{
    QFile f(QString::fromLocal8Bit(root + '/' + pid + "/cmdline"));
    if (!f.open(QIODevice::ReadOnly))
        return QFile::exists(QString::fromLocal8Bit(root + '/' + pid)) ? -1 : 0;
    const QList<QByteArray> argv = f.readAll().split('\0');
    return argv.contains(QByteArrayLiteral("forkproxy")) && argv.contains(want) ? 1 : 0;
}
} // namespace

qint64 findDisplayProxy(const QString &listen)
{
    const QByteArray root = procRoot();
    DIR *dir = ::opendir(root.constData());
    if (!dir)
        return -1;
    const QByteArray want = listenArg(listen);
    bool readAny = false;
    qint64 found = 0;
    while (dirent *e = ::readdir(dir)) {
        char *end = nullptr;
        const qint64 pid = std::strtoll(e->d_name, &end, 10);
        if (pid <= 0 || !end || *end)
            continue;
        const int at = proxyAt(root, e->d_name, want);
        readAny = readAny || at >= 0;
        if (at == 1) {
            found = pid;
            break;
        }
    }
    ::closedir(dir);
    // An empty table is a fake one (tests): the real /proc always lists this process.
    return found ? found : (readAny || root != "/proc" ? 0 : -1);
}

ProxyWatch::State ProxyWatch::poll(qint64 elapsedMs)
{
    if (m_state == Lost || m_state == Unknown)
        return m_state;
    // Once seen, only that pid is checked (a device's proxy never moves to another pid); the table is scanned until then.
    qint64 pid = 0;
    if (m_pid > 0) {
        const int at = proxyAt(procRoot(), QByteArray::number(m_pid), listenArg(m_listen));
        if (at < 0)
            return m_state;   // unreadable this time: not counted as missing
        pid = at == 1 ? m_pid : 0;
    } else {
        pid = findDisplayProxy(m_listen);
    }
    if (pid < 0) {
        m_state = Unknown;
    } else if (pid > 0) {
        m_pid = pid;
        m_missing = 0;
        m_state = Alive;
    } else if (m_state == Alive) {
        if (++m_missing >= 2)
            m_state = Lost;
    } else if (elapsedMs > m_graceMs) {
        m_state = Unknown;
    }
    return m_state;
}

bool ProxyWatch::goneNow() const
{
    return m_state == Alive && m_pid > 0 && proxyAt(procRoot(), QByteArray::number(m_pid), listenArg(m_listen)) == 0;
}

int superviseIntervalMs()
{
    bool ok = false;
    const int v = qEnvironmentVariableIntValue("TAOS_APPGROUPS_SUPERVISE_MS", &ok);
    return ok && v >= 20 && v <= 60000 ? v : 1000;
}

namespace {
// Field 22 of /proc/<pid>/stat (start time in clock ticks since boot). The command name (field 2) may hold spaces
// and parentheses, so the fields are counted after its last ')'.
QString startTimeOf(const QString &statPath)
{
    QFile f(statPath);
    if (!f.open(QIODevice::ReadOnly))
        return {};
    const QByteArray s = f.readAll();
    const qsizetype close = s.lastIndexOf(')');
    if (close < 0)
        return {};
    const QList<QByteArray> rest = s.mid(close + 2).split(' ');
    return rest.size() > 19 ? QString::fromLatin1(rest.at(19)) : QString();
}
} // namespace

QString selfStartTime() { return startTimeOf(u"/proc/self/stat"_s); }

bool supervisorAlive(qint64 pid, const QString &start)
{
    if (pid <= 0 || start.isEmpty())
        return false;
    return startTimeOf(u"/proc/%1/stat"_s.arg(pid)) == start;
}

QJsonObject launchRecordFields(const QString &launchId, const QString &appId)
{
    return QJsonObject{{u"launch"_s, launchId}, {u"app"_s, appId}, {u"supervisor_pid"_s, qint64(QCoreApplication::applicationPid())},
                       {u"supervisor_start"_s, selfStartTime()}};
}

namespace {
// The pids of the launch's processes in the group. *known is false when the command failed.
QStringList launchProcs(const LaunchIo &io, const QString &launchId, bool *known)
{
    QString out;
    *known = io.exec({u"sh"_s, u"-c"_s, launchProcsScript(), u"taos-launch-procs"_s, launchId}, &out);
    return out.split(u'\n', Qt::SkipEmptyParts);
}
} // namespace

void sweepLaunchLinks(const LaunchIo &io, QJsonObject &records, const QJsonObject &devices, bool *changed)
{
    for (const QString &name : records.keys()) {
        const QJsonObject rec = records.value(name).toObject();
        const QString id = rec.value(u"launch"_s).toString();
        if (id.isEmpty() || launchIdOf(name) != id || !devices.contains(name))
            continue;
        if (supervisorAlive(rec.value(u"supervisor_pid"_s).toInteger(), rec.value(u"supervisor_start"_s).toString()))
            continue;
        bool known = false;
        const QStringList left = launchProcs(io, id, &known);
        if (!known || !left.isEmpty())
            continue;
        QString err;
        const QString why = u"its launch is over (the supervisor is gone) and no process of it is left"_s;
        if (io.removeDevice(name, &err)) {
            logDeviceEvent(io.container, name, u"removed"_s, why);
            records.remove(name);
            *changed = true;
        } else {
            logDeviceEvent(io.container, name, u"removal failed"_s, why + u" ("_s + err + u")"_s);
        }
    }
}

int launchProcessesLeft(const LaunchIo &io, const QString &launchId)
{
    bool known = false;
    const QStringList left = launchProcs(io, launchId, &known);
    return known ? int(left.size()) : -1;
}

int terminateLaunch(const LaunchIo &io, const QString &launchId)
{
    QString out;
    if (!io.exec({u"sh"_s, u"-c"_s, launchKillScript(), u"taos-launch-kill"_s, launchId}, &out))
        return -1;
    bool ok = false;
    const int n = out.trimmed().section(u'\n', -1).toInt(&ok);
    return ok ? n : -1;
}

bool releaseLaunchLink(const LaunchIo &io, const QString &device, const QString &launchId, bool lost)
{
    QString why;
    if (lost) {
        why = u"its proxy is gone, so nothing can use it"_s;
    } else {
        bool known = false;
        const QStringList left = launchProcs(io, launchId, &known);
        if (!known) {
            logDeviceEvent(io.container, device, u"kept"_s, u"could not check whether processes of the launch still run"_s);
            return false;
        }
        if (!left.isEmpty()) {
            logDeviceEvent(io.container, device, u"kept"_s, u"%1 process(es) of the launch still run and use it"_s.arg(left.size()));
            return false;
        }
        why = u"the launch ended and no process of it is left"_s;
    }
    QString err;
    if (!io.removeDevice(device, &err)) {
        logDeviceEvent(io.container, device, u"removal failed"_s, why + u" ("_s + err + u")"_s);
        return false;
    }
    logDeviceEvent(io.container, device, u"removed"_s, why);
    return true;
}

} // namespace TaosAppGroups
