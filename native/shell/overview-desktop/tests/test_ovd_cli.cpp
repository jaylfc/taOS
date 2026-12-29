// SPDX-License-Identifier: AGPL-3.0-or-later
// The agent path, driven through the real program: taos-overview-desktop get|set|toggle|widgets|board.
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>
#include <QtTest>

class TestOvdCli : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    struct Out { int code; QString out, err; };
    Out run(const QStringList &args) {
        QProcess p;
        QProcessEnvironment e = QProcessEnvironment::systemEnvironment();
        e.insert("XDG_CONFIG_HOME", m_tmp.path() + "/config");
        e.insert("XDG_RUNTIME_DIR", m_tmp.path() + "/run");
        e.remove("TAOS_DESKTOP_CONFIG");
        e.remove("TAOS_OVERVIEW_CONFIG");
        p.setProcessEnvironment(e);
        p.start(QStringLiteral(OVD_BIN), args);
        if (!p.waitForFinished(20000)) return {-99, {}, {}};
        return {p.exitCode(), QString::fromUtf8(p.readAllStandardOutput()).trimmed(), QString::fromUtf8(p.readAllStandardError())};
    }
    QVariantMap desktopJson() {
        QFile f(m_tmp.path() + "/config/taos/desktop.json");
        return f.open(QIODevice::ReadOnly) ? QJsonDocument::fromJson(f.readAll()).toVariant().toMap() : QVariantMap();
    }
private slots:
    void viewRoundTrip() {
        QCOMPARE(run({"get"}).out, QStringLiteral("icons"));            // no file yet
        QDir().mkpath(m_tmp.path() + "/config/taos");
        QFile f(m_tmp.path() + "/config/taos/desktop.json");
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(R"({"default": "desktop", "workspaces": {"1": "desktop"}})");   // today's file
        f.close();
        QCOMPARE(run({"get"}).out, QStringLiteral("icons"));
        Out t = run({"toggle"});
        QCOMPARE(t.code, 0);
        QCOMPARE(t.out, QStringLiteral("overview"));
        QCOMPARE(run({"get"}).out, QStringLiteral("overview"));
        QCOMPARE(desktopJson().value("default").toString(), QStringLiteral("desktop"));   // window style kept
        QCOMPARE(run({"set", "icons"}).out, QStringLiteral("icons"));
        QCOMPARE(desktopJson().value("mode").toString(), QStringLiteral("icons"));
        Out bad = run({"set", "tiling"});
        QCOMPARE(bad.code, 2);
        QVERIFY(bad.err.contains("icons or overview"));
    }
    void widgets() {
        QCOMPARE(run({"widgets", "hide", "cluster"}).code, 0);
        const Out l = run({"widgets", "list"});
        QVERIFY(l.out.contains(QRegularExpression("cluster\\s+hidden")));
        QVERIFY(l.out.contains(QRegularExpression("clock\\s+shown")));
        QCOMPARE(run({"widgets", "hide", "nope"}).code, 2);
        const Out j = run({"widgets", "list", "--json"});
        QCOMPARE(QJsonDocument::fromJson(j.out.toUtf8()).array().size(), 8);
    }
    void boardBeforeFirstShow() {
        const Out b = run({"board"});
        QCOMPARE(b.code, 3);
        QVERIFY(b.err.contains("not been shown"));
    }
    void usage() {
        QCOMPARE(run({"frobnicate"}).code, 2);
        QVERIFY(run({"--help"}).out.contains("Meta+Alt+O"));
    }
};

QTEST_GUILESS_MAIN(TestOvdCli)
#include "test_ovd_cli.moc"
