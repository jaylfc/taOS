// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QQmlComponent>
#include <QQmlContext>
#include <QQmlEngine>
#include <QtTest>
#include <unistd.h>

#include "thememanager.h"
#include "testenv.h"

static void writeAppearance(const QString &path, const QString &theme, const QString &mode) {
    Appearance a;
    a.theme = theme;
    a.mode = mode;
    QVERIFY(AppearanceFile::write(path, a));
}

class TestThemeManager : public QObject {
    Q_OBJECT
    static ThemeManager::Options baseOpts() {
        ThemeManager::Options o;
        o.transitionMs = 0;
        return o;
    }
private slots:
    void newPersonGetsGraphiteDark() {
        TestHome h;
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QCOMPARE(m.themeId(), QStringLiteral("graphite"));
        QCOMPARE(m.mode(), QStringLiteral("dark"));
        QCOMPARE(m.variant(), QStringLiteral("dark"));
        QCOMPARE(t.ground().name().toUpper(), QStringLiteral("#181A1F"));
        QCOMPARE(t.surface().name().toUpper(), QStringLiteral("#21242B"));
        QCOMPARE(t.raised().name().toUpper(), QStringLiteral("#2A2E37"));
    }
    void systemDefaultSeedsANewPerson() {
        TestHome h;
        writeAppearance(h.systemAppearance(), "graphite-warm", "light");
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QCOMPARE(m.paletteId(), QStringLiteral("graphite-warm"));
        QCOMPARE(m.variant(), QStringLiteral("light"));
    }
    void unknownSavedThemeFallsBackToGraphite() {
        TestHome h;
        writeAppearance(h.appearance(), "taos-default", "light");  // the removed indigo theme
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QCOMPARE(m.themeId(), QStringLiteral("graphite"));
        QCOMPARE(m.variant(), QStringLiteral("light"));
        // The choice is not rewritten behind the person's back.
        Appearance a;
        AppearanceFile::read(h.appearance(), &a);
        QCOMPARE(a.theme, QStringLiteral("taos-default"));
    }
    void fileChangeReloadsLiveAndEmits() {
        TestHome h;
        writeAppearance(h.appearance(), "graphite", "dark");
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QSignalSpy changed(&t, &Theme::changed);
        QSignalSpy appearance(&m, &ThemeManager::appearanceChanged);
        // What `taos-theme set` does: an atomic replace from another process.
        writeAppearance(h.appearance(), "graphite-ice", "light");
        QTRY_VERIFY_WITH_TIMEOUT(m.paletteId() == "graphite-ice", 3000);
        QVERIFY(changed.count() >= 1);
        QVERIFY(appearance.count() >= 1);
        QCOMPARE(m.variant(), QStringLiteral("light"));
        QCOMPARE(t.accent().name().toUpper(), QStringLiteral("#1F5FD1"));
        // And again, to prove the watch survives the replaced inode.
        writeAppearance(h.appearance(), "graphite-warm", "dark");
        QTRY_VERIFY_WITH_TIMEOUT(m.paletteId() == "graphite-warm", 3000);
        QCOMPARE(t.accent().name().toUpper(), QStringLiteral("#E8B26A"));
    }
    void windowButtonsFollowTheThemeAndThePersonLive() {
        TestHome h;
        writeAppearance(h.appearance(), "graphite", "dark");
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QCOMPARE(t.windowButtons(), QStringLiteral("left"));        // default
        QSignalSpy changed(&t, &Theme::changed);
        // The person's override arrives in the file, from another process (taos-theme set-buttons).
        Appearance a;
        a.theme = "graphite";
        a.mode = "dark";
        a.windowButtons = "right";
        QVERIFY(AppearanceFile::write(h.appearance(), a));
        QTRY_VERIFY_WITH_TIMEOUT(t.windowButtons() == "right", 3000);
        QVERIFY(changed.count() >= 1);
        QCOMPARE(m.windowButtonsChoice(), QStringLiteral("right"));
        // Picking a theme keeps the side.
        QVERIFY(m.setTheme("graphite-ice"));
        QCOMPARE(t.windowButtons(), QStringLiteral("right"));
        // The API: left, then back to the theme.
        QVERIFY(m.setWindowButtons("left"));
        QCOMPARE(t.windowButtons(), QStringLiteral("left"));
        Appearance saved;
        QVERIFY(AppearanceFile::read(h.appearance(), &saved));
        QCOMPARE(saved.windowButtons, QStringLiteral("left"));
        QCOMPARE(saved.palette, QStringLiteral("graphite-ice"));
        QVERIFY(m.setWindowButtons("theme"));
        QCOMPARE(m.windowButtonsChoice(), QStringLiteral("theme"));
        QVERIFY(AppearanceFile::read(h.appearance(), &saved));
        QVERIFY(saved.windowButtons.isEmpty());
        QVERIFY(!m.setWindowButtons("middle"));
    }
    void fileCreatedLaterIsPickedUp() {
        TestHome h;  // ~/.config/taos does not exist yet
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QCOMPARE(m.themeId(), QStringLiteral("graphite"));
        writeAppearance(h.appearance(), "graphite-ice", "dark");
        QTRY_VERIFY_WITH_TIMEOUT(m.paletteId() == "graphite-ice", 3000);
    }
    void boundQmlPropertyFollows() {
        TestHome h;
        writeAppearance(h.appearance(), "graphite", "dark");
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QQmlEngine engine;
        engine.rootContext()->setContextProperty("Theme", &t);
        QQmlComponent c(&engine);
        c.setData("import QtQuick\nItem { property color bg: Theme.ground; property color fg: Theme.text; property color dim: Qt.rgba(Theme.accent.r, 0, 0, 1) }", QUrl());
        QScopedPointer<QObject> o(c.create());
        QVERIFY2(o, qPrintable(c.errorString()));
        QCOMPARE(o->property("bg").value<QColor>(), QColor("#181A1F"));
        writeAppearance(h.appearance(), "graphite", "light");
        QTRY_VERIFY_WITH_TIMEOUT(o->property("bg").value<QColor>() == QColor("#EBEBEC"), 3000);
        QCOMPARE(o->property("fg").value<QColor>(), QColor("#161617"));
    }
    void crossFadeEndsOnTheTarget() {
        TestHome h;
        writeAppearance(h.appearance(), "graphite", "dark");
        Theme t;
        ThemeManager::Options o;
        o.transitionMs = 150;
        ThemeManager m(&t, o);
        QVERIFY(m.start());
        QSignalSpy changed(&t, &Theme::changed);
        m.setMode("light");
        QVERIFY(t.transitioning());
        QTRY_VERIFY_WITH_TIMEOUT(!t.transitioning(), 1500);
        QVERIFY(changed.count() >= 3);
        QCOMPARE(t.ground().name().toUpper(), QStringLiteral("#EBEBEC"));
    }
    void reducedMotionSwitchesAtOnce() {
        TestHome h;
        Theme t;
        ThemeManager::Options o;
        o.transitionMs = 150;
        o.reduceMotion = true;
        ThemeManager m(&t, o);
        QVERIFY(m.start());
        QSignalSpy changed(&t, &Theme::changed);
        m.setMode("light");
        QVERIFY(!t.transitioning());
        QCOMPARE(changed.count(), 1);
    }
    void autoModeWithAFakeClock() {
        TestHome h;
        writeAppearance(h.appearance(), "graphite-ice", "auto");
        QDateTime fake(QDate(2026, 11, 22), QTime(23, 30));
        ThemeManager::Options o = baseOpts();
        o.clock = [&] { return fake; };
        Theme t;
        ThemeManager m(&t, o);
        QVERIFY(m.start());
        QCOMPARE(m.mode(), QStringLiteral("auto"));
        QCOMPARE(m.variant(), QStringLiteral("dark"));
        QSignalSpy appearance(&m, &ThemeManager::appearanceChanged);
        fake = QDateTime(QDate(2026, 11, 23), QTime(7, 0));
        m.reload();  // what the minute timer does
        QCOMPARE(m.variant(), QStringLiteral("light"));
        QVERIFY(!t.dark());
        QCOMPARE(appearance.count(), 1);
        fake = QDateTime(QDate(2026, 11, 23), QTime(19, 1));
        m.reload();
        QCOMPARE(m.variant(), QStringLiteral("dark"));
        QVERIFY(m.announcementText().contains("auto"));
        QCOMPARE(m.announcementText(), QStringLiteral("Theme: taOS, palette Graphite + Ice, auto, dark now"));
    }
    void pickerModel() {
        TestHome h;
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        const QVariantList themes = m.themes();
        QCOMPARE(themes.size(), 1);
        QCOMPARE(themes[0].toMap()["name"].toString(), QStringLiteral("taOS"));
        QVERIFY(themes[0].toMap()["current"].toBool());
        QVariantList palettes = m.palettes();
        const QStringList names{"Theme's own colours", "Graphite", "Graphite + Ice", "Graphite + Mono", "Graphite + Warm"};
        QCOMPARE(palettes.size(), names.size());
        for (int i = 0; i < names.size(); ++i) QCOMPARE(palettes[i].toMap()["name"].toString(), names[i]);
        QVERIFY(palettes[0].toMap()["current"].toBool());
        QVERIFY(!palettes[2].toMap()["current"].toBool());
        QCOMPARE(palettes[2].toMap()["swatches"].toList().size(), 3);
        QCOMPARE(palettes[2].toMap()["swatches"].toList()[2].value<QColor>().name().toUpper(), QStringLiteral("#7FB2FF"));  // dark accent
        const QVariantList modes = m.modes();
        QCOMPARE(modes.size(), 3);
        QCOMPARE(modes[0].toMap()["id"].toString(), QStringLiteral("dark"));
        QVERIFY(modes[0].toMap()["current"].toBool());

        QSignalSpy spoken(&m, &ThemeManager::announce);
        QSignalSpy listChanged(&m, &ThemeManager::themesChanged);
        QVERIFY(m.setPalette("graphite-ice"));
        QCOMPARE(spoken.count(), 1);
        QCOMPARE(spoken[0][0].toString(), QStringLiteral("Palette: Graphite + Ice"));
        QVERIFY(listChanged.count() >= 1);
        palettes = m.palettes();
        QVERIFY(!palettes[0].toMap()["current"].toBool());
        QVERIFY(palettes[2].toMap()["current"].toBool());
        QVERIFY2(m.themes()[0].toMap()["current"].toBool(), "a palette does not change the theme");
        QVERIFY(m.setMode("light"));
        QCOMPARE(spoken.last()[0].toString(), QStringLiteral("Theme: taOS, palette Graphite + Ice, light"));
        // The chips show the swatches of the variant on screen.
        QCOMPARE(m.palettes()[2].toMap()["swatches"].toList()[2].value<QColor>().name().toUpper(), QStringLiteral("#1F5FD1"));
        QVERIFY(m.modes()[1].toMap()["current"].toBool());
        // Saved: a second process (or the next login) sees it.
        Appearance a;
        QVERIFY(AppearanceFile::read(h.appearance(), &a));
        QCOMPARE(a.palette, QStringLiteral("graphite-ice"));
        QCOMPARE(a.mode, QStringLiteral("light"));
        // Rejected choices change nothing.
        QVERIFY(!m.setTheme("nope"));
        QVERIFY(!m.setMode("purple"));
        QCOMPARE(m.paletteId(), QStringLiteral("graphite-ice"));
    }
    void ownWriteDoesNotLoopOrFlicker() {
        TestHome h;
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QVERIFY(m.setTheme("graphite-warm"));
        QSignalSpy changed(&t, &Theme::changed);
        QTest::qWait(300);  // the watcher sees our own atomic write
        QCOMPARE(changed.count(), 0);
    }
    void pinnedByCommandLineWinsOverTheFile() {
        TestHome h;
        writeAppearance(h.appearance(), "graphite-warm", "dark");
        Theme t;
        ThemeManager::Options o = baseOpts();
        o.pinnedVariant = "light";
        ThemeManager m(&t, o);
        QVERIFY(m.start());
        QCOMPARE(m.paletteId(), QStringLiteral("graphite-warm"));
        QCOMPARE(m.variant(), QStringLiteral("light"));
    }
    void newThirdPartyThemeAppearsInThePicker() {
        TestHome h;
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QCOMPARE(m.themes().size(), 1);
        QSignalSpy list(&m, &ThemeManager::themesChanged);
        writeTheme(h.userThemes(), "mine", goodTheme("mine"));
        QTRY_VERIFY_WITH_TIMEOUT(m.themes().size() == 2, 3000);
        QVERIFY(m.setTheme("mine"));
        QCOMPARE(t.accent().name().toUpper(), QStringLiteral("#7FB2FF"));
    }
    void sessionKeepsAWorldReadableCopyForTheGreeter() {
        TestHome h;
        QDir().mkpath(h.mirror());
        Theme t;
        ThemeManager::Options o = baseOpts();
        o.uid = 4242;
        ThemeManager m(&t, o);
        QVERIFY(m.start());
        QVERIFY(m.setTheme("graphite-ice"));
        const QString p = h.mirror() + "/4242.json";
        QVERIFY(QFile::exists(p));
        QVERIFY(QFile::permissions(p) & QFileDevice::ReadOther);
        Appearance a;
        AppearanceFile::read(p, &a);
        QCOMPARE(a.palette, QStringLiteral("graphite-ice"));
    }
    void noMirrorFolderMeansNoCopy() {
        TestHome h;  // the mirror folder is not created
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QVERIFY(m.setTheme("graphite-ice"));
        QVERIFY(!QFileInfo::exists(h.mirror()));
    }
    void paletteIsSeparateFromTheme() {
        TestHome h;
        QJsonObject px = goodTheme("parallax", "#FF6600");
        px["name"] = "Parallax";
        px["skin"] = QJsonObject{{"fontFamily", "DejaVu Sans"}, {"titleBarHeight", 30},
            {"windowButtons", QJsonObject{{"shape", "glyph"}, {"size", 14}, {"side", "right"}}}};
        px["layout"] = QJsonObject{{"dock", "cells"}, {"barStyle", "strip"}};
        QJsonObject wb = goodTheme("workbench", "#22AA44");
        wb["name"] = "Workbench";
        wb["layout"] = QJsonObject{{"topBar", false}, {"dock", "taskbar"}};
        wb["skin"] = QJsonObject{{"windowButtons", QJsonObject{{"shape", "square"}, {"side", "right"}}}};
        writeTheme(h.userThemes(), "parallax", px);
        writeTheme(h.userThemes(), "workbench", wb);
        Appearance a; a.theme = "parallax"; a.mode = "dark";
        QVERIFY(AppearanceFile::write(h.appearance(), a));
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QCOMPARE(m.themeId(), QStringLiteral("parallax"));
        QCOMPARE(m.paletteId(), QString());
        const QColor beforeAccent = t.accent();
        const QString beforeFont = t.fontStack();
        const int beforeTitle = t.titleBarHeight();
        const QString beforeButtons = t.buttonShape();
        const QString beforeDock = t.dockMode();
        // choose Ice palette: colours change, shape stays
        QVERIFY(m.setPalette("graphite-ice"));
        QCOMPARE(m.themeId(), QStringLiteral("parallax"));
        QCOMPARE(m.paletteId(), QStringLiteral("graphite-ice"));
        QVERIFY(t.accent() != beforeAccent);
        QCOMPARE(t.fontStack(), beforeFont);
        QCOMPARE(t.titleBarHeight(), beforeTitle);
        QCOMPARE(t.buttonShape(), beforeButtons);
        QCOMPARE(t.dockMode(), beforeDock);
        // choose Workbench theme: palette stays Ice
        QVERIFY(m.setTheme("workbench"));
        QCOMPARE(m.themeId(), QStringLiteral("workbench"));
        QCOMPARE(m.paletteId(), QStringLiteral("graphite-ice"));
        QVERIFY(m.setPalette("theme"));
        QVERIFY(m.paletteId().isEmpty());
    }
    void oldColourThemeFileMigrates() {
        TestHome h;
        writeAppearance(h.appearance(), "graphite-ice", "dark");
        Theme t;
        ThemeManager m(&t, baseOpts());
        QVERIFY(m.start());
        QCOMPARE(m.themeId(), QStringLiteral("graphite"));
        QCOMPARE(m.paletteId(), QStringLiteral("graphite-ice"));
        QCOMPARE(m.mode(), QStringLiteral("dark"));
    }
    void greeterShowsTheSystemDefaultThenThePersonsChoice() {
        TestHome h;
        QDir().mkpath(h.mirror());
        writeAppearance(h.systemAppearance(), "graphite", "dark");
        writeAppearance(h.mirror() + "/1001.json", "graphite-warm", "light");
        // A person's own home file must never be read by the greeter.
        writeAppearance(h.appearance(), "graphite-ice", "light");
        Theme t;
        ThemeManager::Options o = baseOpts();
        o.role = ThemeManager::Role::Greeter;
        ThemeManager m(&t, o);
        QVERIFY(m.start());
        QCOMPARE(m.themeId(), QStringLiteral("graphite"));
        QCOMPARE(m.variant(), QStringLiteral("dark"));
        m.previewUser(1001, getuid());
        QCOMPARE(m.paletteId(), QStringLiteral("graphite-warm"));
        QCOMPARE(m.variant(), QStringLiteral("light"));
        m.previewUser(1002);  // no copy: the system default
        QCOMPARE(m.themeId(), QStringLiteral("graphite"));
        QCOMPARE(m.variant(), QStringLiteral("dark"));
        // The greeter never writes a choice.
        QVERIFY(m.setTheme("graphite-ice"));
        Appearance a;
        AppearanceFile::read(h.appearance(), &a);
        QCOMPARE(a.palette, QStringLiteral("graphite-ice"));  // untouched: still the person's own earlier value
        QVERIFY(!QFileInfo::exists(h.mirror() + "/1002.json"));
    }
    void greeterWithNothingConfiguredIsGraphiteDark() {
        TestHome h;
        Theme t;
        ThemeManager::Options o = baseOpts();
        o.role = ThemeManager::Role::Greeter;
        ThemeManager m(&t, o);
        QVERIFY(m.start());
        QCOMPARE(m.themeId(), QStringLiteral("graphite"));
        QCOMPARE(m.variant(), QStringLiteral("dark"));
    }
    void wallpaperResolutionAndPerThemePersistence() {
        TestHome h;
        const QString wpDir = h.dir.path() + QStringLiteral("/wallpapers");
        QDir().mkpath(wpDir + QStringLiteral("/neural"));
        QDir().mkpath(wpDir + QStringLiteral("/fjord"));
        auto touch = [](const QString &p) { QFile f(p); if (f.open(QIODevice::WriteOnly)) f.write("jpg"); };
        touch(wpDir + QStringLiteral("/neural/dark-3840x2160.jpg"));
        touch(wpDir + QStringLiteral("/neural/light-3840x2160.jpg"));
        touch(wpDir + QStringLiteral("/fjord/dark-3840x2160.jpg"));
        touch(wpDir + QStringLiteral("/fjord/light-3840x2160.jpg"));
        {
            QFile idx(wpDir + QStringLiteral("/index.json"));
            QVERIFY(idx.open(QIODevice::WriteOnly));
            idx.write(R"({
              "default": "neural",
              "wallpapers": [
                {"id": "neural", "title": "Neural", "default": true, "variants": ["dark", "light"],
                 "files": {"dark": {"3840x2160": "neural/dark-3840x2160.jpg"}, "light": {"3840x2160": "neural/light-3840x2160.jpg"}}},
                {"id": "fjord", "title": "Fjord", "default": false, "variants": ["dark", "light"],
                 "files": {"dark": {"3840x2160": "fjord/dark-3840x2160.jpg"}, "light": {"3840x2160": "fjord/light-3840x2160.jpg"}}}
              ]
            })");
        }
        // Theme with skin.wallpaperId = "fjord"
        QJsonObject nordic = goodTheme("nordic");
        nordic["skin"] = QJsonObject{{"wallpaperId", "fjord"}};
        writeTheme(h.userThemes(), "nordic", nordic);

        Theme t;
        ThemeManager::Options o = baseOpts();
        o.wallpaperDir = wpDir;
        ThemeManager m(&t, o);
        QVERIFY(m.start());
        // Default theme has no skin.wallpaperId -> falls through to index default "neural".
        QCOMPARE(m.wallpaperChoice(), QStringLiteral("theme"));
        QCOMPARE(m.wallpaperId(), QStringLiteral("neural"));
        QCOMPARE(m.wallpapers().size(), 2);

        // Pick "fjord" for graphite -> saved per theme.
        QVERIFY(m.setWallpaper(QStringLiteral("fjord")));
        QCOMPARE(m.wallpaperChoice(), QStringLiteral("fjord"));
        QCOMPARE(m.wallpaperId(), QStringLiteral("fjord"));
        QVERIFY(!m.setWallpaper(QStringLiteral("nonexistent-wp")));

        // Switch to nordic -> follows nordic's skin.wallpaperId ("fjord"), choice is "theme".
        QVERIFY(m.setTheme(QStringLiteral("nordic")));
        QCOMPARE(m.wallpaperChoice(), QStringLiteral("theme"));
        QCOMPARE(m.wallpaperId(), QStringLiteral("fjord"));

        // Override nordic to "neural", then switch back to graphite -> graphite still remembers "fjord"!
        QVERIFY(m.setWallpaper(QStringLiteral("neural")));
        QCOMPARE(m.wallpaperId(), QStringLiteral("neural"));
        QVERIFY(m.setTheme(QStringLiteral("graphite")));
        QCOMPARE(m.wallpaperChoice(), QStringLiteral("fjord"));
        QCOMPARE(m.wallpaperId(), QStringLiteral("fjord"));

        // Reset graphite to follow theme -> returns to index default "neural".
        QVERIFY(m.setWallpaper(QStringLiteral("theme")));
        QCOMPARE(m.wallpaperChoice(), QStringLiteral("theme"));
        QCOMPARE(m.wallpaperId(), QStringLiteral("neural"));
    }
};

QTEST_MAIN(TestThemeManager)
#include "test_thememanager.moc"
