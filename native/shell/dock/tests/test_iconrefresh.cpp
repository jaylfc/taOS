// SPDX-License-Identifier: AGPL-3.0-or-later
// An app installed (or updated) while the dock runs shows its icon without a restart. The real QML and the real
// provider against a temporary hicolor tree, filled the way a package manager fills it.
#include <QGuiApplication>
#include <QIcon>
#include <QProcess>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "dockcontroller.h"
#include "iconprovider.h"
#include "theme.h"
#include "thememanager.h"

class IconRefreshTest : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    DockController *dock = nullptr;
    QQuickView *view = nullptr;
    QQmlEngine *engine = nullptr;

    QString data() const { return tmp.path() + QStringLiteral("/data"); }
    QString hicolor() const { return data() + QStringLiteral("/icons/hicolor"); }
    static void write(const QString &path, const QByteArray &bytes) {
        QDir().mkpath(QFileInfo(path).absolutePath());
        QFile f(path + QStringLiteral(".new"));
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(bytes);
        f.close();
        QFile::remove(path);
        QVERIFY(f.rename(path));
    }
    // What a package does: the file goes in under another name and is renamed, then the theme's cache is renewed.
    void installIcon(const QString &name, const QColor &c) {
        QImage img(48, 48, QImage::Format_ARGB32);
        img.fill(c);
        const QString dir = hicolor() + QStringLiteral("/48x48/apps/");
        QVERIFY(img.save(dir + name + QStringLiteral(".new"), "PNG"));
        QFile::remove(dir + name + QStringLiteral(".png"));
        QVERIFY(QFile::rename(dir + name + QStringLiteral(".new"), dir + name + QStringLiteral(".png")));
        const QString tool = QStandardPaths::findExecutable(QStringLiteral("gtk-update-icon-cache"));
        if (!tool.isEmpty()) QCOMPARE(QProcess::execute(tool, {QStringLiteral("-q"), QStringLiteral("-f"), hicolor()}), 0);
        else write(hicolor() + QStringLiteral("/icon-theme.cache"), "no tool: only the folder's time changes");
    }
    void installEntry(const QString &id) {
        write(data() + QStringLiteral("/applications/") + id + QStringLiteral(".desktop"),
              "[Desktop Entry]\nType=Application\nName=" + id.toUtf8() + "\nExec=true\nIcon=" + id.toUtf8() + "\n");
    }
    static WindowInfo win(int id, const QString &app) {
        WindowInfo w; w.id = id; w.appId = app; w.title = app; w.workspace = QStringLiteral("1"); return w;
    }
    QQuickItem *image(const QString &name) const {
        QQuickItem *found = nullptr;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            const QUrl src = i->property("source").toUrl();
            if (src.scheme() == QLatin1String("image") && src.toString().contains(name)) found = i;
            for (QQuickItem *c : i->childItems()) walk(c);
        };
        walk(view->rootObject());
        return found;
    }
    // The colour on screen in the middle of the item's icon; invalid while there is no icon to show.
    QColor shown(const QString &name) const {
        QQuickItem *i = image(name);
        if (!i || i->implicitWidth() <= 1 || !i->isVisible()) return {};
        const QPointF p = i->mapToScene(QPointF(i->width() / 2, i->height() / 2));
        const QImage frame = view->grabWindow();
        return frame.pixelColor((p * frame.devicePixelRatio()).toPoint());
    }
    static bool is(const QColor &c, const QColor &want) {
        return c.isValid() && qAbs(c.red() - want.red()) < 40 && qAbs(c.green() - want.green()) < 40 && qAbs(c.blue() - want.blue()) < 40;
    }
private slots:
    void initTestCase() {
        QVERIFY(QDir().mkpath(hicolor() + QStringLiteral("/48x48/apps")));
        QVERIFY(QDir().mkpath(data() + QStringLiteral("/applications")));
        write(hicolor() + QStringLiteral("/index.theme"),
              "[Icon Theme]\nName=Hicolor\nDirectories=48x48/apps\n\n[48x48/apps]\nSize=48\nType=Scalable\nMinSize=16\nMaxSize=256\n");
        // the folders of this test only, never the host's
        qputenv("XDG_DATA_HOME", data().toUtf8());
        qputenv("XDG_DATA_DIRS", (tmp.path() + QStringLiteral("/sys")).toUtf8());
        QIcon::setThemeSearchPaths({data() + QStringLiteral("/icons"), QStringLiteral(":/icons")});
        QIcon::setThemeName(QStringLiteral("hicolor"));
        theme = new Theme;
        ThemeManager::Options to;
        to.watch = false; to.transitionMs = 0; to.appearancePath = tmp.path() + QStringLiteral("/appearance.json");
        themes = new ThemeManager(theme, to);
        QVERIFY(themes->start());
        DockController::Options o;
        o.configPath = tmp.path() + QStringLiteral("/dock.json");
        o.modePath = tmp.path() + QStringLiteral("/desktop.json");
        o.appDirs = {data() + QStringLiteral("/applications")};
        o.watch = true;
        o.swaySocket = tmp.path() + QStringLiteral("/none");
        dock = new DockController(o);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock->settings());
        engine = new QQmlEngine;
        engine->addImageProvider(QStringLiteral("dockicon"), new DockIconProvider);
        view = new QQuickView(engine, nullptr);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Dock.qml")));
        QVERIFY2(view->status() == QQuickView::Ready, qPrintable(view->errors().value(0).toString()));
        view->resize(dock->layout().surface);
        view->show();
        QVERIFY(QTest::qWaitForWindowExposed(view));
    }
    void cleanupTestCase() { delete view; delete engine; delete dock; delete themes; delete theme; }

    void iconInstalledAfterTheItemAskedForItAppears() {
        installEntry(QStringLiteral("taos-late"));
        QTest::qWait(700);
        dock->model()->setWindows({win(1, QStringLiteral("taos-late"))});
        view->resize(dock->layout().surface);
        QTRY_VERIFY(image(QStringLiteral("taos-late")));
        QTest::qWait(200);
        QVERIFY2(!shown(QStringLiteral("taos-late")).isValid(), "nothing is installed yet");
        installIcon(QStringLiteral("taos-late"), Qt::red);
        QTRY_VERIFY2_WITH_TIMEOUT(is(shown(QStringLiteral("taos-late")), Qt::red), "the dock still shows no icon", 5000);
    }
    void iconFirstAndEntryAfterwardsWorksToo() {
        installIcon(QStringLiteral("taos-second"), Qt::green);
        installEntry(QStringLiteral("taos-second"));
        QTest::qWait(900);
        dock->model()->setWindows({win(1, QStringLiteral("taos-late")), win(2, QStringLiteral("taos-second"))});
        view->resize(dock->layout().surface);
        QTRY_VERIFY2_WITH_TIMEOUT(is(shown(QStringLiteral("taos-second")), Qt::green), "no icon for the second app", 5000);
    }
    // An app update: an icon already on screen is replaced by another picture of the same name.
    void anUpdatedIconOfTheSameNameIsShown() {
        QTRY_VERIFY2_WITH_TIMEOUT(is(shown(QStringLiteral("taos-second")), Qt::green), "the old icon is not on screen", 5000);
        QTest::qWait(1100);   // folder times of the two installs differ
        installIcon(QStringLiteral("taos-second"), Qt::blue);
        DockIconProvider provider;
        QSize size;
        QTRY_VERIFY2_WITH_TIMEOUT(is(provider.requestPixmap(QStringLiteral("taos-second"), &size, QSize(48, 48)).toImage().pixelColor(24, 24), Qt::blue),
                                  "the provider still draws the old icon", 5000);
        QTRY_VERIFY2_WITH_TIMEOUT(is(shown(QStringLiteral("taos-second")), Qt::blue), "the dock still shows the old icon", 5000);
    }
    // The person's first icon: its folder does not exist when the dock starts.
    void anIconFolderMadeLaterIsSeen() {
        installEntry(QStringLiteral("taos-third"));
        QTest::qWait(900);
        dock->model()->setWindows({win(3, QStringLiteral("taos-third"))});
        view->resize(dock->layout().surface);
        QTRY_VERIFY(image(QStringLiteral("taos-third")));
        QVERIFY(QDir().mkpath(data() + QStringLiteral("/pixmaps")));
        QTest::qWait(900);
        QImage img(48, 48, QImage::Format_ARGB32);
        img.fill(Qt::yellow);
        QVERIFY(QDir().mkpath(hicolor() + QStringLiteral("/96x96/apps")));
        QTest::qWait(900);
        QVERIFY(img.save(hicolor() + QStringLiteral("/96x96/apps/taos-third.png"), "PNG"));   // no cache renewal
        write(hicolor() + QStringLiteral("/index.theme"),
              "[Icon Theme]\nName=Hicolor\nDirectories=48x48/apps,96x96/apps\n\n[48x48/apps]\nSize=48\nType=Scalable\nMinSize=16\nMaxSize=256\n"
              "\n[96x96/apps]\nSize=96\n");
        QTRY_VERIFY2_WITH_TIMEOUT(is(shown(QStringLiteral("taos-third")), Qt::yellow), "no icon from the new folder", 5000);
    }
    void nothingIsReloadedWhenNoIconChanged() {
        QTest::qWait(900);
        QQuickItem *i = image(QStringLiteral("taos-third"));
        QVERIFY(i);
        const QUrl before = i->property("source").toUrl();
        QVERIFY(!QFileInfo::exists(tmp.path() + QStringLiteral("/sys")));   // missing, so its parent is watched
        QSignalSpy changed(dock, &DockController::iconsChanged);
        write(tmp.path() + QStringLiteral("/unrelated.txt"), "x");   // a watched folder changes, no icon folder does
        QTest::qWait(900);
        QCOMPARE(changed.count(), 0);
        QCOMPARE(image(QStringLiteral("taos-third"))->property("source").toUrl(), before);
    }
    void bundledIconSetsTileAndFallback() {
        const QString appsDir = QStringLiteral(TAOS_DOCK_ICONS "/..");
        const QString setsDir = QStringLiteral(TAOS_DOCK_ICONS "/taos-sets");
        const QStringList sets = {QStringLiteral("waves"), QStringLiteral("glass"), QStringLiteral("contrast")};
        const QStringList variants = {QStringLiteral("dark"), QStringLiteral("light")};
        // Every desktop entry icon (except survival which keeps its logo on the tile, and setup) exists in all 3 sets.
        const QStringList desktopFiles = QDir(appsDir + QStringLiteral("/desktop")).entryList({QStringLiteral("my.taos.*.desktop")}, QDir::Files);
        QVERIFY(!desktopFiles.isEmpty());
        for (const QString &df : desktopFiles) {
            QFile f(appsDir + QStringLiteral("/desktop/") + df);
            QVERIFY(f.open(QIODevice::ReadOnly));
            const QString txt = QString::fromUtf8(f.readAll());
            if (txt.contains(QLatin1String("NoDisplay=true"))) continue;
            QString icon;
            for (const QString &line : txt.split(QLatin1Char('\n')))
                if (line.startsWith(QLatin1String("Icon="))) { icon = line.mid(5).trimmed(); break; }
            if (icon.isEmpty() || icon == QLatin1String("my.taos.survival") || icon == QLatin1String("my.taos.setup")) continue;
            for (const QString &s : sets)
                for (const QString &v : variants)
                    QVERIFY2(QFileInfo::exists(setsDir + QLatin1Char('/') + s + QLatin1Char('/') + v + QLatin1Char('/') + icon + QStringLiteral(".svg")),
                             qPrintable(s + QLatin1Char('/') + v + QLatin1Char('/') + icon));
        }
        // Another maker's icon is drawn as it is; a missing icon gets taos-app-fallback.
        const QStringList prevPaths = QIcon::themeSearchPaths();
        QIcon::setThemeSearchPaths({QStringLiteral(TAOS_DOCK_ICONS), data() + QStringLiteral("/icons")});
        DockIconProvider provider(theme);
        QSize sz;
        const QPixmap missing = provider.requestPixmap(QStringLiteral("no-such-app-anywhere?v=dark"), &sz, QSize(64, 64));
        QCOMPARE(missing.size(), QSize(64, 64));
        QVERIFY(missing.toImage().pixelColor(32, 32).alpha() > 0);   // taos-app-fallback drawn, never blank
        const QPixmap third = provider.requestPixmap(QStringLiteral("taos-second?v=dark"), &sz, QSize(64, 64));
        QCOMPARE(third.size(), QSize(64, 64));
        // The blue icon of the earlier test reaches its own edge: no tile around it, in either variant.
        for (const char *v : {"dark", "light"}) {
            const QImage ti = provider.requestPixmap(QStringLiteral("taos-second?v=") + QLatin1String(v), &sz, QSize(64, 64)).toImage();
            QVERIFY(is(ti.pixelColor(32, 32), Qt::blue));
            QVERIFY(is(ti.pixelColor(6, 32), Qt::blue));
        }
        // An icon that is not square keeps its proportions, and what it leaves free stays transparent.
        QImage wide(64, 32, QImage::Format_ARGB32);
        wide.fill(Qt::green);
        const QString wideFile = data() + QStringLiteral("/wide.png");
        QVERIFY(wide.save(wideFile));
        const QImage wi = provider.requestPixmap(wideFile + QStringLiteral("?v=dark"), &sz, QSize(64, 64)).toImage();
        QVERIFY(is(wi.pixelColor(2, 32), Qt::green));
        QCOMPARE(wi.pixelColor(32, 4).alpha(), 0);
        QCOMPARE(wi.pixelColor(32, 60).alpha(), 0);
        // 16871 (3): dark vs light loads from taos-sets/waves/<dark|light>/ (taos-app-tile differs between dark & light).
        const QImage darkTile = provider.requestPixmap(QStringLiteral("taos-app-tile?v=dark"), &sz, QSize(64, 64)).toImage();
        const QImage lightTile = provider.requestPixmap(QStringLiteral("taos-app-tile?v=light"), &sz, QSize(64, 64)).toImage();
        QVERIFY(darkTile.pixelColor(32, 32).lightness() < 100);
        QVERIFY(lightTile.pixelColor(32, 32).lightness() > 200);
        QIcon::setThemeSearchPaths(prevPaths);
    }
};

QTEST_MAIN(IconRefreshTest)
#include "test_iconrefresh.moc"
