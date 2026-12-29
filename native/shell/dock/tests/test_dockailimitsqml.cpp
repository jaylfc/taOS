// SPDX-License-Identifier: AGPL-3.0-or-later
// The AI limits island in the real Dock.qml: its rings in dark and light, its tip, its spoken name.
#include <QAccessible>
#include <QDBusConnection>
#include <QGuiApplication>
#include <QPointer>
#include <QScopeGuard>
#include <QLocale>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include <memory>

#include "dockcontroller.h"
#include "dockmetrics.h"
#include "iconprovider.h"
#include "limitsfake.h"
#include "theme.h"
#include "thememanager.h"

using namespace Qt::StringLiterals;
using namespace LimitsFake;

static QStringList g_warnings;
static void collect(QtMsgType type, const QMessageLogContext &, const QString &msg) {
    if (type != QtDebugMsg && type != QtInfoMsg && msg.contains(u".qml"_s)) g_warnings << msg;
}

class DockAiLimitsQml : public QObject {
    Q_OBJECT
    QTemporaryDir tmp;
    Controller srv;
    Theme *theme = nullptr;
    DockController *dock = nullptr;
    DockMetrics *metrics = nullptr;
    std::unique_ptr<QQmlEngine> engine;   // one for all, as in the dock: a registered singleton serves one engine

    static QQuickItem *find(QQuickItem *i, const QString &name) {
        if (i->objectName() == name && i->property("visible").toBool()) return i;
        for (QQuickItem *c : i->childItems())
            if (QQuickItem *f = find(c, name)) return f;
        return nullptr;
    }
    // The island's delegate once the dock has settled: after a model reset the old delegates linger until their
    // deferred delete runs, and a kept pointer to one would dangle.
    static QQuickItem *settled(QQuickView &view, const QString &name) {
        QTest::qWait(50);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
        return find(view.rootObject(), name);
    }
    // The same, for an item that has to be there: a new delegate can take longer than one settle on a loaded machine,
    // and one that is about to be replaced must not be kept. Waits until the same item is found twice running.
    static QQuickItem *present(QQuickView &view, const QString &name) {
        QQuickItem *last = nullptr;
        for (int i = 0; i < 60; ++i) {
            QQuickItem *now = settled(view, name);
            if (now && now == last) return now;
            last = now;
            QTest::qWait(100);
        }
        return nullptr;
    }
    bool load(const QJsonArray &plans) {
        srv.body = answer(plans);
        const int before = srv.limitsAsked();
        metrics->pollController();
        return QTest::qWaitFor([&] { return srv.limitsAsked() > before && !metrics->limitsRequestInFlight(); }, 3000);
    }
private slots:
    void initTestCase() {
        QLocale::setDefault(QLocale(QLocale::English, QLocale::UnitedKingdom));
        QAccessible::setActive(true);
        theme = new Theme;
        QVERIFY(srv.start(tmp.path()));
        DockController::Options o;
        o.configPath = tmp.path() + u"/dock.json"_s;
        o.modePath = tmp.path() + u"/desktop.json"_s;
        o.appDirs = {QStringLiteral(TAOS_DOCK_FIXTURES "/applications")};
        o.watch = false;
        o.swaySocket = tmp.path() + u"/none"_s;
        dock = new DockController(o);
        dock->setOutputSize(QSize(1920, 1080));
        metrics = new DockMetrics(QDBusConnection(u"limits-qml-none"_s));
        metrics->setRuntimeDir(tmp.path());
        metrics->setClock([] { return now(); });
        dock->attachMetrics(metrics);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Theme", theme);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Dock", dock);
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "DockSettings", dock->settings());
        qmlRegisterSingletonInstance("Taos.Dock", 1, 0, "Metrics", metrics);
        metrics->setLocked(false);
        metrics->setVisible(true);
        engine = std::make_unique<QQmlEngine>();
        engine->addImageProvider(u"dockicon"_s, new DockIconProvider);
        qInstallMessageHandler(collect);
    }
    void cleanupTestCase() { qInstallMessageHandler(nullptr); engine.reset(); delete metrics; delete dock; delete theme; }

    // A circle as high as the other islands: its pill, its hit slot and the room it takes in the row.
    void theIslandIsACircle_data() {
        QTest::addColumn<QString>("size");
        QTest::addColumn<QString>("position");
        for (const char *size : {"small", "medium", "large"})
            for (const char *position : {"bottom", "left"})
                QTest::addRow("%s %s", size, position) << QString::fromLatin1(size) << QString::fromLatin1(position);
    }
    void theIslandIsACircle() {
        QFETCH(QString, size);
        QFETCH(QString, position);
        const auto restore = qScopeGuard([this] { dock->settings()->replace(DockConfig()); });   // also after a failure
        DockConfig c;
        c.size = size;
        c.position = position;
        c.zoneStyle = u"pills"_s;
        dock->settings()->replace(c);
        QVERIFY(load({week(u"Claude"_s, 63)}));
        const auto zoneOf = [this](const QString &zone) {
            for (const QVariant &v : dock->zoneRects())
                if (v.toMap().value(u"zone"_s).toString() == zone) return v.toMap();
            return QVariantMap();
        };
        const auto check = [&] {
            const bool side = dock->vertical();
            const QVariantMap z = zoneOf(u"metric:limits"_s);
            QVERIFY(!z.isEmpty());
            QCOMPARE(z.value(u"width"_s).toInt(), z.value(u"height"_s).toInt());
            QCOMPARE(z.value(u"width"_s).toInt(), dock->layout().stripCross);
            const QVariantMap slot = dock->itemSlots().at(z.value(u"first"_s).toInt()).toMap();
            QCOMPARE(slot.value(u"main"_s).toInt(), z.value(side ? u"y"_s : u"x"_s).toInt());
            QCOMPARE(slot.value(u"length"_s).toInt(), dock->layout().stripCross);
            // the next island starts one gap after the circle: the row follows its real width
            const QVariantList all = dock->zoneRects();
            for (int i = 0; i + 1 < all.size(); ++i)
                if (all[i].toMap().value(u"zone"_s) == u"metric:limits"_s)
                    QCOMPARE(all[i + 1].toMap().value(side ? u"y"_s : u"x"_s).toInt(),
                             z.value(side ? u"y"_s : u"x"_s).toInt() + dock->layout().stripCross + qRound(Layout::pillGap * dock->iconSize() / 28.0));   // gaps scale
        };
        check();
        if (QTest::currentTestFailed()) return;
        // the island's switch in the dock settings: off takes it away, on brings the circle back
        QVERIFY(dock->settings()->setMetricShown(u"limits"_s, false));
        QVERIFY(zoneOf(u"metric:limits"_s).isEmpty());
        QVERIFY(dock->settings()->setMetricShown(u"limits"_s, true));
        check();
        // with one strip instead of islands there is no circle to draw: an ordinary slot
        c.zoneStyle = u"gaps"_s;
        dock->settings()->replace(c);
        QCOMPARE(zoneOf(u"metric:limits"_s).value(dock->vertical() ? u"height"_s : u"width"_s).toInt(), dock->layout().cell);
    }

    // A ring below 45 % keeps its colour across themes, so only the track changes: it has to be painted again.
    void theTrackFollowsALiveThemeChange() {
        ThemeManager::Options to;
        // one manager that changes mode, as a person's choice does: a second one would repaint everything on the way
        to.watch = false; to.transitionMs = 0;
        to.appearancePath = tmp.path() + u"/track-appearance.json"_s;
        to.systemPath = tmp.path() + u"/none.json"_s;
        to.mirrorDir = tmp.path() + u"/no-mirror"_s;
        ThemeManager themes(theme, to);
        QVERIFY(themes.start());
        QVERIFY(themes.setMode(u"dark"_s));
        QQuickView view(engine.get(), nullptr);
        view.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Dock.qml")));
        QVERIFY2(view.status() == QQuickView::Ready, qPrintable(view.errors().value(0).toString()));
        view.resize(dock->layout().surface);
        view.show();
        QVERIFY(QTest::qWaitForWindowExposed(&view));
        QVERIFY(load({week(u"Claude"_s, 20)}));
        view.resize(dock->layout().surface);
        QVERIFY(present(view, u"dock-item:metrics:limits"_s));
        // Count paints, and grab nothing: a grab paints a Canvas afresh and would hide a ring left in the old colours.
        const QColor orange = theme->property("attention").value<QColor>();
        QTest::qWait(300);   // its first paints are done
        const QPointer<QQuickItem> ring = find(present(view, u"dock-item:metrics:limits"_s), u"metricLimitsOuter"_s);
        QVERIFY(ring);
        QSignalSpy painted(ring.data(), SIGNAL(painted()));
        QVERIFY(painted.isValid());
        QVERIFY(themes.setMode(u"light"_s));
        QCOMPARE(theme->property("attention").value<QColor>(), orange);   // the arc keeps its colour, only the track changes
        QTRY_VERIFY2_WITH_TIMEOUT(!painted.isEmpty(), "the ring was not painted again after the theme changed", 2000);
        QCOMPARE(find(settled(view, u"dock-item:metrics:limits"_s), u"metricLimitsOuter"_s), ring.data());   // the same ring
    }

    void theIsland_data() {
        QTest::addColumn<QString>("variant");
        QTest::newRow("dark") << u"dark"_s;
        QTest::newRow("light") << u"light"_s;
    }
    void theIsland() {
        QFETCH(QString, variant);
        g_warnings.clear();
        ThemeManager::Options to;
        to.watch = false; to.transitionMs = 0; to.pinnedVariant = variant;
        to.appearancePath = tmp.path() + u"/appearance.json"_s;
        ThemeManager themes(theme, to);
        QVERIFY(themes.start());
        QQuickView view(engine.get(), nullptr);
        view.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Dock.qml")));
        QVERIFY2(view.status() == QQuickView::Ready, qPrintable(view.errors().value(0).toString()));
        view.resize(dock->layout().surface);
        view.show();
        QVERIFY(QTest::qWaitForWindowExposed(&view));

        QVERIFY(load({}));
        QVERIFY(!settled(view, u"dock-item:metrics:limits"_s));

        QVERIFY(load({plan(u"Claude"_s, {window(u"week"_s, 63, friday())}), week(u"Codex"_s, 38)}));
        view.resize(dock->layout().surface);
        QQuickItem *island = present(view, u"dock-item:metrics:limits"_s);
        QVERIFY(island);
        QQuickItem *outer = find(island, u"metricLimitsOuter"_s);
        QQuickItem *inner = find(island, u"metricLimitsInner"_s);
        QVERIFY(outer && inner);
        QCOMPARE(outer->property("percent").toInt(), 63);
        QCOMPARE(inner->property("percent").toInt(), 38);
        QCOMPARE(outer->property("arcColor").value<QColor>(), theme->property("accent").value<QColor>());
        QCOMPARE(inner->property("arcColor").value<QColor>(), theme->property("attention").value<QColor>());

        const QString claude = u"Claude: week 63 % left, resets Fri 12:25"_s;
        const QString codex = u"Codex: week 38 % left, resets Fri 12:25"_s;
        QAccessibleInterface *acc = QAccessible::queryAccessibleInterface(island);
        QVERIFY(acc);
        QCOMPARE(acc->text(QAccessible::Name), u"AI limits, "_s + claude + u". "_s + codex + u", open details"_s);

        QSignalSpy tip(dock, &DockController::tipRequested);
        // Hover until this island's own tip is asked for: the dock may still be settling under the pointer,
        // and the pointer may cross another item on its way in.
        bool asked = false;
        for (int attempt = 0; attempt < 4 && !asked; ++attempt) {
            island = present(view, u"dock-item:metrics:limits"_s);
            QVERIFY(island);
            QTest::mouseMove(&view, QPoint(1, 1));
            QTest::mouseMove(&view, island->mapToScene(QPointF(island->width() / 2 + attempt % 2, island->height() / 2)).toPoint());
            asked = QTest::qWaitFor([&] { return !tip.isEmpty() && tip.last().at(0).toString() == u"AI limits"_s; }, 1200);
        }
        QVERIFY(asked);
        QCOMPARE(tip.last().at(3).toString(), claude + u"\n"_s + codex);

        // The tip itself, from what the dock asked for, in the same engine as DockManager does: one plan a line,
        // and a name from outside is text, not markup.
        QQuickView tipView(engine.get(), nullptr);
        tipView.setResizeMode(QQuickView::SizeViewToRootObject);
        tipView.setInitialProperties({{u"text"_s, tip.last().at(0)}, {u"detail"_s, tip.last().at(3).toString() + u"\n<b>x</b>"_s}});
        tipView.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Tip.qml")));
        QVERIFY2(tipView.status() == QQuickView::Ready, qPrintable(tipView.errors().value(0).toString()));
        QQuickItem *detail = find(tipView.rootObject(), u"tipDetail"_s);
        QVERIFY(detail);
        QCOMPARE(detail->property("lineCount").toInt(), 3);
        QCOMPARE(detail->property("textFormat").toInt(), int(Qt::PlainText));
        QVERIFY(detail->width() <= tipView.rootObject()->width());
        // several lines read from the left, the title too
        QQuickItem *title = find(tipView.rootObject(), u"tipText"_s);
        QVERIFY(title);
        QCOMPARE(title->mapToItem(tipView.rootObject(), QPointF()).x(), detail->mapToItem(tipView.rootObject(), QPointF()).x());
        QCOMPARE(detail->property("horizontalAlignment").toInt(), int(Qt::AlignLeft));
        QVERIFY(detail->width() > title->width());
        // one line each stays centred
        tipView.rootObject()->setProperty("detail", u"This computer, and a longer line than the name"_s);
        QTRY_VERIFY(title->mapToItem(tipView.rootObject(), QPointF()).x() > detail->mapToItem(tipView.rootObject(), QPointF()).x());
        const double mid = tipView.rootObject()->width() / 2;
        QVERIFY(qAbs(title->mapToItem(tipView.rootObject(), QPointF(title->width() / 2, 0)).x() - mid) <= 1);
        QVERIFY(qAbs(detail->mapToItem(tipView.rootObject(), QPointF(detail->width() / 2, 0)).x() - mid) <= 1);
        QCOMPARE(detail->property("horizontalAlignment").toInt(), int(Qt::AlignHCenter));

        // Row 20, on a window too young for a pace guess: warn above 80 % used, bad above 92 %, an old figure greyed.
        const auto ink = [&](int left, qint64 age) -> QColor {
            if (!load({plan(u"Claude"_s, {window(u"5h"_s, left, now() + 17100)}, now() - age)})) return {};
            QQuickItem *i = present(view, u"dock-item:metrics:limits"_s);
            QQuickItem *ring = i ? find(i, u"metricLimitsOuter"_s) : nullptr;
            return ring && !find(i, u"metricLimitsInner"_s) ? ring->property("arcColor").value<QColor>() : QColor();
        };
        QCOMPARE(ink(20, 0), theme->property("accent").value<QColor>());
        QCOMPARE(ink(19, 0), theme->property("attention").value<QColor>());
        QCOMPARE(ink(7, 0), theme->property("danger").value<QColor>());
        QCOMPARE(ink(7, 3600), theme->property("textSecondary").value<QColor>());
        QVERIFY2(g_warnings.isEmpty(), qPrintable(g_warnings.join(u'\n')));
    }
};

int main(int argc, char **argv) {
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    qputenv("TZ", "UTC");
    QGuiApplication app(argc, argv);
    DockAiLimitsQml t;
    return QTest::qExec(&t, argc, argv);
}
#include "test_dockailimitsqml.moc"
