// SPDX-License-Identifier: AGPL-3.0-or-later
// Manifest checks: what a plugin may say, and every way it can be refused.
#include <QTemporaryDir>
#include <QtTest>

#include "pluginfixture.h"
#include "pluginmanifest.h"

class TestPluginManifest : public QObject {
    Q_OBJECT
    static PluginManifest parse(const QJsonObject &o, const QString &dir = QString()) {
        return PluginManifest::parse(QJsonDocument(o).toJson(), dir);
    }
    static void refused(QJsonObject o, const char *contains) {
        const PluginManifest m = parse(o);
        QVERIFY2(!m.valid(), contains);
        QVERIFY2(m.errors.join(QLatin1Char('|')).contains(QLatin1String(contains)), qPrintable(m.errors.join(QLatin1Char('|'))));
    }
private slots:
    void demoIsValid() {
        QTemporaryDir d;
        const QString pkg = Fixture::writePackage(d.path(), Fixture::demoManifest());
        const PluginManifest m = PluginManifest::load(pkg);
        QVERIFY2(m.valid(), qPrintable(m.errors.join(QLatin1Char('|'))));
        QCOMPARE(m.id, QStringLiteral("org.example.demo"));
        QVERIFY(m.apiSupported());
        QCOMPARE(m.extends, (QStringList{"audio.device", "settings.panel"}));
        QCOMPARE(m.deviceSection.size(), 7);
        QCOMPARE(m.actions.value("setOn").toString(), QStringLiteral("b"));
        QVERIFY(m.match.matches({Fixture::demoUuid().toUpper()}, QString()));
        QVERIFY(!m.match.matches({QStringLiteral("0000110b-0000-1000-8000-00805f9b34fb")}, QStringLiteral("bluetooth:v004C")));
        QCOMPARE(m.deviceGlyph, QStringLiteral("earbuds"));
    }
    void idsAreReverseDns() {
        QVERIFY(PluginApi::validId("org.taos.airpods"));
        for (const char *bad : {"airpods", "../evil", "org/../x", "org..x", "Org.Taos", "/abs.path", "org.taos.", "org.x y"})
            QVERIFY2(!PluginApi::validId(QLatin1String(bad)), bad);
        QJsonObject o = Fixture::demoManifest();
        o["id"] = "../../etc";
        refused(o, "reverse-DNS");
    }
    void schemaAndApi() {
        QJsonObject o = Fixture::demoManifest();
        o["schemaVersion"] = "1";
        refused(o, "schemaVersion");
        o = Fixture::demoManifest();
        o["taos_api"] = "one";
        refused(o, "taos_api");
        o = Fixture::demoManifest();
        o["taos_api"] = "1.4";  // valid, but this host has 1.0
        const PluginManifest m = parse(o);
        QVERIFY(m.valid());
        QVERIFY(!m.apiSupported());
        o["taos_api"] = "2.0";
        QVERIFY(!parse(o).apiSupported());
    }
    void engineStaysInsideThePlugin() {
        for (const char *bad : {"/usr/bin/sh", "../bin/x", "bin/../../x", "./bin/engine", ""}) {
            QJsonObject o = Fixture::demoManifest();
            o["engine"] = QJsonObject{{"exec", bad}};
            refused(o, "engine.exec");
        }
        QTemporaryDir d;  // a link as the engine
        const QString pkg = Fixture::writePackage(d.path(), Fixture::demoManifest());
        QFile::remove(pkg + "/bin/engine");
        QFile::link(QStringLiteral(TAOS_FAKE_ENGINE), pkg + "/bin/engine");
        QVERIFY(!PluginManifest::load(pkg).valid());
    }
    void widgetsAreChecked() {
        QJsonObject o = Fixture::demoManifest();
        QJsonObject dev = o["audio.device"].toObject();
        QJsonArray sec = dev["section"].toArray();
        sec.append(QJsonObject{{"type", "webview"}, {"url", "https://example.com"}});
        dev["section"] = sec;
        o["audio.device"] = dev;
        refused(o, "unknown widget type");
        o = Fixture::demoManifest();
        dev = o["audio.device"].toObject();
        sec = QJsonArray{QJsonObject{{"type", "button"}, {"label", "Boom"}, {"action", "selfDestruct"}}};
        dev["section"] = sec;
        o["audio.device"] = dev;
        refused(o, "not declared");
        o = Fixture::demoManifest();
        dev = o["audio.device"].toObject();
        dev["section"] = QJsonArray{QJsonObject{{"type", "toggle"}, {"title", "x"}, {"bind", "bad key!"}, {"action", "setOn"}}};
        o["audio.device"] = dev;
        refused(o, "state key");
        o = Fixture::demoManifest();
        dev = o["audio.device"].toObject();
        dev.remove("match");
        o["audio.device"] = dev;
        refused(o, "match");
    }
    void grantsNeedAReason() {
        QJsonObject o = Fixture::demoManifest();
        o["grants"] = QJsonArray{QJsonObject{{"id", "bluetooth.device"}}};
        refused(o, "why");
        o["grants"] = QJsonArray{QJsonObject{{"id", "everything"}, {"why", "because"}}};
        refused(o, "unknown");
    }
    void unknownPointsAreIgnoredNotFatal() {
        QJsonObject o = Fixture::demoManifest();
        o["extends"] = QJsonArray{"audio.device", "settings.panel", "bar.item"};
        const PluginManifest m = parse(o);
        QVERIFY(m.valid());
        QCOMPARE(m.unknownPoints, (QStringList{"bar.item"}));
    }
    void garbageIsRefused() {
        QVERIFY(!PluginManifest::parse("not json").valid());
        QVERIFY(!PluginManifest::parse("[1,2]").valid());
        QVERIFY(!PluginManifest::parse("{}").valid());
    }
};
QTEST_MAIN(TestPluginManifest)
#include "test_pluginmanifest.moc"
