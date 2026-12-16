// SPDX-License-Identifier: AGPL-3.0-or-later
// Each launch of an app in a group gets its own display link (tsk-gs4un5). The compositor's "not responding, Terminate"
// kills the pid on the far end of the Wayland socket, which for an app in a group is the incus proxy, not the app. With
// one proxy per group that took out every window of the group. These tests drive the real CLI (`taos-appgroups run`)
// against the fake incus: a stand-in forkproxy per proxy device, and an app that needs its proxy and keeps running.
// Deleting a stand-in proxy is the compositor's kill. No real container is touched.
#include <QCryptographicHash>
#include <QDir>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QTemporaryDir>
#include <QtTest>

#include <memory>
#include <unistd.h>

using namespace Qt::StringLiterals;

namespace {
// generous: the fake incus is a shell and python script, and a loaded build machine can be slow to start them
constexpr int kWait = 30000;
QByteArray readAll(const QString &p)
{
    QFile f(p);
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
}
void writeFile(const QString &p, const QByteArray &d)
{
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY(f.open(QIODevice::WriteOnly));
    f.write(d);
}
// A test app: no grants, one apt package, its own binary. Two of them share the default group.
QByteArray manifest(const QString &id)
{
    return QStringLiteral("{\"schema\":1,\"kind\":\"container-desktop-app\",\"id\":\"%1\",\"name\":\"Test %1\",\"version\":\"1\","
                          "\"description\":\"A test app.\",\"publisher\":\"taOS tests\",\"homepage\":\"https://example.org/\","
                          "\"licence\":\"MIT\",\"terms\":{\"note\":\"Test.\",\"url\":\"https://example.org/\"},\"icon\":{\"glyph\":\"app\"},\"categories\":[\"Utility\"],\"arch\":[\"amd64\",\"arm64\"],"
                          "\"recipe\":[{\"op\":\"apt-install\",\"packages\":[\"%1\"]}],\"binary\":\"/usr/bin/%1\","
                          "\"launch\":{\"argv\":[\"/usr/bin/%1\"],\"env\":{}},\"window\":{\"app_id\":\"%1\"},\"grants\":{}}").arg(id).toUtf8();
}
} // namespace

class TstLaunchDisplay : public QObject
{
    Q_OBJECT
    QTemporaryDir m_tmp;
    QString fakeDir, dataDir, procDir, rt;

    QProcessEnvironment env(const QMap<QString, QString> &extra = {}) const
    {
        QProcessEnvironment e = QProcessEnvironment::systemEnvironment();
        e.insert(u"TAOS_APPGROUPS_INCUS"_s, QStringLiteral(FAKE_INCUS));
        e.insert(u"FAKE_DIR"_s, fakeDir);
        e.insert(u"FAKE_OWNER"_s, QString::number(::getuid()));
        e.insert(u"FAKE_TRACK_DEVICES"_s, u"1"_s);
        e.insert(u"FAKE_APP_HOLD"_s, u"1"_s);
        e.insert(u"FAKE_PROC"_s, procDir);
        e.insert(u"TAOS_APPGROUPS_PROXY_PROC"_s, procDir);
        e.insert(u"TAOS_APPGROUPS_SUPERVISE_MS"_s, u"100"_s);
        e.insert(u"TAOS_APPGROUPS_DATA"_s, dataDir);
        e.insert(u"TAOS_APPGROUPS_CATALOG"_s, m_tmp.path() + u"/cat"_s);
        e.insert(u"TAOS_APPGROUPS_SESSION_DIR"_s, m_tmp.path() + u"/session-dir"_s);
        e.insert(u"TAOS_APPGROUPS_OWNER_DIR"_s, m_tmp.path() + u"/owner"_s);
        e.insert(u"TAOS_APPGROUPS_EXEC"_s, u"/stable/bin/taos-appgroups"_s);
        e.insert(u"TAOS_APPGROUPS_DRI_DIR"_s, m_tmp.path() + u"/dri"_s);
        e.insert(u"XDG_DATA_HOME"_s, m_tmp.path() + u"/xdg"_s);
        e.insert(u"XDG_CONFIG_HOME"_s, m_tmp.path() + u"/config"_s);
        e.insert(u"HOME"_s, m_tmp.path() + u"/home"_s);
        e.insert(u"INCUS_SOCKET"_s, u"/nonexistent"_s);
        e.insert(u"XDG_RUNTIME_DIR"_s, rt);
        e.insert(u"WAYLAND_DISPLAY"_s, u"wayland-test"_s);
        e.remove(u"TAOS_OWNER_NONCE"_s);
        for (auto it = extra.begin(); it != extra.end(); ++it)
            e.insert(it.key(), it.value());
        return e;
    }
    int cli(const QStringList &args, const QMap<QString, QString> &extra = {})
    {
        QProcess p;
        p.setProcessEnvironment(env(extra));
        p.start(QStringLiteral(APPGROUPS_CLI), args);
        p.waitForFinished(30000);
        return p.exitCode();
    }
    // `taos-appgroups run <id>` in the background, as the launcher starts it
    std::unique_ptr<QProcess> launch(const QString &id, const QMap<QString, QString> &extra = {})
    {
        auto p = std::make_unique<QProcess>();
        p->setProcessEnvironment(env(extra));
        p->start(QStringLiteral(APPGROUPS_CLI), {u"--json"_s, u"run"_s, id});
        return p;
    }
    QString appsDir() const { return fakeDir + u"/apps"_s; }
    QJsonObject running(const QString &id) const
    {
        return QJsonDocument::fromJson(readAll(appsDir() + u"/"_s + id + u".json"_s)).object();
    }
    bool isRunning(const QString &id) const { return QFileInfo::exists(appsDir() + u"/"_s + id + u".json"_s); }
    QString calls() const { return QString::fromUtf8(readAll(fakeDir + u"/calls.log"_s)); }
    // the stand-in forkproxy serving a device, or empty
    QString proxyOf(const QString &device) const
    {
        for (const QString &n : QDir(procDir).entryList(QDir::Dirs | QDir::NoDotAndDotDot)) {
            const QList<QByteArray> argv = readAll(procDir + u"/"_s + n + u"/cmdline"_s).split('\0');
            for (const QByteArray &a : argv)
                if (a.startsWith("unix:") && a.endsWith("/" + device.toUtf8()))
                    return n;
        }
        return {};
    }
    // what the compositor's Terminate does to the pid it has for the window: the process is gone
    void killProxy(const QString &n) { QVERIFY(!n.isEmpty()); QVERIFY(QDir(procDir + u"/"_s + n).removeRecursively()); }
    void quit(const QString &id) { writeFile(appsDir() + u"/"_s + id + u".quit"_s, "x"); }
    QString sessionHash() const
    {
        const QString sock = rt + u"/wayland-test"_s;
        return QString::fromLatin1(QCryptographicHash::hash(sock.toUtf8(), QCryptographicHash::Sha1).toHex().left(8));
    }
    static QJsonObject lastJson(QProcess &p)
    {
        const QList<QByteArray> lines = p.readAllStandardOutput().trimmed().split('\n');
        return QJsonDocument::fromJson(lines.last()).object();
    }
    // start testa and testb in one group and wait until both show a window
    void startBoth(std::unique_ptr<QProcess> *a, std::unique_ptr<QProcess> *b)
    {
        *a = launch(u"testa"_s);
        QTRY_VERIFY_WITH_TIMEOUT(isRunning(u"testa"_s), kWait);
        *b = launch(u"testb"_s);
        QTRY_VERIFY2_WITH_TIMEOUT(isRunning(u"testb"_s), qPrintable(calls()), kWait);
    }
    static void stop(std::unique_ptr<QProcess> &p)
    {
        if (p && p->state() != QProcess::NotRunning) {
            p->kill();
            p->waitForFinished(5000);
        }
    }

private slots:
    void initTestCase()
    {
        fakeDir = m_tmp.path() + u"/fake"_s;
        dataDir = m_tmp.path() + u"/data"_s;
        procDir = m_tmp.path() + u"/proc"_s;
        rt = m_tmp.path() + u"/rt"_s;
        writeFile(rt + u"/wayland-test"_s, "x");
        writeFile(m_tmp.path() + u"/cat/testa.json"_s, manifest(u"testa"_s));
        writeFile(m_tmp.path() + u"/cat/testb.json"_s, manifest(u"testb"_s));
        QDir().mkpath(m_tmp.path() + u"/dri"_s);
        QDir().mkpath(m_tmp.path() + u"/home"_s);
    }
    // an app a failing run left behind (the frozen app of the old code) is told to quit, so it never leaks into the next test
    void cleanup()
    {
        quit(u"testa"_s);
        quit(u"testb"_s);
        QTest::qWait(300);
    }
    void init()
    {
        QDir(fakeDir).removeRecursively();
        QDir(dataDir).removeRecursively();
        QDir(procDir).removeRecursively();
        QDir().mkpath(fakeDir);
        QDir().mkpath(procDir);
        writeFile(fakeDir + u"/list.json"_s,
                  u"[{\"name\":\"user-apps\",\"status\":\"Running\",\"config\":{\"user.taos.kind\":\"app-group\",\"user.taos.group\":\"default\",\"user.taos.owner\":\"%1\"},\"devices\":{}}]"_s
                      .arg(::getuid()).toUtf8());
        QCOMPARE(cli({u"install"_s, u"testa"_s}), 0);
        QCOMPARE(cli({u"install"_s, u"testb"_s}), 0);
    }

    // Two apps of one group never share a display link: each launch has its own proxy device.
    void eachLaunchGetsItsOwnDisplayLink()
    {
        std::unique_ptr<QProcess> a, b;
        startBoth(&a, &b);
        const QString devA = running(u"testa"_s).value(u"device"_s).toString(), devB = running(u"testb"_s).value(u"device"_s).toString();
        QVERIFY2(devA.startsWith(u"wl-"_s + sessionHash()) && devB.startsWith(u"wl-"_s + sessionHash()), qPrintable(devA + u" "_s + devB));
        QVERIFY2(devA != devB, qPrintable(u"both apps use the display link "_s + devA));
        QVERIFY2(proxyOf(devA) != proxyOf(devB), "each link is its own proxy process");
        quit(u"testa"_s);
        quit(u"testb"_s);
        QVERIFY(a->waitForFinished(kWait) && b->waitForFinished(kWait));
    }

    // The compositor kills the pid it has for a frozen window: that launch's proxy. Only that app is ended (inside the
    // group, by its launch marker); the other app keeps its window and its proxy, and nothing of it is touched.
    void aKilledDisplayLinkEndsOnlyItsOwnApp()
    {
        std::unique_ptr<QProcess> a, b;
        startBoth(&a, &b);
        const QJsonObject ra = running(u"testa"_s), rb = running(u"testb"_s);
        const QString devA = ra.value(u"device"_s).toString(), devB = rb.value(u"device"_s).toString();
        const QString proxyB = proxyOf(devB);
        killProxy(proxyOf(devA));
        const bool ended = a->waitForFinished(kWait);
        if (!ended)
            stop(a);
        // the other app first (the incident: every window of the group died): still running, its own proxy alive and
        // unchanged, its device never touched
        QVERIFY2(proxyOf(devB) == proxyB, "the other app's display link survives the kill");
        QVERIFY(isRunning(u"testb"_s));
        QCOMPARE(b->state(), QProcess::Running);
        QVERIFY2(!calls().contains(u"config device remove user-apps "_s + devB), qPrintable(calls()));
        QVERIFY2(ended, "the app whose display link was killed is ended, not left frozen in the group");
        QCOMPARE(a->exitCode(), 1);
        const QJsonObject out = lastJson(*a);
        QCOMPARE(out.value(u"terminated"_s).toString(), u"display_link_lost"_s);
        QVERIFY2(!ra.value(u"launch"_s).toString().isEmpty(), "the app carries its launch marker");
        QVERIFY2(calls().contains(u"taos-launch-kill "_s + ra.value(u"launch"_s).toString()), qPrintable(calls()));
        QVERIFY2(!calls().contains(u"taos-launch-kill "_s + rb.value(u"launch"_s).toString()), qPrintable(calls()));
        QVERIFY2(calls().contains(u"config device remove user-apps "_s + devA), "the dead link is removed");
        QVERIFY2(QString::fromUtf8(readAll(dataDir + u"/logs/devices.log"_s)).contains(devA + u" display link lost: "_s), "the event is logged");
        quit(u"testb"_s);
        QVERIFY(b->waitForFinished(kWait));
    }

    // A kill that lands before the watch's first check is still a loss: the proxy was seen when the device was added,
    // before the app started, so it is never taken for a proxy that was never there (which would leave the app frozen).
    void aKillBeforeTheFirstCheckStillEndsTheApp()
    {
        auto a = launch(u"testa"_s, {{u"TAOS_APPGROUPS_SUPERVISE_MS"_s, u"2000"_s}});
        QTRY_VERIFY_WITH_TIMEOUT(isRunning(u"testa"_s), kWait);
        killProxy(proxyOf(running(u"testa"_s).value(u"device"_s).toString()));
        const bool ended = a->waitForFinished(kWait);
        if (!ended)
            stop(a);
        QVERIFY2(ended, "the app is ended even though its proxy died before the first check");
        QCOMPARE(lastJson(*a).value(u"terminated"_s).toString(), u"display_link_lost"_s);
    }

    // After the kill the app starts again at once, on a fresh link (the old one refused every relaunch).
    void aRelaunchAfterTheKillGetsAFreshDisplayLink()
    {
        std::unique_ptr<QProcess> a, b;
        startBoth(&a, &b);
        const QJsonObject first = running(u"testa"_s);
        const QString devA = first.value(u"device"_s).toString();
        killProxy(proxyOf(devA));
        if (!a->waitForFinished(kWait))
            stop(a);
        QFile::remove(appsDir() + u"/testa.refused"_s);
        auto again = launch(u"testa"_s);
        const auto relaunched = [&] { return isRunning(u"testa"_s) && running(u"testa"_s).value(u"pid"_s) != first.value(u"pid"_s); };
        QTRY_VERIFY2_WITH_TIMEOUT(relaunched() || QFileInfo::exists(appsDir() + u"/testa.refused"_s), "the relaunch got somewhere", kWait);
        QVERIFY2(relaunched(), qPrintable(u"the relaunch was refused: "_s + QString::fromUtf8(readAll(appsDir() + u"/testa.refused"_s))));
        QVERIFY(running(u"testa"_s).value(u"device"_s).toString() != devA);
        QVERIFY(!proxyOf(running(u"testa"_s).value(u"device"_s).toString()).isEmpty());
        quit(u"testa"_s);
        quit(u"testb"_s);
        QVERIFY(again->waitForFinished(kWait) && b->waitForFinished(kWait));
    }

    // A launch removes its own link when it ends, unless processes of that launch still run (they keep their display);
    // a later launch removes such a link once its launch is over and nothing of it runs any more.
    void aLaunchRemovesItsOwnLinkWhenNothingOfItRuns()
    {
        auto a = launch(u"testa"_s);
        QTRY_VERIFY_WITH_TIMEOUT(isRunning(u"testa"_s), kWait);
        const QString dev1 = running(u"testa"_s).value(u"device"_s).toString();
        quit(u"testa"_s);
        QVERIFY(a->waitForFinished(kWait));
        QCOMPARE(a->exitCode(), 0);
        QVERIFY2(calls().contains(u"config device remove user-apps "_s + dev1), qPrintable(calls()));
        QVERIFY2(proxyOf(dev1).isEmpty(), "its proxy is gone with it");

        auto a2 = launch(u"testa"_s, {{u"FAKE_LAUNCH_LEFT"_s, u"1"_s}});
        QTRY_VERIFY_WITH_TIMEOUT(isRunning(u"testa"_s), kWait);
        const QString dev2 = running(u"testa"_s).value(u"device"_s).toString();
        quit(u"testa"_s);
        QVERIFY(a2->waitForFinished(kWait));
        QVERIFY2(!calls().contains(u"config device remove user-apps "_s + dev2), "a link still in use by its launch stays");
        QVERIFY(!proxyOf(dev2).isEmpty());

        auto b = launch(u"testb"_s);   // its launch is over and nothing of it runs now: the next launch removes it
        QTRY_VERIFY_WITH_TIMEOUT(isRunning(u"testb"_s), kWait);
        QVERIFY2(calls().contains(u"config device remove user-apps "_s + dev2), qPrintable(calls()));
        quit(u"testb"_s);
        QVERIFY(b->waitForFinished(kWait));
    }
};

QTEST_GUILESS_MAIN(TstLaunchDisplay)
#include "tst_launchdisplay.moc"
