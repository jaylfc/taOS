// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QJsonArray>
#include <QtTest>

#include "appearance.h"
#include "cli/themecli.h"
#include "testenv.h"
#include "testwallpapers.h"

static int run(const QStringList &args, QString *out, QString *err) {
    QString o, e;
    QTextStream so(&o), se(&e);
    const int rc = runThemeCli(args, so, se);
    so.flush();
    se.flush();
    *out = o;
    *err = e;
    return rc;
}

class TestThemeCli : public QObject {
    Q_OBJECT
private slots:
    void listText() {
        TestHome h;
        QString o, e;
        QCOMPARE(run({"list"}, &o, &e), 0);
        QVERIFY(o.contains("taOS"));
        QVERIFY2(!o.contains("graphite-"), "colour sets are palettes, not themes");
        QVERIFY(!o.contains("taos-default"));
        QVERIFY(o.startsWith("* graphite "));  // the default is marked current
    }
    void listJson() {
        TestHome h;
        QString o, e;
        QCOMPARE(run({"list", "--json"}, &o, &e), 0);
        const QJsonObject r = QJsonDocument::fromJson(o.toUtf8()).object();
        QCOMPARE(r["themes"].toArray().size(), 1);
        const QJsonObject t1 = r["themes"].toArray()[0].toObject();
        QCOMPARE(t1["id"].toString(), QStringLiteral("graphite"));
        QCOMPARE(t1["swatches"].toObject()["dark"].toArray().size(), 3);
        QCOMPARE(r["current"].toObject()["theme"].toString(), QStringLiteral("graphite"));
        QVERIFY(r["refused"].toArray().isEmpty());
    }
    void setButtons() {
        TestHome h;
        QString o, e;
        QCOMPARE(run({"get", "--json"}, &o, &e), 0);
        QJsonObject g = QJsonDocument::fromJson(o.toUtf8()).object();
        QCOMPARE(g["windowButtons"].toString(), QStringLiteral("left"));
        QCOMPARE(g["windowButtonsSetting"].toString(), QStringLiteral("theme"));
        QCOMPARE(run({"set-buttons", "right"}, &o, &e), 0);
        QCOMPARE(o, QStringLiteral("Window buttons: right\n"));
        QCOMPARE(run({"get", "--json"}, &o, &e), 0);
        g = QJsonDocument::fromJson(o.toUtf8()).object();
        QCOMPARE(g["windowButtons"].toString(), QStringLiteral("right"));
        QCOMPARE(g["windowButtonsSetting"].toString(), QStringLiteral("right"));
        // A theme or mode choice keeps it.
        QCOMPARE(run({"set", "graphite-ice", "--mode", "light"}, &o, &e), 0);
        QCOMPARE(run({"get", "--json"}, &o, &e), 0);
        QCOMPARE(QJsonDocument::fromJson(o.toUtf8()).object()["windowButtons"].toString(), QStringLiteral("right"));
        QCOMPARE(run({"set-buttons", "theme"}, &o, &e), 0);
        QVERIFY(o.contains("from the theme"));
        QCOMPARE(run({"get", "--json"}, &o, &e), 0);
        QCOMPARE(QJsonDocument::fromJson(o.toUtf8()).object()["windowButtonsSetting"].toString(), QStringLiteral("theme"));
        QCOMPARE(run({"set-buttons", "middle"}, &o, &e), 2);
        QVERIFY(e.contains("left, right or theme"));
        QCOMPARE(run({"set-buttons"}, &o, &e), 2);
    }
    void exportForOtherApps() {
        TestHome h;
        QString o, e;
        QCOMPARE(run({"export", "button-layout"}, &o, &e), 0);
        QCOMPARE(o, QStringLiteral("close,minimize,maximize:\n"));
        QCOMPARE(run({"set-buttons", "right"}, &o, &e), 0);
        QCOMPARE(run({"export", "button-layout"}, &o, &e), 0);
        QCOMPARE(o, QStringLiteral(":minimize,maximize,close\n"));
        QCOMPARE(run({"export", "foot"}, &o, &e), 0);
        QVERIFY2(o.contains("[csd]\npreferred=server\n"), "foot asks for the compositor's title bar (taos-frame draws the buttons)");
        QVERIFY(!o.contains("preferred=client"));
        QVERIFY(o.contains("\ncolor=ff21242b\n"));          // graphite dark: the surface token
        QVERIFY(o.contains("\nbutton-close-color=ffeb7b73\n"));   // the danger token
        QCOMPARE(run({"set", "graphite-ice", "--mode", "light"}, &o, &e), 0);
        QCOMPARE(run({"export", "foot"}, &o, &e), 0);
        QVERIFY(!o.contains("color=ff21242b"));                // follows the theme and mode
        QCOMPARE(run({"export", "nothing"}, &o, &e), 2);
    }
    void getAndSet() {
        TestHome h;
        QString o, e;
        QCOMPARE(run({"get"}, &o, &e), 0);
        QCOMPARE(o, QStringLiteral("graphite dark\n"));
        QCOMPARE(run({"set-palette", "graphite-ice"}, &o, &e), 0);
        QCOMPARE(run({"get", "--json"}, &o, &e), 0);
        QJsonObject g = QJsonDocument::fromJson(o.toUtf8()).object();
        QCOMPARE(g["theme"].toString(), QStringLiteral("graphite"));
        QCOMPARE(g["palette"].toString(), QStringLiteral("graphite-ice"));
        // legacy: set graphite-ice keeps working and sets the palette
        QCOMPARE(run({"set", "graphite-ice", "--mode", "auto"}, &o, &e), 0);
        QCOMPARE(run({"get", "--json"}, &o, &e), 0);
        g = QJsonDocument::fromJson(o.toUtf8()).object();
        QCOMPARE(g["theme"].toString(), QStringLiteral("graphite"));
        QCOMPARE(g["palette"].toString(), QStringLiteral("graphite-ice"));
        QCOMPARE(g["mode"].toString(), QStringLiteral("auto"));
        // Theme only: the mode stays. Mode only: the theme stays.
        QCOMPARE(run({"set", "graphite-warm"}, &o, &e), 0);
        QCOMPARE(run({"get", "--json"}, &o, &e), 0);
        g = QJsonDocument::fromJson(o.toUtf8()).object();
        QCOMPARE(g["theme"].toString(), QStringLiteral("graphite"));
        QCOMPARE(g["palette"].toString(), QStringLiteral("graphite-warm"));
        QCOMPARE(g["mode"].toString(), QStringLiteral("auto"));
        QCOMPARE(run({"set", "--mode", "light"}, &o, &e), 0);
        QCOMPARE(run({"get", "--json"}, &o, &e), 0);
        g = QJsonDocument::fromJson(o.toUtf8()).object();
        QCOMPARE(g["mode"].toString(), QStringLiteral("light"));
        Appearance a;
        QVERIFY(AppearanceFile::read(h.appearance(), &a));
        QCOMPARE(a.theme, QStringLiteral("graphite"));
        QCOMPARE(a.palette, QStringLiteral("graphite-warm"));
    }
    void setUnknownThemeFailsAndChangesNothing() {
        TestHome h;
        QString o, e;
        QCOMPARE(run({"set", "taos-default"}, &o, &e), 1);
        QVERIFY(e.contains("no theme called 'taos-default'"));
        QVERIFY(e.contains("Installed: graphite\n"));
        QCOMPARE(run({"set-palette", "no-such"}, &o, &e), 1);
        QVERIFY(!QFileInfo::exists(h.appearance()));
    }
    void badUsage() {
        TestHome h;
        QString o, e;
        QCOMPARE(run({}, &o, &e), 2);
        QCOMPARE(run({"set"}, &o, &e), 2);
        QCOMPARE(run({"set", "graphite", "--mode", "purple"}, &o, &e), 2);
        QCOMPARE(run({"frobnicate"}, &o, &e), 2);
        QCOMPARE(run({"list", "--bogus"}, &o, &e), 2);
    }
    void refusedThemeIsReportedWithTheReason() {
        TestHome h;
        QJsonObject o = goodTheme("shy");
        QJsonObject colors = o["colors"].toObject();
        QJsonObject dark = colors["dark"].toObject();
        dark["text"] = "#202024";
        colors["dark"] = dark;
        o["colors"] = colors;
        writeTheme(h.userThemes(), "shy", o);
        QString out, err;
        QCOMPARE(run({"list"}, &out, &err), 0);
        QVERIFY(!out.contains("shy"));
        QVERIFY(err.contains("refused shy"));
        QVERIFY(err.contains("4.5:1"));
        QCOMPARE(run({"set", "shy"}, &out, &err), 1);
        QVERIFY(err.contains("was refused"));
        QCOMPARE(run({"list", "--json"}, &out, &err), 0);
        QCOMPARE(QJsonDocument::fromJson(out.toUtf8()).object()["refused"].toArray().size(), 1);
    }
    void theRealBinary() {
        TestHome h;
        QProcess p;
        p.start(TAOS_THEME_BIN, {"set", "graphite-ice", "--mode", "light"});
        QVERIFY(p.waitForFinished(10000));
        QCOMPARE(p.exitCode(), 0);
        p.start(TAOS_THEME_BIN, {"get"});
        QVERIFY(p.waitForFinished(10000));
        QCOMPARE(QString::fromUtf8(p.readAllStandardOutput()), QStringLiteral("graphite light\n"));
        p.start(TAOS_THEME_BIN, {"palettes"});
        QVERIFY(p.waitForFinished(10000));
        QVERIFY(QString::fromUtf8(p.readAllStandardOutput()).contains("* graphite-ice"));
    }
    void theGraphitePaletteOverAnotherThemeIsWhatGetReports() {
        TestHome h;
        writeTheme(h.userThemes(), "loud", goodTheme("loud", "#FF6600"));
        QString o, e;
        QCOMPARE(run({"set", "loud"}, &o, &e), 0);
        QCOMPARE(run({"export", "foot"}, &o, &e), 0);
        const QString own = o;
        QCOMPARE(run({"set-palette", "graphite"}, &o, &e), 0);
        QCOMPARE(run({"export", "foot"}, &o, &e), 0);
        QVERIFY2(o != own, "other programs get the palette's colours too");
        QVERIFY(o.contains("\ncolor=ff21242b\n"));
        QCOMPARE(run({"get", "--json"}, &o, &e), 0);
        const QJsonObject g = QJsonDocument::fromJson(o.toUtf8()).object();
        QCOMPARE(g["theme"].toString(), QStringLiteral("loud"));
        QCOMPARE(g["palette"].toString(), QStringLiteral("graphite"));
    }

    void wallpapersAndSetWallpaper() {
        TestHome h;
        const QString wpDir = h.dir.path() + QStringLiteral("/wallpapers");
        QDir().mkpath(wpDir + QStringLiteral("/neural"));
        QDir().mkpath(wpDir + QStringLiteral("/dune"));
        auto touch = [](const QString &p) { QFile f(p); if (f.open(QIODevice::WriteOnly)) f.write("jpg"); };
        touch(wpDir + QStringLiteral("/neural/dark-3840x2160.jpg"));
        touch(wpDir + QStringLiteral("/dune/dark-3840x2160.jpg"));
        {
            QFile idx(wpDir + QStringLiteral("/index.json"));
            QVERIFY(idx.open(QIODevice::WriteOnly));
            idx.write(R"({
              "default": "neural",
              "wallpapers": [
                {"id": "neural", "title": "Neural", "default": true, "variants": ["dark"], "files": {"dark": {"3840x2160": "neural/dark-3840x2160.jpg"}}},
                {"id": "dune", "title": "Dune", "default": false, "variants": ["dark"], "files": {"dark": {"3840x2160": "dune/dark-3840x2160.jpg"}}}
              ]
            })");
        }
        qputenv("TAOS_WALLPAPER_DIR", wpDir.toUtf8());
        QString out, err;
        QCOMPARE(run({"wallpapers", "--json"}, &out, &err), 0);
        auto doc = QJsonDocument::fromJson(out.toUtf8()).object();
        QCOMPARE(doc["current"].toString(), QStringLiteral("neural"));
        QCOMPARE(doc["wallpapers"].toArray().size(), 2);

        QCOMPARE(run({"set-wallpaper", "dune"}, &out, &err), 0);
        QCOMPARE(run({"get", "--json"}, &out, &err), 0);
        auto getDoc = QJsonDocument::fromJson(out.toUtf8()).object();
        QCOMPARE(getDoc["wallpaper"].toString(), QStringLiteral("dune"));
        QCOMPARE(getDoc["wallpaperChoice"].toString(), QStringLiteral("dune"));
        // Index wallpaper has wallpaperFile == "" (only a theme's own skin.wallpaper populates wallpaperFile).
        QCOMPARE(getDoc["wallpaperFile"].toString(), QString());
        QVERIFY(!getDoc.contains("nextChange"));

        // Auto mode reports nextChange as a valid ISO-8601 timestamp strictly in the future.
        QCOMPARE(run({"set", "--mode", "auto"}, &out, &err), 0);
        QCOMPARE(run({"get", "--json"}, &out, &err), 0);
        auto autoDoc = QJsonDocument::fromJson(out.toUtf8()).object();
        QCOMPARE(autoDoc["mode"].toString(), QStringLiteral("auto"));
        const QDateTime nextChange = QDateTime::fromString(autoDoc["nextChange"].toString(), Qt::ISODate);
        QVERIFY(nextChange.isValid());
        QVERIFY(nextChange > QDateTime::currentDateTime());
        QCOMPARE(run({"set", "--mode", "dark"}, &out, &err), 0);

        QCOMPARE(run({"set-wallpaper", "bogus"}, &out, &err), 1);
        QCOMPARE(run({"set-wallpaper", "theme"}, &out, &err), 0);
        QCOMPARE(run({"get", "--json"}, &out, &err), 0);
        getDoc = QJsonDocument::fromJson(out.toUtf8()).object();
        QCOMPARE(getDoc["wallpaper"].toString(), QStringLiteral("neural"));
        QCOMPARE(getDoc["wallpaperChoice"].toString(), QStringLiteral("theme"));
        qunsetenv("TAOS_WALLPAPER_DIR");
    }
    void theLockPicture() {
        TestHome h;
        TestWallpapers w;
        qputenv("TAOS_WALLPAPER_DIR", w.path().toUtf8());
        QString out, err;
        auto get = [&] {
            run({"get", "--json"}, &out, &err);
            return QJsonDocument::fromJson(out.toUtf8()).object();
        };
        QCOMPARE(get()["lockWallpaperChoice"].toString(), QStringLiteral("same"));
        QCOMPARE(get()["lockWallpaper"].toString(), QString());   // no picture of its own: the desktop's
        QCOMPARE(run({"set-lock-wallpaper", "fjord"}, &out, &err), 0);
        QCOMPARE(out, QStringLiteral("Lock screen picture: fjord\n"));
        QCOMPARE(run({"set-wallpaper", "dune"}, &out, &err), 0);
        QCOMPARE(run({"set", "--mode", "light"}, &out, &err), 0);
        QCOMPARE(run({"set-buttons", "right"}, &out, &err), 0);
        QCOMPARE(get()["lockWallpaper"].toString(), QStringLiteral("fjord"));
        for (const QString &bad : {QStringLiteral("/etc/passwd"), QStringLiteral("../fjord"), QStringLiteral("nothing"), w.path() + "/fjord/dark-3840x2160.jpg"}) {
            QCOMPARE(run({"set-lock-wallpaper", bad}, &out, &err), 1);
            QCOMPARE(get()["lockWallpaperChoice"].toString(), QStringLiteral("fjord"));
        }
        QCOMPARE(run({"set-lock-wallpaper", "same"}, &out, &err), 0);
        QCOMPARE(out, QStringLiteral("Lock screen picture: same as the desktop\n"));
        QCOMPARE(get()["lockWallpaperChoice"].toString(), QStringLiteral("same"));
        QCOMPARE(run({"set-lock-wallpaper"}, &out, &err), 2);
        qunsetenv("TAOS_WALLPAPER_DIR");
    }
};

QTEST_MAIN(TestThemeCli)
#include "test_themecli.moc"
