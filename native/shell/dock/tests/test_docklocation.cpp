// SPDX-License-Identifier: AGPL-3.0-or-later
// Where an app runs, as the dock shows it: real .desktop files scanned by the real controller, through the
// dock model, into DockItem.qml. The location comes from all four X-taOS keys (the launcher's rule), so an
// app-group entry without an explicit X-taOS-Location still names its group on hover and carries the G mark.
// The hover tip is two lines: the app's name, then its location below it, smaller and in the secondary colour.
#include <QFile>
#include <QQmlComponent>
#include <QSignalSpy>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "dockcontroller.h"
#include "iconprovider.h"
#include "location.h"
#include "theme.h"
#include "thememanager.h"

namespace {
// The shape taos-appgroups writes for an app installed in a group (no X-taOS-Location key).
const char kGroupChromium[] =
    "[Desktop Entry]\nType=Application\nName=Chromium\nExec=taos-appgroups run chromium %U\nIcon=chromium\n"
    "StartupWMClass=chromium\nX-taOS-AppId=chromium\nX-taOS-ContainerApp=chromium\nX-taOS-AppGroup=internet-apps\n";
// A host copy of the same program: no X-taOS keys at all.
const char kHostChromium[] = "[Desktop Entry]\nType=Application\nName=Chromium\nExec=chromium %U\nIcon=chromium\n";
// An entry whose only location key is X-taOS-AppGroup.
const char kGroupOnly[] = "[Desktop Entry]\nType=Application\nName=Notes\nExec=notes\nIcon=notes\nX-taOS-AppGroup=office\n";
const char kHostFiles[] = "[Desktop Entry]\nType=Application\nName=Files\nExec=files\nIcon=files\n";
const char kWebMail[] = "[Desktop Entry]\nType=Application\nName=Mail\nExec=taos-webapp mail\nIcon=mail\nX-taOS-WebApp=mail\n";
const char kRemoteApp[] = "[Desktop Entry]\nType=Application\nName=Studio\nExec=studio\nIcon=studio\nX-taOS-Location=remote:studio\n";

WindowInfo win(int id, const char *app, const char *title, bool focused = false, bool min = false, const char *location = "") {
    WindowInfo w;
    w.id = id; w.appId = QString::fromLatin1(app); w.title = QString::fromLatin1(title);
    w.focused = focused; w.minimised = min; w.workspace = QStringLiteral("1"); w.location = QString::fromLatin1(location);
    return w;
}
}  // namespace

class DockLocation : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    Theme *theme = nullptr;
    ThemeManager *themes = nullptr;
    DockController *dock = nullptr;
    QQuickView *view = nullptr;
    QQmlEngine *engine = nullptr;

    void write(const QString &name, const char *body) {
        QFile f(tmp.path() + QStringLiteral("/applications/") + name);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write(body);
    }
    int rowOf(const QString &key) const { return dock->model()->rowForKey(key); }
    QString role(const QString &key, int r) const { return dock->model()->data(dock->model()->index(rowOf(key)), r).toString(); }
    // A role looked up by its QML name, as the delegates bind it ("tooltipDetail" is the tip's second line).
    static int roleId(const QAbstractItemModel *m, const QByteArray &name) { return m->roleNames().key(name, -1); }
    QString tipDetail(const QString &key) const { return role(key, roleId(dock->model(), "tooltipDetail")); }
    // The visible text lines of a Tip.qml instance, top to bottom.
    static QList<QQuickItem *> tipLines(QQuickItem *tip) {
        QList<QQuickItem *> lines;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->inherits("QQuickText") && i->isVisible() && !i->property("text").toString().isEmpty()) lines << i;
            for (QQuickItem *c : i->childItems()) walk(c);
        };
        walk(tip);
        std::sort(lines.begin(), lines.end(), [&](QQuickItem *a, QQuickItem *b) { return a->mapToItem(tip, QPointF()).y() < b->mapToItem(tip, QPointF()).y(); });
        return lines;
    }
    // Tip.qml made the way DockManager::showTip makes it: the text (and the location) as initial properties.
    QQuickItem *makeTip(const QVariantMap &props) {
        QQmlComponent c(engine, QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Tip.qml")));
        QObject *o = c.createWithInitialProperties(props);
        if (!o) qWarning() << c.errors();
        return qobject_cast<QQuickItem *>(o);
    }
    // The live DockItem.qml delegate for a model key.
    QQuickItem *slotFor(const QString &key) {
        QTest::qWait(30);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
        const int row = rowOf(key);
        QQuickItem *found = nullptr;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *i) {
            if (i->metaObject()->indexOfProperty("locationLetter") >= 0 && i->property("index").toInt() == row) found = i;
            for (QQuickItem *c : i->childItems()) walk(c);
        };
        walk(view->rootObject());
        return found;
    }

private slots:
    void initTestCase() {
        QVERIFY(QDir(tmp.path()).mkpath(QStringLiteral("applications")));
        write(QStringLiteral("taos-appgroups-chromium.desktop"), kGroupChromium);
        write(QStringLiteral("chromium.desktop"), kHostChromium);
        write(QStringLiteral("notes.desktop"), kGroupOnly);
        write(QStringLiteral("files.desktop"), kHostFiles);
        write(QStringLiteral("taos-webapp-mail.desktop"), kWebMail);
        write(QStringLiteral("studio.desktop"), kRemoteApp);
        QFile cfg(tmp.path() + QStringLiteral("/dock.json"));
        QVERIFY(cfg.open(QIODevice::WriteOnly));
        cfg.write(R"({"pinned": ["notes", "files", "taos-webapp-mail", "taos-appgroups-chromium", "studio"]})");
        cfg.close();

        theme = new Theme;
        ThemeManager::Options to;
        to.watch = false; to.transitionMs = 0; to.appearancePath = tmp.path() + QStringLiteral("/appearance.json");
        themes = new ThemeManager(theme, to);
        QVERIFY(themes->start());
        DockController::Options o;
        o.configPath = tmp.path() + QStringLiteral("/dock.json");
        o.modePath = tmp.path() + QStringLiteral("/desktop.json");
        o.appDirs = {tmp.path() + QStringLiteral("/applications")};
        o.watch = false;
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
    void init() { dock->model()->setWindows({}); }

    // An entry with only X-taOS-AppGroup: the tooltip names the group and the corner mark is G.
    void appGroupOnlyEntryNamesItsGroupAndShowsTheGMark() {
        QCOMPARE(role(QStringLiteral("notes"), DockModel::TooltipRole), QStringLiteral("Notes"));
        QCOMPARE(tipDetail(QStringLiteral("notes")), QStringLiteral("office"));
        QVERIFY(role(QStringLiteral("notes"), DockModel::AccessibleRole).startsWith(QStringLiteral("Notes (office)")));
        QQuickItem *s = slotFor(QStringLiteral("notes"));
        QVERIFY(s);
        QCOMPARE(s->property("locationLetter").toString(), QStringLiteral("G"));
        QVERIFY(s->property("showLocation").toBool());
        QCOMPARE(s->property("tooltip").toString(), QStringLiteral("Notes"));
        QCOMPARE(s->property("tooltipDetail").toString(), QStringLiteral("office"));
    }
    // What taos-appgroups writes for Chromium: 'Chromium' over 'internet-apps', and the G mark.
    void appGroupChromiumNamesInternetApps() {
        QCOMPARE(role(QStringLiteral("taos-appgroups-chromium"), DockModel::TooltipRole), QStringLiteral("Chromium"));
        QCOMPARE(tipDetail(QStringLiteral("taos-appgroups-chromium")), QStringLiteral("internet-apps"));
        QQuickItem *s = slotFor(QStringLiteral("taos-appgroups-chromium"));
        QVERIFY(s);
        QCOMPARE(s->property("locationLetter").toString(), QStringLiteral("G"));
        QVERIFY(s->property("showLocation").toBool());
    }
    // A host app carries no location label: no pill, no gap; a solo host app gets no mark.
    void hostAppHasNoLocationLabel() {
        QCOMPARE(role(QStringLiteral("files"), DockModel::TooltipRole), QStringLiteral("Files"));
        QCOMPARE(tipDetail(QStringLiteral("files")), QString());
        QCOMPARE(role(QStringLiteral("files"), DockModel::AccessibleRole), QStringLiteral("Files, not running"));
        QQuickItem *s = slotFor(QStringLiteral("files"));
        QVERIFY(s);
        QVERIFY(!s->property("showLocation").toBool());
    }
    // A remote app still names its place (no regression for non-host).
    void remoteAppShowsStudio() {
        QCOMPARE(role(QStringLiteral("studio"), DockModel::TooltipRole), QStringLiteral("Studio"));
        QCOMPARE(tipDetail(QStringLiteral("studio")), QStringLiteral("on studio"));
        QCOMPARE(role(QStringLiteral("studio"), DockModel::AccessibleRole), QStringLiteral("Studio (on studio), not running"));
        QQuickItem *s = slotFor(QStringLiteral("studio"));
        QVERIFY(s);
        QVERIFY(s->property("showLocation").toBool());
    }
    // A web app says 'Web' and carries the W mark.
    void webAppSaysWeb() {
        QCOMPARE(role(QStringLiteral("taos-webapp-mail"), DockModel::TooltipRole), QStringLiteral("Mail"));
        QCOMPARE(tipDetail(QStringLiteral("taos-webapp-mail")), QStringLiteral("Web"));
        QQuickItem *s = slotFor(QStringLiteral("taos-webapp-mail"));
        QVERIFY(s);
        QCOMPARE(s->property("locationLetter").toString(), QStringLiteral("W"));
        QVERIFY(s->property("showLocation").toBool());
    }
    // A minimised-window cell keeps its title and adds the location, on hover and for a screen reader.
    void minimisedWindowKeepsTitlePlusLocation() {
        dock->model()->setWindows({win(5, "chromium", "News", false, true)});
        QCOMPARE(role(QStringLiteral("win:5"), DockModel::TooltipRole), QStringLiteral("News"));
        QCOMPARE(tipDetail(QStringLiteral("win:5")), QStringLiteral("internet-apps"));
        QCOMPARE(role(QStringLiteral("win:5"), DockModel::AccessibleRole), QStringLiteral("News, minimised window of Chromium (internet-apps)"));
    }
    // A window whose location is unknown (empty), as from an engine that cannot tell, pairs a running app-group window with its
    // pinned entry through StartupWMClass / X-taOS-AppId: one icon, running, still naming its group.
    void runningAppGroupWindowPairsWithItsPinnedEntry() {
        dock->model()->setWindows({win(7, "chromium", "News", true)});
        int chromium = 0;
        for (const DockItem &it : dock->model()->items()) if (it.name == QStringLiteral("Chromium")) ++chromium;
        QCOMPARE(chromium, 1);
        const int row = rowOf(QStringLiteral("taos-appgroups-chromium"));
        QVERIFY(row >= 0);
        QVERIFY(dock->model()->items()[row].running);
        QCOMPARE(role(QStringLiteral("taos-appgroups-chromium"), DockModel::TooltipRole), QStringLiteral("Chromium"));
        QCOMPARE(tipDetail(QStringLiteral("taos-appgroups-chromium")), QStringLiteral("internet-apps"));
    }
    // When an engine does report a location, each window pairs with the copy that lives there, even when
    // neither entry carries an explicit X-taOS-Location.
    void reportedLocationPicksTheMatchingCopy() {
        const DesktopIndex *idx = dock->index();
        const DesktopEntry *h = idx->matchWindowWithSandbox(QStringLiteral("chromium"), QStringLiteral("host"));
        QVERIFY(h);
        QCOMPARE(h->id, QStringLiteral("chromium"));
        const DesktopEntry *g = idx->matchWindowWithSandbox(QStringLiteral("chromium"), QStringLiteral("app-group:internet-apps"));
        QVERIFY(g);
        QCOMPARE(g->id, QStringLiteral("taos-appgroups-chromium"));
        dock->model()->setWindows({win(8, "chromium", "Host", true, false, "host")});
        QVERIFY(!dock->model()->items()[rowOf(QStringLiteral("taos-appgroups-chromium"))].running);
        QCOMPARE(role(QStringLiteral("chromium"), DockModel::TooltipRole), QStringLiteral("Chromium"));
        QCOMPARE(tipDetail(QStringLiteral("chromium")), QString());
    }
    // The raw value the dock carries reads back as exactly what the launcher derives from the same four keys.
    void rawLocationRoundTripsToTheLaunchersModel() {
        const QString none;
        const QList<QStringList> cases = {
            {none, none, none, none}, {QStringLiteral("remote:lab"), QStringLiteral("g"), none, none},
            {none, QStringLiteral("internet-apps"), QStringLiteral("chromium"), none}, {none, none, QStringLiteral("firefox"), none},
            {none, none, none, QStringLiteral("mail")}, {QStringLiteral("vm:win"), none, none, none}};
        for (const QStringList &c : cases) {
            const QString raw = taos::locationRawFrom(c[0], c[1], c[2], c[3]);
            QVERIFY(!raw.isEmpty());
            QCOMPARE(taos::locationFromRaw(raw), taos::locationFrom(c[0], c[1], c[2], c[3]));
        }
        QCOMPARE(taos::locationRawFrom(none, QStringLiteral("internet-apps"), QStringLiteral("chromium"), none), QStringLiteral("app-group:internet-apps"));
    }
    // The taskbar variant names the location too, on its own second line.
    void taskbarNamesTheLocation() {
        dock->taskbar()->setWindows({win(9, "chromium", "News", true), win(10, "files", "Files")});
        TaskbarModel *t = dock->taskbar();
        const int detail = roleId(t, "tooltipDetail");
        QCOMPARE(t->data(t->index(0), TaskbarModel::TooltipRole).toString(), QStringLiteral("Chromium: News"));
        QCOMPARE(t->data(t->index(0), detail).toString(), QStringLiteral("internet-apps"));
        QCOMPARE(t->data(t->index(0), TaskbarModel::AccessibleRole).toString(), QStringLiteral("News (internet-apps), active"));
        QCOMPARE(t->data(t->index(1), TaskbarModel::TooltipRole).toString(), QStringLiteral("Files"));
        QCOMPARE(t->data(t->index(1), detail).toString(), QString());
    }
    // Hovering a dock item asks for its tip with the name and the location as separate values (text, x, y, detail).
    void hoverAsksForNameAndLocationSeparately() {
        QSignalSpy spy(dock, &DockController::tipRequested);
        QQuickItem *s = slotFor(QStringLiteral("taos-appgroups-chromium"));
        QVERIFY(s);
        const QPoint at = s->mapToScene(QPointF(s->width() / 2, s->height() / 2)).toPoint();
        QTest::mouseMove(view, at);
        QTest::mouseMove(view, at + QPoint(1, 0));
        QTRY_VERIFY(!spy.isEmpty());
        const QList<QVariant> args = spy.last();
        QCOMPARE(args.value(0).toString(), QStringLiteral("Chromium"));
        QCOMPARE(args.size(), 4);
        QCOMPARE(args.value(3).toString(), QStringLiteral("internet-apps"));
        QTest::mouseMove(view, QPoint(1, 1));
    }
    // The tip itself: the name on line 1 at the normal size, the location below it, smaller, in textSecondary.
    void tipShowsNameAboveLocation() {
        QScopedPointer<QQuickItem> tip(makeTip({{QStringLiteral("text"), QStringLiteral("Chromium")}, {QStringLiteral("detail"), QStringLiteral("internet-apps")}}));
        QVERIFY(tip);
        const QList<QQuickItem *> lines = tipLines(tip.get());
        QCOMPARE(lines.size(), 2);
        QCOMPARE(lines[0]->property("text").toString(), QStringLiteral("Chromium"));
        QCOMPARE(lines[1]->property("text").toString(), QStringLiteral("internet-apps"));
        const qreal y0 = lines[0]->mapToItem(tip.get(), QPointF()).y(), y1 = lines[1]->mapToItem(tip.get(), QPointF()).y();
        QVERIFY(y1 >= y0 + lines[0]->height());                                  // below, not beside
        const QFont f0 = lines[0]->property("font").value<QFont>(), f1 = lines[1]->property("font").value<QFont>();
        QVERIFY(f1.pixelSize() < f0.pixelSize());
        QCOMPARE(f0.weight(), int(QFont::Normal));
        QCOMPARE(lines[1]->property("color").value<QColor>(), theme->textSecondary());
        QCOMPARE(lines[0]->property("color").value<QColor>(), theme->text());
        for (QQuickItem *l : lines) {
            QCOMPARE(l->property("lineCount").toInt(), 1);                     // never wraps
            QVERIFY(tip->implicitWidth() >= l->implicitWidth());
        }
    }
    // A tip with no location (the Apps cell, the launcher button) stays one line, as compact as before.
    void tipWithoutLocationIsOneLine() {
        QScopedPointer<QQuickItem> tip(makeTip({{QStringLiteral("text"), QStringLiteral("Apps")}}));
        QVERIFY(tip);
        const QList<QQuickItem *> lines = tipLines(tip.get());
        QCOMPARE(lines.size(), 1);
        QCOMPARE(tip->implicitHeight(), lines[0]->implicitHeight() + 10);
    }
};

QTEST_MAIN(DockLocation)
#include "test_docklocation.moc"
