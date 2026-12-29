// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Fakes for everything the system menu does to the machine: nothing is run, asked or ended, only recorded.
#include <QHash>
#include <QPair>
#include <QSet>
#include <QStringList>
#include <QTemporaryDir>

#include "systemmenu.h"

// A pid no Linux process can have (above pid_max), for windows in tests.
constexpr qint64 kFakePid = 5000001;

struct FakeSystem {
    QTemporaryDir dir;
    QSet<QString> present;
    QList<QPair<QString, QStringList>> launched;
    bool launchOk = true;
    QStringList commands;                             // "program args", in order
    QHash<QString, QPair<int, QByteArray>> outputs;   // what a command answers; unknown commands fail
    QHash<QString, std::function<void()>> held;       // commands that have not answered yet
    QSet<QString> slow;
    QSet<QString> sessionNames;
    QStringList sessionCalls;
    bool sessionOk = true;
    QHash<QString, Login1Reply> login1;               // by method; missing: login1 is not there
    QStringList login1Calls;
    QHash<qint64, ProcessInfo> processes;
    QList<qint64> killed;
    qint64 clock = 1'800'000'000'000;

    static Login1Reply says(const QString &value) { return {true, true, value, {}}; }
    static Login1Reply errs(const QString &error) { return {true, false, {}, error}; }
    static ProcessInfo process(quint64 start, qint64 uid, const QString &name) { return {true, start, uid, {name}}; }

    int count(const QString &command) const { return int(commands.count(command)); }

    SystemMenu::Deps deps() {
        SystemMenu::Deps d;
        d.programExists = [this](const QString &name) { return present.contains(name); };
        d.launch = [this](const QString &prog, const QStringList &args) {
            launched.append({prog, args});
            return launchOk;
        };
        d.runCommand = [this](const QString &prog, const QStringList &args,
                              std::function<void(int, const QByteArray &)> done) {
            const QString key = (QStringList{prog} + args).join(QLatin1Char(' '));
            commands << key;
            const auto answer = [this, key, done] {
                const auto res = outputs.value(key, {-1, {}});
                done(res.first, res.second);
            };
            if (slow.contains(key)) held.insert(key, answer);
            else answer();
        };
        d.sessionService = [this](const QString &name) { return sessionNames.contains(name); };
        d.sessionCall = [this](const QString &service, const QString &, const QString &, const QString &method,
                               std::function<void(bool)> done) {
            sessionCalls << service + QLatin1Char('.') + method;
            done(sessionOk);
        };
        d.login1Call = [this](const QString &method, const QVariantList &, int,
                              std::function<void(const Login1Reply &)> done) {
            login1Calls << method;
            done(login1.value(method));
        };
        d.processInfo = [this](qint64 pid) { return processes.value(pid); };
        d.killProcess = [this](qint64 pid) {
            killed << pid;
            return true;
        };
        d.now = [this] { return clock; };
        d.ownUid = 1000;
        d.ownPid = kFakePid + 999;
        d.sessionId = QStringLiteral("7");
        d.hasSwaySocket = true;
        d.recentXbelPath = dir.filePath(QStringLiteral("recently-used.xbel"));
        d.dockSocketPath = dir.filePath(QStringLiteral("dock.sock"));
        d.updateCachePath = dir.filePath(QStringLiteral("cache/update.json"));
        d.relistMs = 20;
        d.hungAfterMs = 120;
        d.accountWaitMs = 100;
        return d;
    }

    // One open window of this person's, as taos-window lists it.
    void openWindow(int id, qint64 pid, const QString &title, const QString &name = QStringLiteral("editor")) {
        present.insert(QStringLiteral("taos-window"));
        outputs[QStringLiteral("taos-window list --json")] = {0,
            QStringLiteral("[{\"id\":%1,\"app_id\":\"%2\",\"title\":\"%3\",\"pid\":%4}]")
                .arg(id).arg(name, title).arg(pid).toUtf8()};
        outputs[QStringLiteral("taos-window close %1").arg(id)] = {0, {}};
        processes[pid] = process(4242, 1000, name);
    }
    void noWindows() { outputs[QStringLiteral("taos-window list --json")] = {0, "[]"}; }
};
