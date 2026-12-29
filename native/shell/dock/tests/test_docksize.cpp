// SPDX-License-Identifier: AGPL-3.0-or-later
// Dock size in pixels (20 to 64) and magnification as a level (0 to 100), through the real callers: the command line,
// dock.json, the running controller and the shell socket's words.
#include <QGuiApplication>
#include <QTemporaryDir>
#include <QtTest>

#include "dockcli.h"
#include "dockcontroller.h"
#include "dockipc.h"

class DockSize : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    int n = 0;

    QString file(const QByteArray &json) {
        const QString p = tmp.path() + QStringLiteral("/%1.json").arg(++n);
        if (!json.isEmpty()) {
            QFile f(p);
            if (f.open(QIODevice::WriteOnly)) f.write(json);
        }
        return p;
    }
    static QByteArray bytes(const QString &p) {
        QFile f(p);
        return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
    }
    static QJsonObject json(const QString &p) { return QJsonDocument::fromJson(bytes(p)).object(); }
    std::unique_ptr<DockController> dock(const QString &config, QSize out = QSize(1920, 1080)) {
        DockController::Options o;
        o.configPath = config;
        o.modePath = tmp.path() + QStringLiteral("/desktop.json");
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.swaySocket = tmp.path() + QStringLiteral("/none");
        o.engine = QStringLiteral("sway");
        auto d = std::make_unique<DockController>(o);
        d->setOutputSize(out);
        return d;
    }
    static int cli(const QString &p, const QStringList &args, QString *out = nullptr) {
        QString o, e;
        const int rc = DockCli::run(args, p, &o, &e, {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")});
        if (out) *out = o.trimmed();
        return rc;
    }

private slots:
    void commandLineSetsAndReadsNumbers() {
        const QString p = file({});
        QCOMPARE(cli(p, {"set", "size", "24"}), 0);
        QCOMPARE(json(p)["size"].toInt(), 24);
        QString out;
        cli(p, {"get", "size"}, &out);
        QCOMPARE(out, QStringLiteral("24"));
        QCOMPARE(cli(p, {"set", "magnify", "30"}), 0);
        QCOMPARE(json(p)["magnify"].toInt(), 30);
        cli(p, {"get", "magnify"}, &out);
        QCOMPARE(out, QStringLiteral("30"));
        const QByteArray before = bytes(p);
        for (const char *bad : {"19", "65", "-1", "24.5", "huge", ""}) QVERIFY2(cli(p, {"set", "size", bad}) != 0, bad);
        for (const char *bad : {"101", "-1", "lots"}) QVERIFY2(cli(p, {"set", "magnify", bad}) != 0, bad);
        QCOMPARE(bytes(p), before);
    }
    void oldWordsKeepTheirSizeAndAreNotRewritten_data() {
        QTest::addColumn<QByteArray>("size");
        QTest::addColumn<int>("icon");
        QTest::newRow("small") << QByteArray("small") << 28;
        QTest::newRow("medium") << QByteArray("medium") << 36;
        QTest::newRow("large") << QByteArray("large") << 48;
    }
    void oldWordsKeepTheirSizeAndAreNotRewritten() {
        QFETCH(QByteArray, size);
        QFETCH(int, icon);
        for (const bool magnify : {true, false}) {
            const QByteArray text = "{\"size\":\"" + size + "\",\"magnify\":" + (magnify ? "true" : "false") + "}";
            const QString p = file(text);
            auto d = dock(p);
            QCOMPARE(d->iconSize(), icon);
            QCOMPARE(d->magnify(), magnify);
            // today's growth room beside the strip: 55 percent of the icon when on, the 16 px hover room when off
            QCOMPARE(d->stripRect().y(), magnify ? qMax(16, qRound(icon * 0.55)) : 16);
            QCOMPARE(bytes(p), text);
            // another key written by the command line leaves both words as they were
            QCOMPARE(cli(p, {"pin", "chromium"}), 0);
            QCOMPARE(json(p)["size"].toString(), QString::fromLatin1(size));
            QVERIFY(json(p)["magnify"].isBool());
            QCOMPARE(json(p)["magnify"].toBool(), magnify);
        }
    }
    void numbersAndBadValuesInTheFile_data() {
        QTest::addColumn<QByteArray>("text");
        QTest::addColumn<int>("icon");
        QTest::addColumn<int>("bandWhenMagnified");   // stripRect().y()
        QTest::newRow("20") << QByteArray(R"({"size":20})") << 20 << 16;
        QTest::newRow("64") << QByteArray(R"({"size":64})") << 64 << 16;
        QTest::newRow("magnify 100") << QByteArray(R"({"size":48,"magnify":100})") << 48 << 48;
        QTest::newRow("magnify 0") << QByteArray(R"({"size":48,"magnify":0})") << 48 << 16;
        QTest::newRow("too big") << QByteArray(R"({"size":999,"magnify":500})") << 64 << 64;
        QTest::newRow("too small") << QByteArray(R"({"size":5,"magnify":-4})") << 20 << 16;
        QTest::newRow("text") << QByteArray(R"({"size":"huge","magnify":"lots"})") << 28 << 16;
        QTest::newRow("null and list") << QByteArray(R"({"size":null,"magnify":[1]})") << 28 << 16;
        QTest::newRow("missing") << QByteArray(R"({})") << 28 << 16;
    }
    void numbersAndBadValuesInTheFile() {
        QFETCH(QByteArray, text);
        QFETCH(int, icon);
        QFETCH(int, bandWhenMagnified);
        const QString p = file(text);
        auto d = dock(p);
        QCOMPARE(d->iconSize(), icon);
        QCOMPARE(d->stripRect().y(), bandWhenMagnified);
        QCOMPARE(bytes(p), text);
    }
    void shrinkingToFitKeepsTheChosenNumber() {
        const QString p = file(R"({"size":64})");
        auto d = dock(p, QSize(800, 600));
        QVERIFY2(d->iconSize() < 64 && d->iconSize() >= 20, qPrintable(QString::number(d->iconSize())));
        QCOMPARE(d->settings()->config().size, QStringLiteral("64"));
        QCOMPARE(bytes(p), QByteArray(R"({"size":64})"));
        d->setOutputSize(QSize(3840, 1200));
        QCOMPARE(d->iconSize(), 64);
    }
    // a long row at a large size: the icons give up a little before the card is squeezed until its title is cut off
    void theCardKeepsRoomForItsTitleInALargeFullDock() {
        LayoutInput in;
        in.size = QStringLiteral("64");
        in.zones = {QVector<int>(20, 2), {2}};
        in.pillZoneIndex = 1;
        in.pillWidthPx = 600;
        const Layout l = DockLayout::compute(in);
        QVERIFY(l.iconSize < 64);
        QVERIFY2(l.pillRect.width() >= int(std::lround(185 * l.iconSize / 28.0)), qPrintable(QString::number(l.pillRect.width())));
    }
    void verticalDockTakesTheNumber() {
        for (const char *side : {"left", "right"}) {
            auto d = dock(file(QByteArray(R"({"size":48,"position":")") + side + "\"}"));
            QCOMPARE(d->iconSize(), 48);
            QCOMPARE(d->stripRect().width(), qRound(48 * 20.0 / 28) * 2);
        }
    }
    void gapsScaleWithTheSize() {
        auto gap = [&](int size) {
            auto d = dock(file("{\"size\":" + QByteArray::number(size) + "}"), QSize(3840, 1200));
            const QVariantList z = d->zoneRects();
            return z.at(1).toMap()["x"].toInt() - z.at(0).toMap()["x"].toInt() - z.at(0).toMap()["width"].toInt();
        };
        QCOMPARE(gap(28), 9);
        QCOMPARE(gap(64), qRound(9 * 64 / 28.0));
        QCOMPARE(gap(20), qRound(9 * 20 / 28.0));
    }
    void previewShowsLiveAndIsNeverWritten() {
        const QByteArray text = R"({"size":"small"})";
        const QString p = file(text);
        auto d = dock(p);
        QVERIFY(DockIpc::isCommand(QStringLiteral("preview size 40")));
        QVERIFY(DockIpc::isCommand(QStringLiteral("preview magnify 70")));
        QVERIFY(DockIpc::isCommand(QStringLiteral("preview end")));
        for (const char *bad : {"preview size 999", "preview size", "preview magnify x", "preview position left", "preview"})
            QVERIFY2(!DockIpc::isCommand(QString::fromLatin1(bad)), bad);
        d->handleCommand(QStringLiteral("preview size 40"));
        d->handleCommand(QStringLiteral("preview magnify 100"));
        QCOMPARE(d->iconSize(), 40);
        QCOMPARE(d->stripRect().y(), 40);
        QCOMPARE(bytes(p), text);
        // another write while previewing (a pin) does not carry the preview into the file
        QVERIFY(d->settings()->setPinned({QStringLiteral("chromium")}));
        QCOMPARE(json(p)["size"].toString(), QStringLiteral("small"));
        d->handleCommand(QStringLiteral("preview end"));
        QCOMPARE(d->iconSize(), 28);
    }
    void previewEndTakesWhatWasWrittenMeanwhile() {
        const QString p = file(R"({"size":"small"})");
        auto d = dock(p);
        d->handleCommand(QStringLiteral("preview size 40"));
        QCOMPARE(cli(p, {"set", "size", "44"}), 0);   // the Settings app, or a terminal, on release
        d->handleCommand(QStringLiteral("preview end"));
        QCOMPARE(d->iconSize(), 44);
    }
    void settingTheSameSizeDoesNotRewrite() {
        const QByteArray text = R"({"size":"small","magnify":true})";
        const QString p = file(text);
        auto d = dock(p);
        QVERIFY(d->settings()->set(QStringLiteral("size"), QStringLiteral("28")));
        QVERIFY(d->settings()->set(QStringLiteral("magnify"), QStringLiteral("55")));
        QCOMPARE(bytes(p), text);
        QVERIFY(d->settings()->set(QStringLiteral("size"), QStringLiteral("30")));
        QCOMPARE(json(p)["size"].toInt(), 30);
    }
    void theDocksOwnMenuTicksTheWordForItsNumber() {
        auto d = dock(file(R"({"size":36,"magnify":30})"));
        d->openStripMenu(1, 1);
        bool medium = false, magnify = false;
        for (const QVariant &v : d->menuRows()) {
            const QVariantMap r = v.toMap();
            if (r["id"].toString() == "size")
                for (const QVariant &c : r["children"].toList())
                    if (c.toMap()["id"].toString() == "dock-set:size:medium") medium = c.toMap()["current"].toBool();
            if (r["id"].toString().startsWith(QLatin1String("dock-set:magnify"))) magnify = r["current"].toBool();
        }
        QVERIFY(medium);
        QVERIFY(magnify);
    }
};

int main(int argc, char **argv) {
    QGuiApplication app(argc, argv);
    DockSize t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_docksize.moc"
