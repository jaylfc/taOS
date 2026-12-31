// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QDir>
#include <QFile>
#include <QIcon>
#include <QPixmap>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QRegion>
#include <QSaveFile>
#include <QTemporaryDir>
#include <QUrl>
#include <QtTest>

#include "accentsource.h"
#include "glassregion.h"
#include "iconcheck.h"

static QVariantMap makeRect(qreal x, qreal y, qreal w, qreal h, qreal r) {
    return {
        {QStringLiteral("x"), x},
        {QStringLiteral("y"), y},
        {QStringLiteral("width"), w},
        {QStringLiteral("height"), h},
        {QStringLiteral("radius"), r},
    };
}

static bool writeFile(const QString &path, const QByteArray &content) {
    QFile f(path);
    if (!f.open(QIODevice::WriteOnly | QIODevice::Truncate)) return false;
    return f.write(content) == content.size();
}

// A home of its own for one test, and the choice saved the way taOS does it: written beside, then renamed.
struct AccentHome {
    QTemporaryDir dir;
    AccentHome() {
        QDir().mkpath(dir.path() + "/.config/taos");
        qputenv("HOME", dir.path().toUtf8());
        qputenv("XDG_CONFIG_HOME", (dir.path() + "/.config").toUtf8());
        qputenv("XDG_DATA_HOME", (dir.path() + "/.local/share").toUtf8());
        qputenv("TAOS_APPEARANCE", file().toUtf8());
        qputenv("TAOS_SYSTEM_APPEARANCE", (dir.path() + "/etc/taos/appearance.json").toUtf8());
        qputenv("TAOS_THEME_DIR", (dir.path() + "/themes").toUtf8());
        qputenv("TAOS_SYSTEM_THEME_DIR", (dir.path() + "/sys-themes").toUtf8());
    }
    QString file() const { return dir.path() + "/.config/taos/appearance.json"; }
    void save(const QByteArray &json) {
        QSaveFile f(file());
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(json);
        QVERIFY(f.commit());
    }
};

class TestGlassRegion : public QObject {
    Q_OBJECT
private slots:
    void iconCheckSeesPixelsNotNames() {
        QPixmap red(16, 16);
        red.fill(Qt::red);
        QPixmap clear(16, 16);
        clear.fill(Qt::transparent);
        QVERIFY(IconCheck::draws(QVariant::fromValue(QIcon(red))));
        QVERIFY(!IconCheck::draws(QVariant::fromValue(QIcon(clear))));
        QVERIFY(!IconCheck::draws(QVariant::fromValue(QIcon())));
        QVERIFY(!IconCheck::draws(QVariant::fromValue(QIcon(QStringLiteral("/no/such/icon.svg")))));
        QVERIFY(!IconCheck::draws(QVariant()));
    }

    void emptyGivesNullRegion() {
        GlassRegion gr;
        gr.setRects({});
        QVERIFY(gr.region().isNull());
        QVERIFY(gr.region().isEmpty());
    }

    void oneRectangleRadiusZero() {
        GlassRegion gr;
        gr.setRects({makeRect(10, 20, 100, 40, 0)});
        const QRegion r = gr.region();
        QCOMPARE(r.boundingRect(), QRect(10, 20, 100, 40));
        QVERIFY(r.contains(QPoint(10, 20)));
        QVERIFY(r.contains(QPoint(109, 59)));
        QVERIFY(!r.contains(QPoint(9, 20)));
    }

    void oneRectangleRoundedCorners() {
        GlassRegion gr;
        gr.setRects({makeRect(0, 0, 100, 40, 16)});
        const QRegion r = gr.region();
        QCOMPARE(r.boundingRect(), QRect(0, 0, 100, 40));
        // Sharp corners must be cut out; centre and mid-edges must be inside.
        QVERIFY(!r.contains(QPoint(0, 0)));
        QVERIFY(!r.contains(QPoint(99, 0)));
        QVERIFY(!r.contains(QPoint(0, 39)));
        QVERIFY(!r.contains(QPoint(99, 39)));
        QVERIFY(r.contains(QPoint(50, 0)));
        QVERIFY(r.contains(QPoint(50, 20)));
        QVERIFY(r.contains(QPoint(0, 20)));
        QVERIFY(r.contains(QPoint(99, 20)));
    }

    void radiusLargerThanHalfClampsCleanly() {
        GlassRegion gr;
        gr.setRects({makeRect(0, 0, 80, 40, 999)});
        const QRegion r = gr.region();
        QCOMPARE(r.boundingRect(), QRect(0, 0, 80, 40));
        QVERIFY(!r.contains(QPoint(0, 0)));
        QVERIFY(r.contains(QPoint(40, 20)));
        QVERIFY(r.contains(QPoint(0, 20)));
    }

    void twoSeparateRectanglesHaveGapBetweenThem() {
        GlassRegion gr;
        gr.setRects({
            makeRect(0, 0, 100, 40, 20),
            makeRect(112, 0, 200, 40, 20),
        });
        const QRegion r = gr.region();
        QVERIFY(r.contains(QPoint(50, 20)));
        QVERIFY(r.contains(QPoint(200, 20)));
        // 12 px gap between islands must NOT be blurred.
        QVERIFY(!r.contains(QPoint(105, 20)));
        QVERIFY(!r.contains(QPoint(106, 0)));
        QVERIFY(!r.contains(QPoint(106, 39)));
    }

    void scaleOneAndOnePointFive() {
        GlassRegion gr;
        gr.setScale(1.0);
        gr.setRects({makeRect(10, 10, 100, 40, 10)});
        QCOMPARE(gr.region().boundingRect(), QRect(10, 10, 100, 40));

        gr.setScale(1.5);
        QCOMPARE(gr.region().boundingRect(), QRect(15, 15, 150, 60));
        QVERIFY(!gr.region().contains(QPoint(15, 15)));
        QVERIFY(gr.region().contains(QPoint(90, 45)));
    }

    void qmlLoaderPreservesQRegionType() {
        QQmlEngine engine;
        engine.addImportPath(QCoreApplication::applicationDirPath());
        QQmlComponent comp(&engine);
        comp.setData(
            "import QtQuick\n"
            "import org.taos.kwin.glassregion 1.0\n"
            "QtObject {\n"
            "  property var decorationMask: shape.region\n"
            "  property GlassRegion shape: GlassRegion {\n"
            "    rects: [{x: 0, y: 0, width: 80, height: 40, radius: 12}]\n"
            "  }\n"
            "}\n",
            QUrl(QStringLiteral("inline.qml")));
        QVERIFY2(comp.isReady(), qPrintable(comp.errorString()));
        std::unique_ptr<QObject> obj(comp.create());
        QVERIFY(obj);
        const QVariant v = obj->property("decorationMask");
        QCOMPARE(v.typeId(), QMetaType::QRegion);
        const QRegion r = v.value<QRegion>();
        QCOMPARE(r.boundingRect(), QRect(0, 0, 80, 40));
        QVERIFY(!r.contains(QPoint(0, 0)));
        QVERIFY(r.contains(QPoint(40, 20)));
    }

    void accentDefaultsToGraphiteDark() {
        QTemporaryDir home;
        QVERIFY(home.isValid());
        qputenv("HOME", home.path().toUtf8());
        qputenv("XDG_CONFIG_HOME", (home.path() + "/.config").toUtf8());
        qputenv("XDG_DATA_HOME", (home.path() + "/.local/share").toUtf8());
        qputenv("TAOS_APPEARANCE", (home.path() + "/.config/taos/appearance.json").toUtf8());
        qputenv("TAOS_SYSTEM_APPEARANCE", (home.path() + "/etc/taos/appearance.json").toUtf8());
        qputenv("TAOS_THEME_DIR", (home.path() + "/themes").toUtf8());
        qputenv("TAOS_SYSTEM_THEME_DIR", (home.path() + "/sys-themes").toUtf8());

        GlassRegion gr;
        // default graphite dark accent
        QCOMPARE(gr.accent().name(QColor::HexArgb).toUpper(), QStringLiteral("#FF4FD8B4"));
    }

    void accentFollowsPaletteAndMode() {
        QTemporaryDir home;
        QVERIFY(home.isValid());
        const QString cfg = home.path() + "/.config/taos";
        QVERIFY(QDir().mkpath(cfg));
        qputenv("HOME", home.path().toUtf8());
        qputenv("XDG_CONFIG_HOME", (home.path() + "/.config").toUtf8());
        qputenv("XDG_DATA_HOME", (home.path() + "/.local/share").toUtf8());
        qputenv("TAOS_APPEARANCE", (cfg + "/appearance.json").toUtf8());
        qputenv("TAOS_SYSTEM_APPEARANCE", (home.path() + "/etc/taos/appearance.json").toUtf8());
        qputenv("TAOS_THEME_DIR", (home.path() + "/themes").toUtf8());
        qputenv("TAOS_SYSTEM_THEME_DIR", (home.path() + "/sys-themes").toUtf8());
        QVERIFY(writeFile(cfg + "/appearance.json",
            "{\"theme\":\"graphite-ice\",\"mode\":\"light\"}"));

        GlassRegion gr;
        QCOMPARE(gr.accent().name(QColor::HexArgb).toUpper(), QStringLiteral("#FF1F5FD1"));
    }

    void accentIsThatOfThePaletteOverAnyTheme() {
        AccentHome h;
        h.save("{\"theme\":\"graphite\",\"palette\":\"graphite-ice\",\"mode\":\"dark\"}");
        GlassRegion gr;
        QCOMPARE(gr.accent().name().toUpper(), QStringLiteral("#7FB2FF"));
        QSignalSpy spy(&gr, &GlassRegion::accentChanged);
        h.save("{\"theme\":\"graphite\",\"mode\":\"dark\"}");
        QVERIFY(spy.wait(2000));
        QCOMPARE(gr.accent().name().toUpper(), QStringLiteral("#4FD8B4"));
    }

    void everyWindowAsksTheSameSource() {
        AccentHome h;
        h.save("{\"theme\":\"graphite\",\"mode\":\"dark\"}");
        GlassRegion one, two;
        QCOMPARE(AccentSource::shared().use_count(), 3L);   // the two windows and this call
        QSignalSpy a(&one, &GlassRegion::accentChanged), b(&two, &GlassRegion::accentChanged);
        h.save("{\"theme\":\"graphite\",\"mode\":\"light\"}");
        QVERIFY(a.wait(2000));
        QCOMPARE(a.count(), 1);
        QCOMPARE(b.count(), 1);
        QCOMPARE(one.accent(), two.accent());
    }

    void automaticModeTurnsWithTheClock() {
        AccentHome h;
        h.save("{\"theme\":\"graphite\",\"palette\":\"graphite-ice\",\"mode\":\"auto\"}");
        AccentSource s;
        QCOMPARE(s.colorAt(QDateTime(QDate(2026, 12, 31), QTime(12, 0))).name().toUpper(), QStringLiteral("#1F5FD1"));
        QCOMPARE(s.colorAt(QDateTime(QDate(2026, 12, 31), QTime(23, 0))).name().toUpper(), QStringLiteral("#7FB2FF"));
    }

    void accentFallsBackOnBrokenFile() {
        QTemporaryDir home;
        QVERIFY(home.isValid());
        const QString cfg = home.path() + "/.config/taos";
        const QString etc = home.path() + "/etc/taos";
        QVERIFY(QDir().mkpath(cfg));
        QVERIFY(QDir().mkpath(etc));
        qputenv("HOME", home.path().toUtf8());
        qputenv("XDG_CONFIG_HOME", (home.path() + "/.config").toUtf8());
        qputenv("XDG_DATA_HOME", (home.path() + "/.local/share").toUtf8());
        qputenv("TAOS_APPEARANCE", (cfg + "/appearance.json").toUtf8());
        qputenv("TAOS_SYSTEM_APPEARANCE", (etc + "/appearance.json").toUtf8());
        qputenv("TAOS_THEME_DIR", (home.path() + "/themes").toUtf8());
        qputenv("TAOS_SYSTEM_THEME_DIR", (home.path() + "/sys-themes").toUtf8());
        // system file is valid and different; a broken user file must not fall through to it
        QVERIFY(writeFile(etc + "/appearance.json",
            "{\"theme\":\"graphite-ice\",\"mode\":\"light\"}"));
        QVERIFY(writeFile(cfg + "/appearance.json", "{not json"));

        GlassRegion gr;
        // broken user appearance keeps default graphite dark, not the system file
        QCOMPARE(gr.accent().name(QColor::HexArgb).toUpper(), QStringLiteral("#FF4FD8B4"));
        QVERIFY(gr.accent().isValid());
    }

    void accentFallsBackToInkWhenContrastTooLow() {
        QTemporaryDir home;
        QVERIFY(home.isValid());
        const QString cfg = home.path() + "/.config/taos";
        const QString themeDir = home.path() + "/themes/pale/theme.json";
        QVERIFY(QDir().mkpath(cfg));
        QVERIFY(QDir().mkpath(QFileInfo(themeDir).absolutePath()));
        qputenv("HOME", home.path().toUtf8());
        qputenv("XDG_CONFIG_HOME", (home.path() + "/.config").toUtf8());
        qputenv("XDG_DATA_HOME", (home.path() + "/.local/share").toUtf8());
        qputenv("TAOS_APPEARANCE", (cfg + "/appearance.json").toUtf8());
        qputenv("TAOS_SYSTEM_APPEARANCE", (home.path() + "/etc/taos/appearance.json").toUtf8());
        qputenv("TAOS_THEME_DIR", (home.path() + "/themes").toUtf8());
        qputenv("TAOS_SYSTEM_THEME_DIR", (home.path() + "/sys-themes").toUtf8());
        // pale accent on light glass -> low contrast, should fall back to ink (dark text)
        const QByteArray theme = "{"
            "\"id\":\"pale\",\"name\":\"Pale\",\"description\":\"d\",\"variants\":[\"light\"],"
            "\"colors\":{\"light\":{"
            "\"ground\":\"#EBEBEC\",\"surface\":\"#F5F5F6\",\"raised\":\"#FAFAFA\","
            "\"stroke\":\"#00000017\",\"hairline\":\"#00000017\","
            "\"text\":\"#161617\",\"textSecondary\":\"#55555A\",\"textTertiary\":\"#606065\","
            "\"accent\":\"#E8E8E8\",\"accentText\":\"#161617\","
            "\"warning\":\"#8A5E00\",\"danger\":\"#B3392F\",\"ok\":\"#2B7650\","
            "\"series1\":\"#161617B3\",\"series2\":\"#16161759\","
            "\"selection\":\"#0000001A\",\"focusRing\":\"#161617\","
            "\"live\":\"#0D7F68\",\"track\":\"#0000000F\",\"scrollbar\":\"#00000038\""
            "}}}";
        QVERIFY(writeFile(themeDir, theme));
        QVERIFY(writeFile(cfg + "/appearance.json",
            "{\"theme\":\"pale\",\"mode\":\"light\"}"));

        GlassRegion gr;
        // falls back to ink (text) because accent is too close to light glass
        QCOMPARE(gr.accent().name(QColor::HexArgb).toUpper(), QStringLiteral("#FF161617"));
    }

    void accentFollowsFileReplacedByRename() {
        QTemporaryDir home;
        QVERIFY(home.isValid());
        const QString cfg = home.path() + "/.config/taos";
        QVERIFY(QDir().mkpath(cfg));
        qputenv("HOME", home.path().toUtf8());
        qputenv("XDG_CONFIG_HOME", (home.path() + "/.config").toUtf8());
        qputenv("XDG_DATA_HOME", (home.path() + "/.local/share").toUtf8());
        qputenv("TAOS_APPEARANCE", (cfg + "/appearance.json").toUtf8());
        qputenv("TAOS_SYSTEM_APPEARANCE", (home.path() + "/etc/taos/appearance.json").toUtf8());
        qputenv("TAOS_THEME_DIR", (home.path() + "/themes").toUtf8());
        qputenv("TAOS_SYSTEM_THEME_DIR", (home.path() + "/sys-themes").toUtf8());
        QVERIFY(writeFile(cfg + "/appearance.json",
            "{\"theme\":\"graphite\",\"mode\":\"dark\"}"));

        GlassRegion gr;
        QCOMPARE(gr.accent().name(QColor::HexArgb).toUpper(), QStringLiteral("#FF4FD8B4"));

        QSignalSpy spy(&gr, &GlassRegion::accentChanged);
        // replace by rename (like atomic save)
        const QString tmp = cfg + "/appearance.json.tmp";
        QVERIFY(writeFile(tmp, "{\"theme\":\"graphite-warm\",\"mode\":\"dark\"}"));
        QVERIFY(QFile::remove(cfg + "/appearance.json"));
        QVERIFY(QFile::rename(tmp, cfg + "/appearance.json"));

        QVERIFY(spy.wait(2000));
        QCOMPARE(gr.accent().name(QColor::HexArgb).toUpper(), QStringLiteral("#FFE8B26A"));
    }

    void mainQmlLoadsBothStylesAndPopulatesDecorationMask() {
        QTemporaryDir stubDir;
        QVERIFY(stubDir.isValid());
        const QString modDir = stubDir.path() + QStringLiteral("/org/kde/kwin/decoration");
        QVERIFY(QDir().mkpath(modDir));
        QVERIFY(writeFile(modDir + QStringLiteral("/qmldir"),
            "module org.kde.kwin.decoration\n"
            "Decoration 1.0 Decoration.qml\n"
            "DecorationButton 1.0 DecorationButton.qml\n"
            "DecorationOptions 1.0 DecorationOptions.qml\n"));
        QVERIFY(writeFile(modDir + QStringLiteral("/Decoration.qml"),
            "import QtQuick\n"
            "Item {\n"
            "  width: 852; height: 660\n"
            "  property bool alpha: true\n"
            "  property var borders: QtObject { property int left: 0; property int right: 0; property int top: 0; property int bottom: 0 }\n"
            "  property var maximizedBorders: QtObject { property int left: 0; property int right: 0; property int top: 0; property int bottom: 0 }\n"
            "  property var extendedBorders: QtObject { property int left: 0; property int right: 0; property int top: 0; property int bottom: 0 }\n"
            "  property var padding: QtObject { property int left: 0; property int right: 0; property int top: 0; property int bottom: 0 }\n"
            "  property var decoration: QtObject {\n"
            "    signal configChanged()\n"
            "    property var cfg: ({ style: 'islands', hideInactive: false, scheme: 'dark', animations: false })\n"
            "    property var client: QtObject {\n"
            "      property bool maximized: false\n"
            "      property bool active: true\n"
            "      property bool closeable: true\n"
            "      property bool minimizeable: true\n"
            "      property bool maximizeable: true\n"
            "      property string caption: 'Sample Window'\n"
            "      property var icon: null\n"
            "    }\n"
            "    function readConfig(key, defVal) { return cfg.hasOwnProperty(key) ? cfg[key] : defVal; }\n"
            "    function installTitleItem(item) {}\n"
            "  }\n"
            "}\n"));
        QVERIFY(writeFile(modDir + QStringLiteral("/DecorationButton.qml"),
            "import QtQuick\n"
            "Item {\n"
            "  property int buttonType: 0\n"
            "  property bool hovered: false\n"
            "  property bool pressed: false\n"
            "}\n"));
        QVERIFY(writeFile(modDir + QStringLiteral("/DecorationOptions.qml"),
            "import QtQuick\n"
            "QtObject {\n"
            "  property var deco: null\n"
            "  property color titleBarColor: '#1C1C1F'\n"
            "  enum DecorationButton {\n"
            "    DecorationButtonClose = 1,\n"
            "    DecorationButtonMinimize = 2,\n"
            "    DecorationButtonMaximizeRestore = 3\n"
            "  }\n"
            "}\n"));

        QQmlEngine engine;
        engine.addImportPath(stubDir.path());
        engine.addImportPath(QCoreApplication::applicationDirPath());

        const QString mainQmlPath = QStringLiteral(TAOS_DECO_UI_DIR) + QStringLiteral("/main.qml");
        QQmlComponent comp(&engine, QUrl::fromLocalFile(mainQmlPath));
        QVERIFY2(comp.isReady(), qPrintable(comp.errorString()));

        std::unique_ptr<QObject> root(comp.create());
        QVERIFY2(root != nullptr, qPrintable(comp.errorString()));

        // Verify Islands style loaded cleanly (Loader.Ready == 1) and produced a 2-island QRegion with a gap.
        QObject *styleLoader = nullptr;
        for (QObject *child : root->findChildren<QObject *>()) {
            if (child->metaObject()->className() == QByteArray("QQuickLoader") &&
                child->property("source").toUrl().toString().contains(QStringLiteral("Frame.qml"))) {
                styleLoader = child;
                break;
            }
        }
        QVERIFY2(styleLoader != nullptr, "styleLoader not found");
        QCOMPARE(styleLoader->property("status").toInt(), 1); // Loader.Ready
        QVERIFY(styleLoader->property("item").value<QObject *>() != nullptr);

        QVariant maskVar = root->property("decorationMask");
        QCOMPARE(maskVar.typeId(), QMetaType::QRegion);
        QRegion islandsMask = maskVar.value<QRegion>();
        QVERIFY2(!islandsMask.isEmpty(), "Islands decorationMask must not be empty");
        // As KWin 6.3's Aurorae Decoration::updateBlur does before it uses the mask.
        QObject *padding = root->property("padding").value<QObject *>();
        QVERIFY(padding != nullptr);
        const QPoint kwinOffset(-padding->property("left").toInt() + 1, -padding->property("top").toInt() + 1);
        islandsMask.translate(kwinOffset);
        // In window coordinates: Island 1 is [0..107], the gap [108..115], Island 2 starts at 116, all 40 px high.
        QCOMPARE(islandsMask.boundingRect().topLeft(), QPoint(0, 0));
        QCOMPARE(islandsMask.boundingRect().height(), 40);
        QVERIFY(islandsMask.contains(QPoint(50, 20)));
        QVERIFY(!islandsMask.contains(QPoint(112, 20)));
        QVERIFY(islandsMask.contains(QPoint(160, 20)));

        // Switch to Glass style via frameStyle property and verify Loader.Ready + single full-frame QRegion.
        QVERIFY(root->setProperty("frameStyle", QStringLiteral("glass")));
        QCOMPARE(styleLoader->property("status").toInt(), 1); // Loader.Ready
        QVERIFY(styleLoader->property("source").toUrl().toString().endsWith(QStringLiteral("GlassFrame.qml")));
        QVERIFY(styleLoader->property("item").value<QObject *>() != nullptr);

        maskVar = root->property("decorationMask");
        QCOMPARE(maskVar.typeId(), QMetaType::QRegion);
        QRegion glassMask = maskVar.value<QRegion>();
        QVERIFY2(!glassMask.isEmpty(), "Glass decorationMask must not be empty");
        QVERIFY(glassMask.contains(QPoint(400, 300)));
        // The whole window and nothing of the shadow around it: 852x660 less the padding of 26+26 and 18+34.
        QCOMPARE(glassMask.translated(kwinOffset).boundingRect(), QRect(0, 0, 800, 608));

        // Switch back to Islands with hideInactive=true and active=false -> decorationMask must become empty.
        QVERIFY(root->setProperty("frameStyle", QStringLiteral("islands")));
        QCOMPARE(styleLoader->property("status").toInt(), 1);
        QVERIFY(root->setProperty("hideInactive", true));
        QObject *deco = root->property("decoration").value<QObject *>();
        QVERIFY(deco != nullptr);
        QObject *client = deco->property("client").value<QObject *>();
        QVERIFY(client != nullptr);
        QVERIFY(client->setProperty("active", false));

        maskVar = root->property("decorationMask");
        QCOMPARE(maskVar.typeId(), QMetaType::QRegion);
        QVERIFY2(maskVar.value<QRegion>().isEmpty(), "Hidden inactive islands must have empty decorationMask");
    }
};

QTEST_MAIN(TestGlassRegion)
#include "test_glassregion.moc"
