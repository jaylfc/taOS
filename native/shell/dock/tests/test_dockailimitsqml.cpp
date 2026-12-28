// SPDX-License-Identifier: AGPL-3.0-or-later
// The AI limits island in the real Dock.qml: its rings in dark and light, its tip, its spoken name.
#include <QAccessible>
#include <QDBusConnection>
#include <QGuiApplication>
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
        qInstallMessageHandler(collect);
    }
    void cleanupTestCase() { qInstallMessageHandler(nullptr); delete metrics; delete dock; delete theme; }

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
        QQmlEngine engine;
        engine.addImageProvider(u"dockicon"_s, new DockIconProvider);
        QQuickView view(&engine, nullptr);
        view.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Dock.qml")));
        QVERIFY2(view.status() == QQuickView::Ready, qPrintable(view.errors().value(0).toString()));
        view.resize(dock->layout().surface);
        view.show();
        QVERIFY(QTest::qWaitForWindowExposed(&view));

        QVERIFY(load({}));
        QVERIFY(!settled(view, u"dock-item:metrics:limits"_s));

        QVERIFY(load({plan(u"Claude"_s, {window(u"week"_s, 63, friday())}), week(u"Codex"_s, 38)}));
        view.resize(dock->layout().surface);
        QQuickItem *island = settled(view, u"dock-item:metrics:limits"_s);
        QVERIFY(island);
        QQuickItem *outer = find(island, u"metricLimitsOuter"_s);
        QQuickItem *inner = find(island, u"metricLimitsInner"_s);
        QVERIFY(outer && inner);
        QCOMPARE(outer->property("percent").toInt(), 63);
        QCOMPARE(inner->property("percent").toInt(), 38);
        QCOMPARE(outer->property("arcColor").value<QColor>(), theme->property("accent").value<QColor>());
        QCOMPARE(inner->property("arcColor").value<QColor>(), theme->property("attention").value<QColor>());

        const QString claude = u"Claude: week 63 % left, resets Friday 12:25"_s;
        const QString codex = u"Codex: week 38 % left, resets Friday 12:25"_s;
        QAccessibleInterface *acc = QAccessible::queryAccessibleInterface(island);
        QVERIFY(acc);
        QCOMPARE(acc->text(QAccessible::Name), u"AI limits, "_s + claude + u". "_s + codex + u", open Activity"_s);

        QSignalSpy tip(dock, &DockController::tipRequested);
        // Hover until this island's own tip is asked for: the dock may still be settling under the pointer,
        // and the pointer may cross another item on its way in.
        bool asked = false;
        for (int attempt = 0; attempt < 4 && !asked; ++attempt) {
            island = settled(view, u"dock-item:metrics:limits"_s);
            QVERIFY(island);
            QTest::mouseMove(&view, QPoint(1, 1));
            QTest::mouseMove(&view, island->mapToScene(QPointF(island->width() / 2 + attempt % 2, island->height() / 2)).toPoint());
            asked = QTest::qWaitFor([&] { return !tip.isEmpty() && tip.last().at(0).toString() == u"AI limits"_s; }, 1200);
        }
        QVERIFY(asked);
        QCOMPARE(tip.last().at(3).toString(), claude + u"\n"_s + codex);

        // The tip itself, from what the dock asked for, in the same engine as DockManager does: one plan a line,
        // and a name from outside is text, not markup.
        QQuickView tipView(&engine, nullptr);
        tipView.setResizeMode(QQuickView::SizeViewToRootObject);
        tipView.setInitialProperties({{u"text"_s, tip.last().at(0)}, {u"detail"_s, tip.last().at(3).toString() + u"\n<b>x</b>"_s}});
        tipView.setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_DOCK_QML_DIR "/Tip.qml")));
        QVERIFY2(tipView.status() == QQuickView::Ready, qPrintable(tipView.errors().value(0).toString()));
        QQuickItem *detail = find(tipView.rootObject(), u"tipDetail"_s);
        QVERIFY(detail);
        QCOMPARE(detail->property("lineCount").toInt(), 3);
        QCOMPARE(detail->property("textFormat").toInt(), int(Qt::PlainText));
        QVERIFY(detail->width() <= tipView.rootObject()->width());

        QVERIFY(load({week(u"Claude"_s, 45)}));
        island = settled(view, u"dock-item:metrics:limits"_s);
        QVERIFY(island);
        outer = find(island, u"metricLimitsOuter"_s);
        QVERIFY(outer);
        QCOMPARE(outer->property("arcColor").value<QColor>(), theme->property("accent").value<QColor>());   // 45 is not below 45
        QVERIFY(!find(island, u"metricLimitsInner"_s));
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
