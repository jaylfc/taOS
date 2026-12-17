// SPDX-License-Identifier: AGPL-3.0-or-later
// One display link per launch (tsk-gs4un5). On Wayland the compositor knows a client only by the peer credentials of
// its socket. For an app in a group that peer is the incus forkproxy of the group's proxy device, so KWin's "not
// responding, Terminate" (kwin_killer_helper: SIGABRT, then SIGKILL, to that pid) killed the proxy, and with one proxy
// per group every window of the group went with it. Each launch now gets its own proxy device; `run` watches that
// proxy, and when it is gone while the app runs it ends exactly that launch inside the group (its processes carry the
// launch marker) and removes the dead device. Not API: used by Engine::run.
#pragma once
#include <QJsonObject>
#include <QString>
#include <QStringList>

#include <functional>

namespace TaosAppGroups {

// The environment variable every process of one launch carries inside the group: the launch's marker.
constexpr const char *kLaunchEnv = "TAOS_APPGROUPS_LAUNCH";

// A fresh launch id (8 hex characters) and the name of its Wayland proxy device: wl-<session hash>-<launch id>.
QString newLaunchId();
QString launchDisplayDevice(const QString &sessionHash, const QString &launchId);
// The launch id of a per-launch device name, or empty for any other device (the group's wl-<hash>, pa-<hash>).
QString launchIdOf(const QString &device);

// Shell scripts run as root inside the group, argument 1 the launch id. The first prints the pids of the processes
// that carry the launch's marker; the second SIGKILLs them (a stopped or hung app never acts on SIGTERM) and prints how
// many. Both scan /proc/*/environ for the exact line TAOS_APPGROUPS_LAUNCH=<id>, nothing else.
QString launchProcsScript();
QString launchKillScript();

// The host's forkproxy that listens on `listen` (the device's listen= value without "unix:"), found in the process
// table. Returns its pid, 0 when there is none, -1 when the table cannot be read (unknown is not dead).
// TAOS_APPGROUPS_PROXY_PROC redirects the table for tests.
qint64 findDisplayProxy(const QString &listen);

// Watches one launch's proxy. Lost only after it was seen alive and then missing on two checks in a row; a proxy that
// was never seen within the grace period is Unknown for good, and an unreadable table is Unknown: neither ends the app.
class ProxyWatch
{
public:
    enum State { Starting, Alive, Lost, Unknown };
    explicit ProxyWatch(const QString &listen, int graceMs = 10000) : m_listen(listen), m_graceMs(graceMs) {}
    State poll(qint64 elapsedMs);
    qint64 lastPid() const { return m_pid; }
    // The proxy was seen alive and its pid is now gone (checked once, now): for the moment the app has just exited.
    bool goneNow() const;

private:
    QString m_listen;
    int m_graceMs;
    State m_state = Starting;
    int m_missing = 0;
    qint64 m_pid = 0;
};

// The poll interval of the watch (TAOS_APPGROUPS_SUPERVISE_MS, default 1000 ms).
int superviseIntervalMs();

// This process as a launch's supervisor ({pid, start} from /proc/self/stat), and whether a recorded one still runs
// (same pid AND same start time, so a reused pid is never taken for it).
QString selfStartTime();
bool supervisorAlive(qint64 pid, const QString &start);

// What the launch helpers need from the engine: a command inside the group (as root, its output in *out) and the removal
// of one of the group's devices. The caller holds the group's device lock around sweep and release.
struct LaunchIo {
    QString container;
    std::function<bool(const QStringList &argv, QString *out)> exec;
    std::function<bool(const QString &device, QString *err)> removeDevice;
};

// The record of a per-launch device in sessions/<ct>.json: who made it, for which app, and which process watches it.
QJsonObject launchRecordFields(const QString &launchId, const QString &appId);

// Per-launch devices whose launch is over: the supervisor that made them no longer runs and no process of the launch
// is left in the group. Removed (and their records dropped, *changed set). A device whose launch still has processes, or
// whose check fails, is kept: unknown is never taken for dead.
void sweepLaunchLinks(const LaunchIo &io, QJsonObject &records, const QJsonObject &devices, bool *changed);

// Ends one launch inside the group: SIGKILL to every process with its marker. Returns how many were killed, -1 when the
// command failed.
int terminateLaunch(const LaunchIo &io, const QString &launchId);

// How many processes of the launch are still in the group, -1 when that cannot be checked.
int launchProcessesLeft(const LaunchIo &io, const QString &launchId);

// After the launch: its device goes when the link was lost (the proxy is dead, nothing can use it) or when no process of
// the launch is left; otherwise it stays for the processes that still use it (a later launch sweeps it). Logs why.
// Returns true when the device was removed (the caller drops its record).
bool releaseLaunchLink(const LaunchIo &io, const QString &device, const QString &launchId, bool lost);

} // namespace TaosAppGroups
