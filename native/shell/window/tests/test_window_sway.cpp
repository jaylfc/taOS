// SPDX-License-Identifier: AGPL-3.0-or-later
// Integration: the real taos-window against a real (headless) sway, with real Wayland client windows.
// Needs a sway binary: $TAOS_TEST_SWAY, else `sway` on PATH ($TAOS_TEST_SWAY_LIBS adds library directories for
// an unpacked one). Without sway the test is skipped with a message (exit status 77).
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QtTest>
#include <csignal>

#include "core/desktopmodes.h"
#include "core/swayconn.h"
#include "core/windowmodel.h"
#include "core/windowops.h"

using namespace TaosWin;

class TestWindowSway : public QObject {
    Q_OBJECT
    QTemporaryDir m_dir;
    QProcessEnvironment m_env;
    QProcess m_sway;
    QString m_sock, m_swayBin;
    QList<QProcess *> m_clients;
    bool m_ready = false;
    bool m_hasBar = false;
    QList<QProcess *> m_daemons;   // started by startDaemon: stopped after every test, even one that failed half way
    bool m_dirtyOutput = false;
    bool m_daemon = false;     // a mode-daemon runs: it settles a new window for up to a second, so wait before moving one

    // ---- helpers -----------------------------------------------------------------------------------
    QString runCli(const QStringList &args, int *code = nullptr, int timeoutMs = 10000) {
        QProcess p;
        p.setProcessEnvironment(m_env);
        p.start(QStringLiteral(TAOS_WINDOW_BIN), args);
        if (!p.waitForFinished(timeoutMs)) { p.kill(); p.waitForFinished(); if (code) *code = -1; return QStringLiteral("TIMEOUT"); }
        if (code) *code = p.exitCode();
        return QString::fromUtf8(p.readAllStandardOutput()) + QString::fromUtf8(p.readAllStandardError());
    }
    bool cli(const QStringList &args) {
        int code = -1;
        const QString out = runCli(args, &code);
        if (code != 0) qWarning("taos-window %s -> %d: %s", qPrintable(args.join(QLatin1Char(' '))), code, qPrintable(out));
        return code == 0;
    }
    QJsonArray listJson() {
        int code = -1;
        QProcess p;
        p.setProcessEnvironment(m_env);
        p.start(QStringLiteral(TAOS_WINDOW_BIN), {QStringLiteral("list"), QStringLiteral("--json")});
        p.waitForFinished(10000);
        code = p.exitCode();
        if (code != 0) return {};
        return QJsonDocument::fromJson(p.readAllStandardOutput()).array();
    }
    QJsonObject win(int id) {
        for (const QJsonValue &v : listJson()) if (v.toObject().value(QLatin1String("id")).toInt() == id) return v.toObject();
        return {};
    }
    QJsonObject winByApp(const QString &app) {
        for (const QJsonValue &v : listJson()) if (v.toObject().value(QLatin1String("app_id")).toString() == app) return v.toObject();
        return {};
    }
    template <class F> bool waitFor(F f, int ms = 8000) {
        QElapsedTimer t; t.start();
        while (t.elapsed() < ms) { if (f()) return true; QTest::qWait(80); }
        return f();
    }
    // The raw tree, straight from sway (not through taos-window).
    Tree rawTree() {
        SwayConnection c; QByteArray j; Tree t;
        if (c.open(m_sock) && c.request(Ipc::GetTree, {}, &j)) parseTree(j, &t);
        return t;
    }
    QByteArray swaymsg(const QString &cmd) {
        SwayConnection c; QByteArray r;
        if (c.open(m_sock)) c.request(Ipc::RunCommand, cmd.toUtf8(), &r);
        return r;
    }
    // The raw sway node of a window (rect, window_rect, fullscreen_mode, floating, ...) and the output's rectangle.
    static QJsonObject findNode(const QJsonObject &n, int id) {
        if (n.value(QLatin1String("id")).toInt() == id && n.contains(QLatin1String("shell"))) return n;
        for (const char *k : {"nodes", "floating_nodes"})
            for (const QJsonValue &c : n.value(QLatin1String(k)).toArray()) {
                const QJsonObject r = findNode(c.toObject(), id);
                if (!r.isEmpty()) return r;
            }
        return {};
    }
    QJsonObject swayTree() {
        SwayConnection c; QByteArray j;
        if (c.open(m_sock) && c.request(Ipc::GetTree, {}, &j)) return QJsonDocument::fromJson(j).object();
        return {};
    }
    QJsonObject node(int id) { return findNode(swayTree(), id); }
    static QRect rectOfJson(const QJsonValue &v) {
        const QJsonObject o = v.toObject();
        return QRect(o.value(QLatin1String("x")).toInt(), o.value(QLatin1String("y")).toInt(), o.value(QLatin1String("width")).toInt(), o.value(QLatin1String("height")).toInt());
    }
    QRect outputRect() {
        SwayConnection c; QByteArray j;
        if (c.open(m_sock) && c.request(Ipc::GetOutputs, {}, &j))
            for (const QJsonValue &v : QJsonDocument::fromJson(j).array())
                if (v.toObject().value(QLatin1String("name")).toString() == QLatin1String("HEADLESS-1")) return rectOfJson(v.toObject().value(QLatin1String("rect")));
        return {};
    }
    // A client window of ours by app id, floating at a known place; returns its sway container id.
    int floatingWindow(const QString &appId, const QRect &at, const QString &workspace = QString()) {
        startClient(appId, appId);
        if (!waitFor([&] { return !winByApp(appId).isEmpty(); })) return 0;
        const int id = winByApp(appId).value(QLatin1String("id")).toInt();
        if (m_daemon) QTest::qWait(1300);
        swaymsg(QStringLiteral("[con_id=%1] floating enable, resize set %2 %3, move absolute position %4 %5").arg(id).arg(at.width()).arg(at.height()).arg(at.x()).arg(at.y()));
        waitFor([&] { return rawTree().find(id) && rawTree().find(id)->rect == at; }, 3000);
        // (a floating window moved by position lands on the shown workspace: send it to its space after placing it)
        if (!workspace.isEmpty()) swaymsg(QStringLiteral("[con_id=%1] move container to workspace \"%2\"").arg(id).arg(workspace));
        return id;
    }
    // A client that behaves like a real toolkit (see dummywindow.cpp for the DUMMY options): late resizes, maximise requests, a second map.
    QProcess *startClient(const QString &appId, const QString &title, const QString &dummy, const QSize &size = QSize(300, 200)) {
        auto *p = new QProcess(this);
        QProcessEnvironment e = m_env;
        e.insert(QStringLiteral("QT_QPA_PLATFORM"), QStringLiteral("wayland"));
        e.insert(QStringLiteral("WAYLAND_DISPLAY"), QStringLiteral("wayland-1"));
        e.insert(QStringLiteral("DUMMY"), dummy);
        p->setProcessEnvironment(e);
        p->start(QStringLiteral(TAOS_WINDOW_DUMMY), {appId, title, QString::number(size.width()), QString::number(size.height())});
        m_clients << p;
        return p;
    }
    QProcess *startClient(const QString &appId, const QString &title) {
        auto *p = new QProcess(this);
        QProcessEnvironment e = m_env;
        e.insert(QStringLiteral("QT_QPA_PLATFORM"), QStringLiteral("wayland"));
        e.insert(QStringLiteral("WAYLAND_DISPLAY"), QStringLiteral("wayland-1"));
        p->setProcessEnvironment(e);
        p->start(QStringLiteral(TAOS_WINDOW_DUMMY), {appId, title});
        m_clients << p;
        return p;
    }

private slots:
    void initTestCase() {
        QString sway = qEnvironmentVariable("TAOS_TEST_SWAY");
        if (sway.isEmpty()) sway = QStandardPaths::findExecutable(QStringLiteral("sway"));
        if ((sway.isEmpty() || !QFile::exists(sway)) && qEnvironmentVariable("TAOS_TEST_REQUIRE_SWAY") == QLatin1String("1"))
            QFAIL("no sway binary and TAOS_TEST_REQUIRE_SWAY=1: this environment must run the integration test");
        if (sway.isEmpty() || !QFile::exists(sway))
            QSKIP("SKIPPED: no sway binary (set TAOS_TEST_SWAY or install sway); the integration test needs a real compositor");
        m_swayBin = sway;
        QVERIFY(m_dir.isValid());
        const QString rt = m_dir.path() + QStringLiteral("/rt");
        QVERIFY(QDir().mkpath(rt));
        QFile::setPermissions(rt, QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
        m_env = QProcessEnvironment::systemEnvironment();
        m_env.insert(QStringLiteral("XDG_RUNTIME_DIR"), rt);
        m_env.insert(QStringLiteral("WLR_BACKENDS"), QStringLiteral("headless"));
        // pixman for plain sway; the carried swayfx needs GLES: set WLR_RENDERER (and WLR_RENDER_DRM_DEVICE) to use it.
        if (!m_env.contains(QStringLiteral("WLR_RENDERER"))) m_env.insert(QStringLiteral("WLR_RENDERER"), QStringLiteral("pixman"));
        m_env.insert(QStringLiteral("WLR_LIBINPUT_NO_DEVICES"), QStringLiteral("1"));
        m_env.insert(QStringLiteral("TAOS_DESKTOP_CONFIG"), m_dir.path() + QStringLiteral("/desktop.json"));
        m_env.insert(QStringLiteral("TAOS_WINDOW_GEOMETRY"), m_dir.path() + QStringLiteral("/window-geometry.json"));
        m_env.insert(QStringLiteral("LC_ALL"), QStringLiteral("C.UTF-8"));
        m_env.remove(QStringLiteral("WAYLAND_DISPLAY"));
        m_env.remove(QStringLiteral("SWAYSOCK"));
        const QString libs = qEnvironmentVariable("TAOS_TEST_SWAY_LIBS");
        if (!libs.isEmpty())
            m_env.insert(QStringLiteral("LD_LIBRARY_PATH"), libs + QLatin1Char(':') + m_env.value(QStringLiteral("LD_LIBRARY_PATH")));
        // The config: what the session ships (border pixel) plus the real snippet, validated by sway itself.
        const QString cfg = m_dir.path() + QStringLiteral("/config");
        QFile f(cfg);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("default_border pixel 1\ndefault_floating_border pixel 1\n");
        // A window with a sway title bar, like the ones taos-frame frames; and a bar on top, so the usable area is
        // smaller than the output (a swaybar is a layer-shell client reserving space, as the taOS bar does).
        f.write("font pango:monospace 11\nfor_window [app_id=\"^taos\\.test\\.bar\"] border normal 1\n");
        const QString swaybar = QFileInfo(sway).absolutePath() + QStringLiteral("/swaybar");
        m_hasBar = QFile::exists(swaybar);
        if (m_hasBar) f.write(QByteArray("bar {\n  swaybar_command ") + swaybar.toUtf8() + "\n  position top\n  mode dock\n}\n");
        f.write(QByteArray("include ") + QStringLiteral(TAOS_WINDOW_SNIPPET).toUtf8() + "\n");
        f.close();
        QProcess check;
        check.setProcessEnvironment(m_env);
        check.start(sway, {QStringLiteral("-C"), QStringLiteral("-c"), cfg});
        QVERIFY(check.waitForFinished(15000));
        const QString checkOut = QString::fromUtf8(check.readAllStandardOutput() + check.readAllStandardError());
        QVERIFY2(check.exitCode() == 0, qPrintable(QStringLiteral("sway rejected 46-taos-window.conf: ") + checkOut));
        QVERIFY2(!checkOut.contains(QLatin1String("rror")), qPrintable(checkOut));

        m_sway.setProcessEnvironment(m_env);
        m_sway.start(sway, {QStringLiteral("-c"), cfg});
        QVERIFY2(m_sway.waitForStarted(), "sway did not start");
        QVERIFY(waitFor([&] {
            const QStringList socks = QDir(rt).entryList({QStringLiteral("sway-ipc.*.sock")}, QDir::System | QDir::Files);
            if (socks.isEmpty() || !QFile::exists(rt + QStringLiteral("/wayland-1"))) return false;
            m_sock = rt + QLatin1Char('/') + socks.first();
            return true;
        }, 15000));
        m_env.insert(QStringLiteral("SWAYSOCK"), m_sock);
        // taos-window needs `swaymsg`-free access only, but Qt clients need the compositor up.
        m_ready = true;
    }

    // After every test: no helper and no setting of the session left behind for the next one.
    void cleanup() {
        for (QProcess *d : std::as_const(m_daemons)) { d->kill(); d->waitForFinished(2000); delete d; }
        m_daemons.clear();
        m_daemon = false;
        if (!m_ready) return;
        // (windows are not closed here: the first tests hand theirs on to the next ones)
        if (m_dirtyOutput) {   // a test that changed the bar or the scale
            swaymsg(QStringLiteral("bar bar-0 mode dock"));
            swaymsg(QStringLiteral("output HEADLESS-1 scale 1"));
            swaymsg(QStringLiteral("workspace 1"));
            m_dirtyOutput = false;
        }
    }

    void cleanupTestCase() {
        for (QProcess *p : std::as_const(m_clients)) { p->terminate(); if (!p->waitForFinished(2000)) p->kill(); }
        if (m_sway.state() != QProcess::NotRunning) { m_sway.terminate(); if (!m_sway.waitForFinished(4000)) m_sway.kill(); }
    }

    void listSeesTwoWindows() {
        QVERIFY(m_ready);
        QVERIFY2(listJson().isEmpty(), "no windows yet");
        QProcess *a = startClient(QStringLiteral("taos.test.one"), QStringLiteral("One"));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.test.one")).isEmpty(); }));
        QProcess *b = startClient(QStringLiteral("taos.test.two"), QStringLiteral("Two"));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.test.two")).isEmpty(); }));
        Q_UNUSED(a) Q_UNUSED(b)
        const QJsonObject one = winByApp(QStringLiteral("taos.test.one"));
        const QJsonObject two = winByApp(QStringLiteral("taos.test.two"));
        QCOMPARE(one.value(QLatin1String("title")).toString(), QStringLiteral("One"));
        QVERIFY(one.value(QLatin1String("pid")).toInt() > 0);
        QCOMPARE(one.value(QLatin1String("workspace")).toString(), QStringLiteral("1"));
        QVERIFY(!one.value(QLatin1String("minimised")).toBool());
        QVERIFY(!one.value(QLatin1String("floating")).toBool());
        QCOMPARE(one.value(QLatin1String("output")).toString(), QStringLiteral("HEADLESS-1"));
        QStringList keys = one.keys();
        keys.sort();
        QCOMPARE(keys, QStringList({"app_id", "floating", "focused", "full_size", "fullscreen", "id", "minimised", "output", "pid", "title", "workspace"}));
        QVERIFY(two.value(QLatin1String("focused")).toBool() != one.value(QLatin1String("focused")).toBool());
        // plain-text list works too
        int code = -1;
        QVERIFY(runCli({QStringLiteral("list")}, &code).contains(QLatin1String("taos.test.two")));
        QCOMPARE(code, 0);
        // Make the second window floating at a known place.
        const int idTwo = two.value(QLatin1String("id")).toInt();
        swaymsg(QStringLiteral("[con_id=%1] floating enable, resize set 400 300, move absolute position 200 150").arg(idTwo));
        QVERIFY(waitFor([&] { return win(idTwo).value(QLatin1String("floating")).toBool(); }));
        const Tree t = rawTree();
        QCOMPARE(t.find(idTwo)->rect, QRect(200, 150, 400, 300));
    }

    void minimiseAndRestoreTiled() {
        const int idOne = winByApp(QStringLiteral("taos.test.one")).value(QLatin1String("id")).toInt();
        QVERIFY(idOne > 0);
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return win(idOne).value(QLatin1String("minimised")).toBool(); }));
        // Still listed, still its workspace and tiled-ness; and the state lives in sway as marks.
        QJsonObject w = win(idOne);
        QCOMPARE(w.value(QLatin1String("workspace")).toString(), QStringLiteral("1"));
        QCOMPARE(w.value(QLatin1String("output")).toString(), QStringLiteral("HEADLESS-1"));
        QVERIFY(!w.value(QLatin1String("floating")).toBool());
        const Tree t = rawTree();
        const Window *raw = t.find(idOne);
        QVERIFY(raw && raw->inScratchpad);
        QVERIFY2(raw->marks.contains(QStringLiteral("taos_min_%1").arg(idOne)), qPrintable(raw->marks.join(QLatin1Char(','))));
        QVERIFY(raw->marks.contains(QStringLiteral("taos_ws_%1_1").arg(idOne)));
        // Hidden: not part of any visible workspace.
        // Minimising it again changes nothing.
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(idOne)}));
        QVERIFY(win(idOne).value(QLatin1String("minimised")).toBool());
        // Go to another workspace, then restore from there: it returns to workspace 1.
        swaymsg(QStringLiteral("workspace 2"));
        QVERIFY(waitFor([&] { return rawTree().focusedWorkspace == QStringLiteral("2"); }));
        QVERIFY(cli({QStringLiteral("restore"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return !win(idOne).value(QLatin1String("minimised")).toBool(); }));
        w = win(idOne);
        QCOMPARE(w.value(QLatin1String("workspace")).toString(), QStringLiteral("1"));
        QVERIFY(!w.value(QLatin1String("floating")).toBool());
        QVERIFY(w.value(QLatin1String("focused")).toBool());
        QCOMPARE(rawTree().focusedWorkspace, QStringLiteral("1"));
        const Window *back = rawTree().find(idOne);
        QVERIFY(back && !back->inScratchpad);
        for (const QString &m : back->marks) QVERIFY2(!isOurMark(m), qPrintable(m));   // marks cleaned up
        QVERIFY(!back->fullscreen);
    }

    void minimiseAndRestoreFloating() {
        const int idTwo = winByApp(QStringLiteral("taos.test.two")).value(QLatin1String("id")).toInt();
        const QRect before = rawTree().find(idTwo)->rect;
        QCOMPARE(before, QRect(200, 150, 400, 300));
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(idTwo)}));
        QVERIFY(waitFor([&] { return win(idTwo).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(win(idTwo).value(QLatin1String("floating")).toBool());   // reported as it will come back
        QVERIFY(cli({QStringLiteral("restore"), QStringLiteral("last")}));
        QVERIFY(waitFor([&] { return !win(idTwo).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(win(idTwo).value(QLatin1String("floating")).toBool());
        QCOMPARE(win(idTwo).value(QLatin1String("workspace")).toString(), QStringLiteral("1"));
        QCOMPARE(rawTree().find(idTwo)->rect, before);   // same place, same size
    }

    void restoreLastOrdersByTime() {
        const int idOne = winByApp(QStringLiteral("taos.test.one")).value(QLatin1String("id")).toInt();
        const int idTwo = winByApp(QStringLiteral("taos.test.two")).value(QLatin1String("id")).toInt();
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(idTwo)}));
        QTest::qWait(30);
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return win(idOne).value(QLatin1String("minimised")).toBool() && win(idTwo).value(QLatin1String("minimised")).toBool(); }));
        // Nothing is stranded: both are listed.
        QCOMPARE(listJson().size(), 2);
        QVERIFY(cli({QStringLiteral("restore"), QStringLiteral("last")}));
        QVERIFY(waitFor([&] { return !win(idOne).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(win(idTwo).value(QLatin1String("minimised")).toBool());   // the earlier one is still minimised
        // focus restores a minimised window.
        QVERIFY(cli({QStringLiteral("focus"), QString::number(idTwo)}));
        QVERIFY(waitFor([&] { return !win(idTwo).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(win(idTwo).value(QLatin1String("focused")).toBool());
        // toggle-minimise on the focused window minimises it, and again restores it.
        QVERIFY(cli({QStringLiteral("toggle-minimise"), QStringLiteral("focused")}));
        QVERIFY(waitFor([&] { return win(idTwo).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(cli({QStringLiteral("toggle-minimise"), QString::number(idTwo)}));
        QVERIFY(waitFor([&] { return !win(idTwo).value(QLatin1String("minimised")).toBool(); }));
    }

    void fullSizeTiledReverts() {
        const int idOne = winByApp(QStringLiteral("taos.test.one")).value(QLatin1String("id")).toInt();
        const Tree t0 = rawTree();
        const QRect usable = t0.workspace(QStringLiteral("1"))->rect;
        QVERIFY(!t0.find(idOne)->floating);
        QVERIFY(cli({QStringLiteral("full"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return win(idOne).value(QLatin1String("floating")).toBool(); }));
        const Tree t1 = rawTree();
        QCOMPARE(t1.find(idOne)->rect, usable);
        QVERIFY(t1.find(idOne)->fullSize);
        QVERIFY(!t1.find(idOne)->fullscreen);   // not sway's fullscreen: the bar stays
        QVERIFY(cli({QStringLiteral("full"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return !win(idOne).value(QLatin1String("floating")).toBool(); }));
        const Tree t2 = rawTree();
        QVERIFY(!t2.find(idOne)->fullSize);
        for (const QString &m : t2.find(idOne)->marks) QVERIFY2(!isOurMark(m), qPrintable(m));
    }

    void fullSizeFloatingReverts() {
        const int idTwo = winByApp(QStringLiteral("taos.test.two")).value(QLatin1String("id")).toInt();
        const Tree t0 = rawTree();
        QVERIFY(t0.find(idTwo)->floating);
        const QRect before = t0.find(idTwo)->rect;
        const QRect usable = t0.workspace(QStringLiteral("1"))->rect;
        QVERIFY(cli({QStringLiteral("full"), QString::number(idTwo)}));
        QVERIFY(waitFor([&] { return rawTree().find(idTwo)->rect == usable; }));
        QVERIFY(cli({QStringLiteral("full"), QString::number(idTwo)}));
        QVERIFY(waitFor([&] { return rawTree().find(idTwo)->rect == before; }));
        QVERIFY(win(idTwo).value(QLatin1String("floating")).toBool());
    }

    void fullSizeSurvivesMinimise() {
        const int idTwo = winByApp(QStringLiteral("taos.test.two")).value(QLatin1String("id")).toInt();
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        QVERIFY(cli({QStringLiteral("full"), QString::number(idTwo)}));
        QVERIFY(waitFor([&] { return rawTree().find(idTwo)->rect == usable; }));
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(idTwo)}));
        QVERIFY(waitFor([&] { return win(idTwo).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(cli({QStringLiteral("restore"), QString::number(idTwo)}));
        QVERIFY(waitFor([&] { return !win(idTwo).value(QLatin1String("minimised")).toBool(); }));
        QCOMPARE(rawTree().find(idTwo)->rect, usable);
        QVERIFY(cli({QStringLiteral("full"), QString::number(idTwo)}));   // and it still reverts
        QVERIFY(waitFor([&] { return rawTree().find(idTwo)->rect == QRect(200, 150, 400, 300); }));
    }

    void stateSurvivesTheDeathOfTaosWindow() {
        const int idOne = winByApp(QStringLiteral("taos.test.one")).value(QLatin1String("id")).toInt();
        // A long-lived `subscribe` is running while we minimise, and is then killed with SIGKILL.
        QProcess sub;
        sub.setProcessEnvironment(m_env);
        sub.start(QStringLiteral(TAOS_WINDOW_BIN), {QStringLiteral("subscribe")});
        QVERIFY(sub.waitForStarted());
        QTest::qWait(400);
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return win(idOne).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(cli({QStringLiteral("restore"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return !win(idOne).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return win(idOne).value(QLatin1String("minimised")).toBool(); }));
        QTest::qWait(500);
        const QString lines = QString::fromUtf8(sub.readAllStandardOutput());
        sub.kill();   // SIGKILL
        sub.waitForFinished(3000);
        QVERIFY2(lines.contains(QLatin1String("\"event\":\"minimise\"")), qPrintable(lines));
        QVERIFY2(lines.contains(QLatin1String("\"event\":\"restore\"")), qPrintable(lines));
        QVERIFY2(lines.contains(QLatin1String("\"app_id\":\"taos.test.one\"")), qPrintable(lines));
        // The taos-window processes are all gone; the window is still minimised, as sway holds it.
        QTest::qWait(300);
        QVERIFY(win(idOne).value(QLatin1String("minimised")).toBool());
        QVERIFY(rawTree().find(idOne)->marks.contains(QStringLiteral("taos_min_%1").arg(idOne)));
        // A brand new process restores it.
        QVERIFY(cli({QStringLiteral("restore"), QStringLiteral("last")}));
        QVERIFY(waitFor([&] { return !win(idOne).value(QLatin1String("minimised")).toBool(); }));
    }

    void errorsAreSentences() {
        int code = -1;
        QString out = runCli({QStringLiteral("close"), QStringLiteral("99999")}, &code);
        QCOMPARE(code, 1);
        QVERIFY(out.contains(QLatin1String("no window with id 99999")));
        out = runCli({QStringLiteral("frobnicate"), QStringLiteral("1")}, &code);
        QCOMPARE(code, 2);
        // Not under sway: a clear message and a distinct status.
        QProcess p;
        QProcessEnvironment e = m_env;
        e.remove(QStringLiteral("SWAYSOCK"));
        e.remove(QStringLiteral("I3SOCK"));
        p.setProcessEnvironment(e);
        p.start(QStringLiteral(TAOS_WINDOW_BIN), {QStringLiteral("list"), QStringLiteral("--json")});
        QVERIFY(p.waitForFinished(5000));
        QCOMPARE(p.exitCode(), 3);
        QVERIFY(QString::fromUtf8(p.readAllStandardError()).contains(QLatin1String("not running under sway")));
    }

    void closeRemovesWindows() {
        const int idOne = winByApp(QStringLiteral("taos.test.one")).value(QLatin1String("id")).toInt();
        const int idTwo = winByApp(QStringLiteral("taos.test.two")).value(QLatin1String("id")).toInt();
        // Close a visible window.
        QVERIFY(cli({QStringLiteral("restore"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return !win(idOne).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(cli({QStringLiteral("close"), QString::number(idTwo)}));
        QVERIFY(waitFor([&] { return win(idTwo).isEmpty(); }));
        QCOMPARE(listJson().size(), 1);
        // Close a minimised window: it goes too, and does not linger in the scratchpad.
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return win(idOne).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(cli({QStringLiteral("close"), QString::number(idOne)}));
        QVERIFY(waitFor([&] { return win(idOne).isEmpty(); }));
        QVERIFY(listJson().isEmpty());
        for (QProcess *c : m_clients.mid(0, 2)) QVERIFY(c->waitForFinished(5000));
    }

    void desktopAndTilingModes() {
        // Nothing is open here: the earlier tests closed everything. No desktop.json yet: desktop is the default.
        QVERIFY(listJson().isEmpty());
        QCOMPARE(runCli({QStringLiteral("mode"), QStringLiteral("get")}).trimmed(), QStringLiteral("desktop"));
        QProcess daemon;
        daemon.setProcessEnvironment(m_env);
        daemon.start(QStringLiteral(TAOS_WINDOW_BIN), {QStringLiteral("mode-daemon")});
        QVERIFY(daemon.waitForStarted());
        QTest::qWait(500);
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        auto openWin = [&](const QString &app) -> int {
            startClient(app, app);
            if (!waitFor([&] { return !winByApp(app).isEmpty(); })) return 0;
            return winByApp(app).value(QLatin1String("id")).toInt();
        };
        // Desktop mode: a new window floats, inside the workspace, and the next one is cascaded.
        const int a = openWin(QStringLiteral("taos.mode.a"));
        QVERIFY(a > 0);
        QVERIFY(waitFor([&] { return win(a).value(QLatin1String("floating")).toBool(); }));
        QTest::qWait(300);
        const QRect ra = rawTree().find(a)->rect;
        QVERIFY2(usable.contains(ra), qPrintable(QStringLiteral("%1x%2").arg(ra.width()).arg(ra.height())));
        const int b = openWin(QStringLiteral("taos.mode.b"));
        QVERIFY(b > 0);
        QVERIFY(waitFor([&] { return win(b).value(QLatin1String("floating")).toBool(); }));
        QTest::qWait(300);
        QVERIFY(rawTree().find(b)->rect.topLeft() != ra.topLeft());
        // To tiling: both tile, on the same workspace; the choice is saved per workspace.
        QVERIFY(cli({QStringLiteral("mode"), QStringLiteral("tiling")}));
        QVERIFY(waitFor([&] { return !win(a).value(QLatin1String("floating")).toBool() && !win(b).value(QLatin1String("floating")).toBool(); }));
        QCOMPARE(win(a).value(QLatin1String("workspace")).toString(), QStringLiteral("1"));
        QCOMPARE(win(b).value(QLatin1String("workspace")).toString(), QStringLiteral("1"));
        QCOMPARE(runCli({QStringLiteral("mode"), QStringLiteral("get")}).trimmed(), QStringLiteral("tiling"));
        QFile cfg(m_dir.path() + QStringLiteral("/desktop.json"));
        QVERIFY(cfg.open(QIODevice::ReadOnly));
        const QJsonObject saved = QJsonDocument::fromJson(cfg.readAll()).object();
        QCOMPARE(saved.value(QLatin1String("workspaces")).toObject().value(QLatin1String("1")).toString(), QStringLiteral("tiling"));
        // A new window in tiling mode tiles.
        const int c = openWin(QStringLiteral("taos.mode.c"));
        QVERIFY(c > 0);
        QTest::qWait(700);
        QVERIFY(!win(c).value(QLatin1String("floating")).toBool());
        // Back to desktop: all three float and keep where they were on screen.
        QHash<int, QRect> tiled;
        for (int id : {a, b, c}) tiled.insert(id, rawTree().find(id)->rect);
        QVERIFY(cli({QStringLiteral("mode"), QStringLiteral("desktop")}));
        QVERIFY(waitFor([&] { for (int id : {a, b, c}) if (!win(id).value(QLatin1String("floating")).toBool()) return false; return true; }));
        QTest::qWait(300);
        for (int id : {a, b, c}) QCOMPARE(rawTree().find(id)->rect, tiled.value(id));
        // Per workspace: workspace 2 on its own, and `mode list` shows both.
        QVERIFY(cli({QStringLiteral("mode"), QStringLiteral("tiling"), QStringLiteral("--workspace"), QStringLiteral("2")}));
        QCOMPARE(runCli({QStringLiteral("mode"), QStringLiteral("get"), QStringLiteral("--workspace=2")}).trimmed(), QStringLiteral("tiling"));
        QCOMPARE(runCli({QStringLiteral("mode"), QStringLiteral("get")}).trimmed(), QStringLiteral("desktop"));
        const QString list = runCli({QStringLiteral("mode"), QStringLiteral("list"), QStringLiteral("--json")});
        QVERIFY2(list.contains(QLatin1String("\"mode\": \"desktop\"")), qPrintable(list));
        // A `mode` event reaches subscribers, whoever changed the file.
        QProcess sub;
        sub.setProcessEnvironment(m_env);
        sub.start(QStringLiteral(TAOS_WINDOW_BIN), {QStringLiteral("subscribe")});
        QVERIFY(sub.waitForStarted());
        QTest::qWait(400);
        QVERIFY(cli({QStringLiteral("mode"), QStringLiteral("toggle")}));
        QVERIFY(waitFor([&] { sub.waitForReadyRead(50); return sub.bytesAvailable() > 0 && sub.peek(sub.bytesAvailable()).contains("\"event\":\"mode\""); }, 4000));
        const QByteArray lines = sub.readAllStandardOutput();
        QVERIFY2(lines.contains("\"workspace\":\"1\"") && lines.contains("\"mode\":\"tiling\""), lines.constData());
        sub.kill();
        sub.waitForFinished(2000);
        daemon.terminate();
        daemon.waitForFinished(3000);
        for (const QString &app : {QStringLiteral("taos.mode.a"), QStringLiteral("taos.mode.b"), QStringLiteral("taos.mode.c")})
            cli({QStringLiteral("close"), QString::number(winByApp(app).value(QLatin1String("id")).toInt())});
        QVERIFY(waitFor([&] { return listJson().isEmpty(); }));
    }

    void foreignMinimiseIsAdopted() {
        // What swayfx's scratchpad_minimize does for set_minimized: the window is parked without our marks. The
        // helper adds them from what it saw just before, so restore still goes home, tiled.
        QVERIFY(cli({QStringLiteral("mode"), QStringLiteral("tiling")}));
        QProcess daemon;
        daemon.setProcessEnvironment(m_env);
        daemon.start(QStringLiteral(TAOS_WINDOW_BIN), {QStringLiteral("mode-daemon")});
        QVERIFY(daemon.waitForStarted());
        QTest::qWait(500);
        startClient(QStringLiteral("taos.foreign"), QStringLiteral("Foreign"));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.foreign")).isEmpty(); }));
        const int id = winByApp(QStringLiteral("taos.foreign")).value(QLatin1String("id")).toInt();
        QVERIFY(!win(id).value(QLatin1String("floating")).toBool());
        swaymsg(QStringLiteral("[con_id=%1] move scratchpad").arg(id));
        QVERIFY(waitFor([&] { return win(id).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY2(waitFor([&] { const Window *w = rawTree().find(id); return w && w->taosMinimised; }), "marks were not adopted");
        QCOMPARE(win(id).value(QLatin1String("workspace")).toString(), QStringLiteral("1"));
        QVERIFY(!win(id).value(QLatin1String("floating")).toBool());   // it will come back tiled
        swaymsg(QStringLiteral("workspace 2"));
        QVERIFY(cli({QStringLiteral("restore"), QString::number(id)}));
        QVERIFY(waitFor([&] { return !win(id).value(QLatin1String("minimised")).toBool(); }));
        QCOMPARE(win(id).value(QLatin1String("workspace")).toString(), QStringLiteral("1"));
        QVERIFY(!win(id).value(QLatin1String("floating")).toBool());
        // Shown again by hand (scratchpad show) on another workspace: the stale marks are cleaned up.
        swaymsg(QStringLiteral("[con_id=%1] move scratchpad").arg(id));
        QVERIFY(waitFor([&] { const Window *w = rawTree().find(id); return w && w->taosMinimised; }));
        swaymsg(QStringLiteral("[con_id=%1] scratchpad show").arg(id));
        QVERIFY(waitFor([&] { const Window *w = rawTree().find(id); return w && !w->inScratchpad; }));
        QVERIFY(waitFor([&] { const Window *w = rawTree().find(id); if (!w) return false; for (const QString &m : w->marks) if (m.startsWith(QLatin1String("taos_min_"))) return false; return true; }));
        daemon.terminate();
        daemon.waitForFinished(3000);
        cli({QStringLiteral("close"), QString::number(id)});
        QVERIFY(waitFor([&] { return listJson().isEmpty(); }));
    }
    // ---- window controls: the geometry of every verb, read back from sway's own tree ------------------------------
    void fullscreenIsRealFullscreen() {
        // The bug this guards: "Full screen" resized the container to the output and left fullscreen_mode 0, so the
        // client was never told (no xdg_toplevel set_fullscreen) and drew past the edge. Real fullscreen is sway's.
        QVERIFY(m_ready);
        for (const QString &app : {QStringLiteral("taos.test.fsplain"), QStringLiteral("taos.test.bar.fs")}) {
            const int id = floatingWindow(app, QRect(240, 160, 640, 420));
            QVERIFY(id > 0);
            const QRect out = outputRect();
            const QRect before = rawTree().find(id)->rect;
            QVERIFY(cli({QStringLiteral("fullscreen"), QString::number(id), QStringLiteral("on")}));
            QVERIFY2(waitFor([&] { return node(id).value(QLatin1String("fullscreen_mode")).toInt() == 1; }), qPrintable(app));
            waitFor([&] { return rectOfJson(node(id).value(QLatin1String("rect"))) == out; });
            QCOMPARE(rectOfJson(node(id).value(QLatin1String("rect"))), out);
            QVERIFY(cli({QStringLiteral("fullscreen"), QString::number(id), QStringLiteral("on")}));       // idempotent
            QCOMPARE(node(id).value(QLatin1String("fullscreen_mode")).toInt(), 1);
            QVERIFY(win(id).value(QLatin1String("fullscreen")).toBool());
            // restore leaves full screen and returns the old rectangle
            QVERIFY(cli({QStringLiteral("restore"), QString::number(id)}));
            QVERIFY(waitFor([&] { return node(id).value(QLatin1String("fullscreen_mode")).toInt() == 0; }));
            QVERIFY2(waitFor([&] { return rawTree().find(id)->rect == before; }), qPrintable(app + QStringLiteral(" geometry not restored")));
            QVERIFY(cli({QStringLiteral("close"), QString::number(id)}));
            QVERIFY(waitFor([&] { return winByApp(app).isEmpty(); }));
        }
    }

    void maximiseFillsTheUsableAreaAndRestoreGivesItBack() {
        for (const QString &app : {QStringLiteral("taos.test.maxplain"), QStringLiteral("taos.test.bar.max")}) {
            const int id = floatingWindow(app, QRect(240, 160, 640, 420));
            QVERIFY(id > 0);
            const QRect out = outputRect();
            const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
            if (m_hasBar) QVERIFY2(usable != out && out.contains(usable), "the bar should reserve space");
            const QRect before = rawTree().find(id)->rect;
            QVERIFY(cli({QStringLiteral("maximise"), QString::number(id)}));
            QVERIFY2(waitFor([&] { return rawTree().find(id)->rect == usable; }), qPrintable(app + QStringLiteral(" not the usable area")));
            QCOMPARE(node(id).value(QLatin1String("fullscreen_mode")).toInt(), 0);       // not fullscreen: the bar stays
            QVERIFY(win(id).value(QLatin1String("full_size")).toBool());
            // the client's own surface fits inside the container: nothing runs past the bottom
            const QRect c = rawTree().find(id)->rect;
            const QRect content = rectOfJson(node(id).value(QLatin1String("rect")));
            QVERIFY2(usable.contains(c) && usable.contains(content), qPrintable(app));
            QVERIFY(cli({QStringLiteral("maximise"), QString::number(id)}));              // again: still maximised, never toggled back
            QVERIFY(waitFor([&] { return rawTree().find(id)->rect == usable; }));
            QVERIFY(win(id).value(QLatin1String("full_size")).toBool());
            QVERIFY(cli({QStringLiteral("restore"), QString::number(id)}));
            QVERIFY2(waitFor([&] { return rawTree().find(id)->rect == before; }), qPrintable(app + QStringLiteral(" geometry not restored")));
            QVERIFY(!win(id).value(QLatin1String("full_size")).toBool());
            // fullscreen on top of maximised, then restore: all the way back
            QVERIFY(cli({QStringLiteral("maximise"), QString::number(id)}));
            QVERIFY(waitFor([&] { return rawTree().find(id)->rect == usable; }));
            QVERIFY(cli({QStringLiteral("fullscreen"), QString::number(id), QStringLiteral("on")}));
            QVERIFY(waitFor([&] { return rectOfJson(node(id).value(QLatin1String("rect"))) == out; }));
            QVERIFY(cli({QStringLiteral("restore"), QString::number(id)}));
            QVERIFY2(waitFor([&] { return rawTree().find(id)->rect == before && !rawTree().find(id)->fullscreen; }), qPrintable(app));
            // maximise straight from fullscreen
            QVERIFY(cli({QStringLiteral("fullscreen"), QString::number(id), QStringLiteral("on")}));
            QVERIFY(waitFor([&] { return node(id).value(QLatin1String("fullscreen_mode")).toInt() == 1; }));
            QVERIFY(cli({QStringLiteral("maximise"), QString::number(id)}));
            QVERIFY(waitFor([&] { return rawTree().find(id)->rect == usable && node(id).value(QLatin1String("fullscreen_mode")).toInt() == 0; }));
            QVERIFY(cli({QStringLiteral("restore"), QString::number(id)}));
            waitFor([&] { return rawTree().find(id)->rect == before; });
            QCOMPARE(rawTree().find(id)->rect, before);
            QVERIFY(cli({QStringLiteral("close"), QString::number(id)}));
            QVERIFY(waitFor([&] { return winByApp(app).isEmpty(); }));
        }
    }

    void bringHerePutsAnOffScreenWindowInsideTheOutput() {
        const QRect out = outputRect();
        // Far off screen, bigger than the screen, on another workspace; the person is looking at workspace 1.
        swaymsg(QStringLiteral("workspace 1"));
        const int id = floatingWindow(QStringLiteral("taos.test.bar.lost"), QRect(1700, 950, 640, 420), QStringLiteral("2"));
        QVERIFY(id > 0);
        swaymsg(QStringLiteral("[con_id=%1] resize set 5000 4000").arg(id));
        QCOMPARE(win(id).value(QLatin1String("workspace")).toString(), QStringLiteral("2"));
        QVERIFY(!out.contains(rawTree().find(id)->rect));
        swaymsg(QStringLiteral("workspace 1"));      // (moving the focused window away leaves the focus with it)
        QVERIFY(waitFor([&] { return rawTree().focusedWorkspace == QLatin1String("1"); }));
        QVERIFY(cli({QStringLiteral("bring-here"), QString::number(id)}));
        QVERIFY2(waitFor([&] { const Window *w = rawTree().find(id); return w && w->workspace == QLatin1String("1") && out.contains(w->rect); }), "not inside the output");
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        const QRect r = rawTree().find(id)->rect;
        QVERIFY2(usable.contains(r), qPrintable(QStringLiteral("not in the usable area: ") + QString::number(r.x())));
        QVERIFY(qAbs(r.center().x() - usable.center().x()) <= 2 && qAbs(r.center().y() - usable.center().y()) <= 2);   // centred
        QVERIFY(r.width() >= 480 && r.height() >= 320);                                                                  // a sensible size
        QVERIFY(win(id).value(QLatin1String("focused")).toBool());
        // minimised on another workspace comes here too
        swaymsg(QStringLiteral("[con_id=%1] move container to workspace \"2\"").arg(id));
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(id)}));
        QVERIFY(waitFor([&] { return win(id).value(QLatin1String("minimised")).toBool(); }));
        swaymsg(QStringLiteral("workspace 1"));
        QVERIFY(waitFor([&] { return rawTree().focusedWorkspace == QLatin1String("1"); }));
        QVERIFY(cli({QStringLiteral("bring-here"), QString::number(id)}));
        QVERIFY(waitFor([&] { const Window *w = rawTree().find(id); return w && !w->inScratchpad && w->workspace == QLatin1String("1") && out.contains(w->rect); }));
        for (const QString &m : rawTree().find(id)->marks) QVERIFY2(!isOurMark(m), qPrintable(m));
        cli({QStringLiteral("close"), QString::number(id)});
        QVERIFY(waitFor([&] { return winByApp(QStringLiteral("taos.test.bar.lost")).isEmpty(); }));
    }

    void resetSizeAndSpaces() {
        swaymsg(QStringLiteral("workspace 1"));
        const int id = floatingWindow(QStringLiteral("taos.test.sp"), QRect(10, 40, 300, 200));
        QVERIFY(id > 0);
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        QVERIFY(cli({QStringLiteral("reset-size"), QString::number(id)}));
        const QSize want = defaultWindowSize(usable);
        QVERIFY2(waitFor([&] { return rawTree().find(id)->rect == centredIn(usable, want); }), "default size, centred");
        // spaces: json lists them, with the count of windows
        int code = -1;
        const QJsonArray sp = QJsonDocument::fromJson(runCli({QStringLiteral("spaces"), QStringLiteral("--json")}, &code).toUtf8()).array();
        QCOMPARE(code, 0);
        QVERIFY(!sp.isEmpty());
        QStringList keys = sp.first().toObject().keys();
        keys.sort();
        QCOMPARE(keys, QStringList({"focused", "name", "output", "visible", "windows"}));
        // move-to-space an existing and a new space; new-space prints the name it made
        QVERIFY(cli({QStringLiteral("move-to-space"), QString::number(id), QStringLiteral("2")}));
        QVERIFY(waitFor([&] { return win(id).value(QLatin1String("workspace")).toString() == QLatin1String("2"); }));
        QVERIFY(rawTree().workspace(QStringLiteral("2"))->rect.contains(rawTree().find(id)->rect));
        QCOMPARE(rawTree().workspace(QStringLiteral("1"))->name, QStringLiteral("1"));
        const QString made = runCli({QStringLiteral("new-space"), QString::number(id)}, &code).trimmed();
        QCOMPARE(code, 0);
        QVERIFY2(made.toInt() >= 3, qPrintable(made));
        QVERIFY(waitFor([&] { return win(id).value(QLatin1String("workspace")).toString() == made; }));
        QVERIFY(waitFor([&] { return rawTree().focusedWorkspace == made; }));       // and the space is shown
        // a minimised window is moved by its mark and still comes back to the new space
        QVERIFY(cli({QStringLiteral("minimise"), QString::number(id)}));
        QVERIFY(waitFor([&] { return win(id).value(QLatin1String("minimised")).toBool(); }));
        QVERIFY(cli({QStringLiteral("move-to-space"), QString::number(id), QStringLiteral("1")}));
        QCOMPARE(win(id).value(QLatin1String("workspace")).toString(), QStringLiteral("1"));
        QVERIFY(win(id).value(QLatin1String("minimised")).toBool());
        QVERIFY(cli({QStringLiteral("restore"), QString::number(id)}));
        QVERIFY(waitFor([&] { return !win(id).value(QLatin1String("minimised")).toBool(); }));
        QCOMPARE(win(id).value(QLatin1String("workspace")).toString(), QStringLiteral("1"));
        // errors are sentences
        QVERIFY(runCli({QStringLiteral("move-to-space"), QStringLiteral("99999"), QStringLiteral("1")}, &code).contains(QLatin1String("no window with id")));
        QCOMPARE(code, 1);
        QVERIFY(runCli({QStringLiteral("fullscreen"), QString::number(id), QStringLiteral("sideways")}, &code).contains(QLatin1String("usage")));
        QCOMPARE(code, 2);
        cli({QStringLiteral("close"), QString::number(id)});
        QVERIFY(waitFor([&] { return winByApp(QStringLiteral("taos.test.sp")).isEmpty(); }));
    }

    // ---- where windows open, and what they do after they are mapped -------------------------------------------------

    // The always-on helper behind desktop mode, as the session starts it.
    QProcess *startDaemon() {
        cli({QStringLiteral("mode"), QStringLiteral("desktop")});   // an earlier test may have left the workspace tiling
        auto *d = new QProcess(this);
        d->setProcessEnvironment(m_env);
        d->start(QStringLiteral(TAOS_WINDOW_BIN), {QStringLiteral("mode-daemon")});
        if (!d->waitForStarted()) return nullptr;
        QTest::qWait(500);
        m_daemon = true;
        m_daemons << d;
        return d;
    }
    void stopDaemon(QProcess *d) {
        m_daemon = false; m_daemons.removeAll(d); d->terminate(); if (!d->waitForFinished(3000)) { d->kill(); d->waitForFinished(); } delete d; }
    void closeAll(const QStringList &apps) {
        for (const QString &app : apps) { const int id = winByApp(app).value(QLatin1String("id")).toInt(); if (id) cli({QStringLiteral("close"), QString::number(id)}); }
        waitFor([&] { return listJson().isEmpty(); });
    }
    static QString lastLine(const QString &path) {
        QFile f(path);
        if (!f.open(QIODevice::ReadOnly)) return {};
        const QList<QByteArray> lines = f.readAll().split('\n');
        for (int i = lines.size() - 1; i >= 0; --i) if (!lines.at(i).isEmpty()) return QString::fromUtf8(lines.at(i));
        return {};
    }

    void aWindowThatResizesItselfAfterMapStaysInsideTheUsableArea() {
        // Chromium, Electron and GTK apps restore their own size a moment after the first map. The compositor keeps the top
        // left where it was put, so a window placed for its first size ran off the bottom and right of the screen.
        QProcess *daemon = startDaemon();
        QVERIFY(daemon);
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        const QSize big(usable.width() + 400, usable.height() + 300);
        startClient(QStringLiteral("taos.late.big"), QStringLiteral("late"), QStringLiteral("resize=700:%1:%2").arg(big.width()).arg(big.height()), QSize(600, 400));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.late.big")).isEmpty(); }));
        const int id = winByApp(QStringLiteral("taos.late.big")).value(QLatin1String("id")).toInt();
        QTest::qWait(2500);
        const QRect r = rawTree().find(id)->rect;
        QVERIFY2(usable.contains(r), qPrintable(QStringLiteral("outside the usable area: %1,%2 %3x%4").arg(r.x()).arg(r.y()).arg(r.width()).arg(r.height())));
        QVERIFY2(r.width() <= usable.width() * 9 / 10 && r.height() <= usable.height() * 9 / 10, qPrintable(QStringLiteral("larger than 90 percent: %1x%2").arg(r.width()).arg(r.height())));
        // a self-resize to a sensible size keeps that size, and the window stays fully visible
        startClient(QStringLiteral("taos.late.mid"), QStringLiteral("late"), QStringLiteral("resize=700:%1:%2").arg(usable.width() * 8 / 10).arg(usable.height() * 8 / 10), QSize(500, 300));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.late.mid")).isEmpty(); }));
        const int id2 = winByApp(QStringLiteral("taos.late.mid")).value(QLatin1String("id")).toInt();
        QTest::qWait(2500);
        const QRect r2 = rawTree().find(id2)->rect;
        QVERIFY2(usable.contains(r2), qPrintable(QStringLiteral("mid: outside the usable area: %1,%2 %3x%4").arg(r2.x()).arg(r2.y()).arg(r2.width()).arg(r2.height())));
        QVERIFY2(qAbs(r2.width() - usable.width() * 8 / 10) <= 4, "a sensible size the app chose is kept");
        closeAll({QStringLiteral("taos.late.big"), QStringLiteral("taos.late.mid")});
        stopDaemon(daemon);
    }

    void anAppThatAsksForItsSavedSizeAfterEveryResizeSettlesAndNeverLoops() {
        // An Electron app that restores its saved (larger) size after every configure: the helper cutting it down and the app
        // growing it again must end, not go on moving the window for as long as it is open (it was seen "jumping around").
        QProcess *daemon = startDaemon();
        QVERIFY(daemon);
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        startClient(QStringLiteral("taos.fight"), QStringLiteral("fight"), QStringLiteral("fight=%1:%2").arg(usable.width() + 200).arg(usable.height() + 100), QSize(500, 300));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.fight")).isEmpty(); }));
        const int id = winByApp(QStringLiteral("taos.fight")).value(QLatin1String("id")).toInt();
        QElapsedTimer since; since.start();
        QRect last = rawTree().find(id)->rect;
        qint64 lastChange = 0;
        int changes = 0;
        while (since.elapsed() < 5000) {
            QTest::qWait(40);
            const Window *w = rawTree().find(id);
            if (w && w->rect != last) { last = w->rect; lastChange = since.elapsed(); ++changes; }
        }
        QVERIFY2(lastChange <= 1800, qPrintable(QStringLiteral("still moving at %1 ms (%2 changes)").arg(lastChange).arg(changes)));
        QVERIFY2(changes <= 12, qPrintable(QStringLiteral("%1 changes").arg(changes)));
        closeAll({QStringLiteral("taos.fight")});
        stopDaemon(daemon);
    }

    void aWindowThatMapsTwiceIsPlacedAgain() {
        QProcess *daemon = startDaemon();
        QVERIFY(daemon);
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        startClient(QStringLiteral("taos.twice"), QStringLiteral("twice"), QStringLiteral("twice=900"), QSize(700, 500));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.twice")).isEmpty(); }));
        QTest::qWait(2500);
        const QJsonObject w = winByApp(QStringLiteral("taos.twice"));
        QVERIFY(!w.isEmpty());
        const QRect r = rawTree().find(w.value(QLatin1String("id")).toInt())->rect;
        QVERIFY2(usable.contains(r), qPrintable(QStringLiteral("%1,%2 %3x%4").arg(r.x()).arg(r.y()).arg(r.width()).arg(r.height())));
        QVERIFY2(qAbs(r.center().x() - usable.center().x()) <= 90 && qAbs(r.center().y() - usable.center().y()) <= 90, "centred on the usable area");
        closeAll({QStringLiteral("taos.twice")});
        stopDaemon(daemon);
    }

    void aSecondModeDaemonLeavesAtOnce() {
        QProcess *first = startDaemon();
        QVERIFY(first);
        int code = -1;
        const QString out = runCli({QStringLiteral("mode-daemon")}, &code, 4000);
        QCOMPARE(code, 0);                                    // it left by itself (a hang would be -1)
        QVERIFY2(out.contains(QLatin1String("already running")), qPrintable(out));
        QCOMPARE(first->state(), QProcess::Running);          // and the first one is untouched
        stopDaemon(first);
        QProcess *again = startDaemon();                      // the lock died with it: a new one starts
        QVERIFY(again);
        QCOMPARE(again->state(), QProcess::Running);
        stopDaemon(again);
    }

    void aMaximisedWindowFollowsTheUsableAreaAndLeavesMaximisedWhenMoved() {
        QProcess *daemon = startDaemon();
        QVERIFY(daemon);
        swaymsg(QStringLiteral("workspace 1"));
        const int id = floatingWindow(QStringLiteral("taos.test.follow"), QRect(240, 160, 640, 420));
        QVERIFY(id > 0);
        QVERIFY(cli({QStringLiteral("maximise"), QString::number(id)}));
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        QVERIFY(waitFor([&] { return rawTree().find(id)->rect == usable; }));
        QTest::qWait(2600);                                   // the helper has seen it fitted
        // the bar changes size: the window follows
        if (m_hasBar) {
            m_dirtyOutput = true;
            swaymsg(QStringLiteral("bar bar-0 mode hide"));   // the reserved space goes: a larger usable area
            QVERIFY2(waitFor([&] { const QRect u = rawTree().workspace(QStringLiteral("1"))->rect; return u != usable && rawTree().find(id)->rect == u; }, 9000),
                     qPrintable(QStringLiteral("a maximised window follows the usable area when the bar changes size: usable %1,%2 %3x%4 window %5,%6 %7x%8 marks %9")
                                .arg(rawTree().workspace(QStringLiteral("1"))->rect.x()).arg(rawTree().workspace(QStringLiteral("1"))->rect.y()).arg(rawTree().workspace(QStringLiteral("1"))->rect.width()).arg(rawTree().workspace(QStringLiteral("1"))->rect.height())
                                .arg(rawTree().find(id)->rect.x()).arg(rawTree().find(id)->rect.y()).arg(rawTree().find(id)->rect.width()).arg(rawTree().find(id)->rect.height()).arg(rawTree().find(id)->marks.join(QLatin1Char(',')))));
            swaymsg(QStringLiteral("bar bar-0 mode dock"));
            QVERIFY(waitFor([&] { return rawTree().find(id)->rect == rawTree().workspace(QStringLiteral("1"))->rect; }, 9000));
            QTest::qWait(2600);
        }
        // a person (or the keyboard, or a tool) moves it: that is the end of maximised, and it stays where it was put
        const QRect now = rawTree().workspace(QStringLiteral("1"))->rect;
        swaymsg(QStringLiteral("[con_id=%1] move absolute position %2 %3").arg(id).arg(now.x() + 100).arg(now.y() + 60));
        QVERIFY2(waitFor([&] { return !win(id).value(QLatin1String("full_size")).toBool(); }, 9000), "a moved window is not maximised any more");
        QTest::qWait(2500);
        QCOMPARE(rawTree().find(id)->rect.topLeft(), QPoint(now.x() + 100, now.y() + 60));   // and was never snapped back
        cli({QStringLiteral("close"), QString::number(id)});
        QVERIFY(waitFor([&] { return winByApp(QStringLiteral("taos.test.follow")).isEmpty(); }));
        stopDaemon(daemon);
    }

    void aPersonsMoveOrResizeIsNotUndone() {
        QProcess *daemon = startDaemon();
        QVERIFY(daemon);
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        startClient(QStringLiteral("taos.person"), QStringLiteral("person"), QString(), QSize(500, 300));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.person")).isEmpty(); }));
        const int id = winByApp(QStringLiteral("taos.person")).value(QLatin1String("id")).toInt();
        QTest::qWait(1200);
        // 1.2 s after it opened the person moves it to a corner and makes it large (inside the area, more than half of it)
        const QRect want(usable.x() + 20, usable.y() + 20, usable.width() * 7 / 10, usable.height() * 7 / 10);
        swaymsg(QStringLiteral("[con_id=%1] resize set %2 %3; [con_id=%1] move absolute position %4 %5").arg(id).arg(want.width()).arg(want.height()).arg(want.x()).arg(want.y()));
        QVERIFY(waitFor([&] { return rawTree().find(id)->rect == want; }, 4000));
        QTest::qWait(3500);
        QCOMPARE(rawTree().find(id)->rect, want);
        closeAll({QStringLiteral("taos.person")});
        stopDaemon(daemon);
    }

    void twoMaximisedWindowsKeepTheirOwnRestoreRectangles() {
        // sway marks are unique across windows: maximising B used to take taos_full and the saved size away from A
        swaymsg(QStringLiteral("workspace 1"));
        const QRect ra(200, 150, 640, 420), rb(320, 240, 700, 460);
        const int a = floatingWindow(QStringLiteral("taos.two.a"), ra);
        const int b = floatingWindow(QStringLiteral("taos.two.b"), rb);
        QVERIFY(a > 0 && b > 0);
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        QVERIFY(cli({QStringLiteral("maximise"), QString::number(a)}));
        QVERIFY(cli({QStringLiteral("maximise"), QString::number(b)}));
        QVERIFY(waitFor([&] { return rawTree().find(a)->rect == usable && rawTree().find(b)->rect == usable; }));
        QVERIFY(win(a).value(QLatin1String("full_size")).toBool());
        QVERIFY(win(b).value(QLatin1String("full_size")).toBool());
        QVERIFY(cli({QStringLiteral("restore"), QString::number(a)}));
        QVERIFY2(waitFor([&] { return rawTree().find(a)->rect == ra; }), "A goes back to its own rectangle");
        QVERIFY(win(b).value(QLatin1String("full_size")).toBool());                      // B untouched
        QVERIFY(cli({QStringLiteral("restore"), QString::number(b)}));
        QVERIFY2(waitFor([&] { return rawTree().find(b)->rect == rb; }), "B goes back to its own rectangle");
        closeAll({QStringLiteral("taos.two.a"), QStringLiteral("taos.two.b")});
    }

    void aWindowOnAHiddenWorkspaceIsLeftAloneUntilItIsShown() {
        if (!m_hasBar) QSKIP("needs the bar to change the usable area");
        QProcess *daemon = startDaemon();
        QVERIFY(daemon);
        m_dirtyOutput = true;
        swaymsg(QStringLiteral("workspace 2"));
        QVERIFY(waitFor([&] { return rawTree().focusedWorkspace == QLatin1String("2"); }));
        const int id = floatingWindow(QStringLiteral("taos.hidden"), QRect(200, 150, 640, 420), QStringLiteral("2"));
        QVERIFY(id > 0);
        QVERIFY(cli({QStringLiteral("maximise"), QString::number(id)}));
        const QRect before = rawTree().workspace(QStringLiteral("2"))->rect;
        QVERIFY(waitFor([&] { return rawTree().find(id)->rect == before; }));
        QTest::qWait(2600);                                   // seen, fitted
        swaymsg(QStringLiteral("workspace 1"));               // space 2 is not shown any more
        QVERIFY(waitFor([&] { return rawTree().focusedWorkspace == QLatin1String("1"); }));
        swaymsg(QStringLiteral("bar bar-0 mode hide"));       // the usable area grows
        QTest::qWait(2200);
        QCOMPARE(rawTree().find(id)->rect.size(), before.size());   // nobody touched the window of the hidden space
        QVERIFY(win(id).value(QLatin1String("full_size")).toBool());
        swaymsg(QStringLiteral("workspace 2"));
        QVERIFY2(waitFor([&] { const QRect u = rawTree().workspace(QStringLiteral("2"))->rect; return u != before && rawTree().find(id)->rect == u; }, 9000),
                 "it follows the usable area once its space is shown");
        stopDaemon(daemon);
    }

    void aKilledDaemonLeavesNoLockBehind() {
        QProcess *first = startDaemon();
        QVERIFY(first);
        first->kill();                                        // SIGKILL: no cleanup runs
        first->waitForFinished(3000);
        int code = -1;
        QProcess second;
        second.setProcessEnvironment(m_env);
        second.start(QStringLiteral(TAOS_WINDOW_BIN), {QStringLiteral("mode-daemon")});
        QVERIFY(second.waitForStarted());
        QTest::qWait(900);
        QVERIFY2(second.state() == QProcess::Running, qPrintable(QString::fromUtf8(second.readAllStandardError())));   // it took over: the dead one's lock did not block it
        second.terminate();
        second.waitForFinished(3000);
        Q_UNUSED(code);
        m_daemons.removeAll(first); delete first;
    }

    void aSecondOutputGetsItsOwnMaximise() {
        swaymsg(QStringLiteral("create_output"));
        QTest::qWait(500);
        swaymsg(QStringLiteral("workspace 7"));
        swaymsg(QStringLiteral("move workspace to output HEADLESS-2"));
        QTest::qWait(300);
        const int id = floatingWindow(QStringLiteral("taos.out2"), QRect(60, 60, 500, 300), QStringLiteral("7"));
        QVERIFY(id > 0);
        const Tree t7 = rawTree();                            // (a Tree is a temporary: keep it while its workspaces are read)
        QVERIFY(t7.workspace(QStringLiteral("7")));
        const QString out = t7.workspace(QStringLiteral("7"))->output;
        QVERIFY2(out != QLatin1String("HEADLESS-1"), "space 7 is on the second output");
        QVERIFY(cli({QStringLiteral("maximise"), QString::number(id)}));
        const QRect usable = rawTree().workspace(QStringLiteral("7"))->rect;
        QVERIFY2(waitFor([&] { return rawTree().find(id)->rect == usable; }), "maximised on its own output's usable area");
        QCOMPARE(win(id).value(QLatin1String("output")).toString(), out);
        QVERIFY(cli({QStringLiteral("restore"), QString::number(id)}));
        closeAll({QStringLiteral("taos.out2")});
        swaymsg(QStringLiteral("workspace 1"));
    }

    void ascaledOutputStaysInsideTheUsableArea() {
        m_dirtyOutput = true;
        swaymsg(QStringLiteral("output HEADLESS-1 scale 1.5"));
        QTest::qWait(500);
        QProcess *daemon = startDaemon();
        QVERIFY(daemon);
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        startClient(QStringLiteral("taos.scale"), QStringLiteral("scale"), QStringLiteral("resize=700:%1:%2").arg(usable.width() + 200).arg(usable.height() + 100), QSize(500, 300));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.scale")).isEmpty(); }));
        QTest::qWait(2800);
        const QRect r = rawTree().find(winByApp(QStringLiteral("taos.scale")).value(QLatin1String("id")).toInt())->rect;
        QVERIFY2(usable.contains(r) && r.width() <= usable.width() * 9 / 10, qPrintable(QStringLiteral("%1,%2 %3x%4 in %5x%6").arg(r.x()).arg(r.y()).arg(r.width()).arg(r.height()).arg(usable.width()).arg(usable.height())));
        closeAll({QStringLiteral("taos.scale")});
        stopDaemon(daemon);
        swaymsg(QStringLiteral("output HEADLESS-1 scale 1"));
    }

    // ---- the app's own maximise button (needs the carried compositor patch xdg-maximize-request) -----------------------------
    // Set TAOS_TEST_SWAY_MAXIMIZE_REQUEST=1 when TAOS_TEST_SWAY is the build carrying native/compositor/patches/
    // swayfx-0.6.1-xdg-maximize-request.patch. Plain sway ignores set_maximized of a floating window.
    static bool maximiseRequests() { return qEnvironmentVariable("TAOS_TEST_SWAY_MAXIMIZE_REQUEST") == QLatin1String("1"); }

    void anAppsOwnMaximiseButtonMaximisesAndRestoresTheExactRectangle() {
        if (!maximiseRequests()) QSKIP("needs the carried compositor patch: set TAOS_TEST_SWAY_MAXIMIZE_REQUEST=1");
        QProcess *daemon = startDaemon();
        QVERIFY(daemon);
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        const QString log = m_dir.path() + QStringLiteral("/btn.log");
        QFile::remove(log);
        startClient(QStringLiteral("taos.btn"), QStringLiteral("btn"), QStringLiteral("maxafter=1800,unmaxafter=4200,log=") + log, QSize(700, 480));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.btn")).isEmpty(); }));
        const int id = winByApp(QStringLiteral("taos.btn")).value(QLatin1String("id")).toInt();
        QTest::qWait(1500);
        const QRect before = rawTree().find(id)->rect;
        QVERIFY2(usable.contains(before), "opened inside the usable area");
        // the button: the window fills the usable area and the client knows it is maximised (it draws its restore icon)
        QVERIFY2(waitFor([&] { return rawTree().find(id)->rect == usable; }, 5000), "maximise request not honoured");
        QVERIFY2(waitFor([&] { return lastLine(log).startsWith(QLatin1String("state=maximised")); }, 3000), qPrintable(lastLine(log)));
        QVERIFY(win(id).value(QLatin1String("full_size")).toBool());
        // the second press: exactly the old rectangle, and the client knows it is normal again
        QVERIFY2(waitFor([&] { return rawTree().find(id)->rect == before; }, 6000), "unmaximise request did not restore the exact rectangle");
        QVERIFY2(waitFor([&] { return lastLine(log).startsWith(QLatin1String("state=normal")); }, 3000), qPrintable(lastLine(log)));
        QVERIFY(!win(id).value(QLatin1String("full_size")).toBool());
        closeAll({QStringLiteral("taos.btn")});
        stopDaemon(daemon);
    }

    void anAppThatStartsMaximisedAndRepeatedPressesStayConsistent() {
        if (!maximiseRequests()) QSKIP("needs the carried compositor patch: set TAOS_TEST_SWAY_MAXIMIZE_REQUEST=1");
        QProcess *daemon = startDaemon();
        QVERIFY(daemon);
        const QRect usable = rawTree().workspace(QStringLiteral("1"))->rect;
        const QString log = m_dir.path() + QStringLiteral("/start.log");
        QFile::remove(log);
        // "I was maximised when I closed": the request comes before the first map
        startClient(QStringLiteral("taos.maxstart"), QStringLiteral("maxstart"), QStringLiteral("maxstart,log=") + log, QSize(700, 480));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.maxstart")).isEmpty(); }));
        const int id = winByApp(QStringLiteral("taos.maxstart")).value(QLatin1String("id")).toInt();
        QVERIFY2(waitFor([&] { return rawTree().find(id)->rect == usable; }, 5000), "a window that asks to start maximised is maximised");
        QVERIFY2(waitFor([&] { return lastLine(log).startsWith(QLatin1String("state=maximised")); }, 3000), qPrintable(lastLine(log)));
        closeAll({QStringLiteral("taos.maxstart")});
        // five presses in a row (maximise, restore, ...): the end state of the compositor and of the client agree
        const QString log2 = m_dir.path() + QStringLiteral("/toggle.log");
        QFile::remove(log2);
        startClient(QStringLiteral("taos.toggle"), QStringLiteral("toggle"), QStringLiteral("toggle=900,toggles=5,log=") + log2, QSize(700, 480));
        QVERIFY(waitFor([&] { return !winByApp(QStringLiteral("taos.toggle")).isEmpty(); }));
        const int id2 = winByApp(QStringLiteral("taos.toggle")).value(QLatin1String("id")).toInt();
        QTest::qWait(900 * 5 + 2500);
        const bool full = win(id2).value(QLatin1String("full_size")).toBool();
        QVERIFY2(full, "five presses end maximised");                       // odd number of presses
        QCOMPARE(rawTree().find(id2)->rect, usable);
        QVERIFY2(lastLine(log2).startsWith(QLatin1String("state=maximised")), qPrintable(lastLine(log2)));
        closeAll({QStringLiteral("taos.toggle")});
        stopDaemon(daemon);
    }
};

QTEST_GUILESS_MAIN(TestWindowSway)
#include "test_window_sway.moc"
