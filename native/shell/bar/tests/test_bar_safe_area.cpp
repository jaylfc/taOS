// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QQuickItem>
#include <QQuickView>
#include <QQmlEngine>
#include <QtQml>
#include <QtTest>

#include "barmanager.h"
#include "theme.h"
#include "thememanager.h"

namespace {
QQuickItem *find(QQuickItem *at, const QString &name, bool visibleOnly) {
    if (!at) return nullptr;
    if (at->objectName() == name && (!visibleOnly || at->isVisible())) return at;
    for (QQuickItem *c : at->childItems())
        if (QQuickItem *f = find(c, name, visibleOnly)) return f;
    return nullptr;
}

QRectF rectInRoot(QQuickItem *item, QQuickItem *root) {
    QPointF p = item->mapToItem(root, QPointF(0, 0));
    return QRectF(p.x(), p.y(), item->width(), item->height());
}
}  // namespace

class TestBarSafeArea : public QObject {
    Q_OBJECT
    QQmlEngine engine;
    Theme theme;
    std::unique_ptr<ThemeManager> themes;
    QJSValue menuHost;

    static QVariantMap trayIcon(const QString &id) {
        return {{"id", id}, {"name", id}, {"description", QString()}, {"icon", QString()}, {"symbolic", false},
                {"attention", false}, {"hasMenu", false}, {"itemIsMenu", false}};
    }

    void registerSingletons() {
        ThemeManager::Options opts;
        opts.reduceMotion = true;
        themes = std::make_unique<ThemeManager>(&theme, opts);
        QString err;
        QVERIFY2(themes->start(&err), qPrintable(err));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);

        auto jsObj = [&](const QVariantMap &props, const QStringList &methods = {}) {
            return [props, methods](QQmlEngine *, QJSEngine *js) {
                QJSValue o = js->newObject();
                for (auto it = props.cbegin(); it != props.cend(); ++it)
                    o.setProperty(it.key(), js->toScriptValue(it.value()));
                for (const QString &m : methods)
                    o.setProperty(m, js->evaluate(QStringLiteral("(function(){})")));
                return o;
            };
        };

        qmlRegisterSingletonType("Taos.Bar", 1, 0, "DockPresence",
                                 jsObj({{"activeOutputs", QVariantList()}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "DesktopView",
                                 jsObj({{"overview", false}}, QStringList{"toggle"}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "Launcher",
                                 jsObj({}, QStringList{"launch"}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "Network",
                                 jsObj({{"description", QString("Network")}, {"kind", 0}, {"strength", 3}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "Audio",
                                 jsObj({{"description", QString("Audio")}, {"level", 50}, {"hasOutput", true},
                                        {"muted", false}, {"percent", 50}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "Battery",
                                 jsObj({{"present", true}, {"description", QString("Battery")}, {"percent", 100},
                                        {"charging", false}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "Clock",
                                 jsObj({{"date", QString("Mon 1 Jan")}, {"time", QString("12:00")}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "Display",
                                 jsObj({{"outputs", QVariantList{QVariantMap{{"name", "DSI-1"}}}}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "StatusIcons",
                                 jsObj({{"items", QVariantList{trayIcon("one"), trayIcon("two")}}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "Workspaces",
                                 jsObj({{"list", QVariantList()}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "SystemMenu",
                                 jsObj({{"canOpenHomePanel", false}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "MenuHost", [this](QQmlEngine *, QJSEngine *js) {
            menuHost = js->evaluate(QStringLiteral("({opened: 0, openSystem() { this.opened++ }})"));
            return menuHost;
        });
    }

    QQuickView *load(const QVariantMap &props) {
        auto *view = new QQuickView(&engine, nullptr);
        view->setResizeMode(QQuickView::SizeViewToRootObject);
        view->resize(540, 40);
        view->setInitialProperties(props);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/Bar.qml")));
        if (view->status() != QQuickView::Ready) {
            for (const auto &e : view->errors())
                qWarning() << e.toString();
            delete view;
            return nullptr;
        }
        view->show();
        if (!QTest::qWaitForWindowExposed(view)) {
            delete view;
            return nullptr;
        }
        return view;
    }

    QQuickView *loadAt(const QVariantMap &props, int width) {
        auto *view = new QQuickView(&engine, nullptr);
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->setInitialProperties(props);
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/Bar.qml")));
        if (view->status() != QQuickView::Ready) {
            for (const auto &e : view->errors())
                qWarning() << e.toString();
            delete view;
            return nullptr;
        }
        view->resize(width, int(view->rootObject()->height()));
        view->show();
        if (!QTest::qWaitForWindowExposed(view)) {
            delete view;
            return nullptr;
        }
        return view;
    }

private slots:
    void initTestCase() { registerSingletons(); }

    void phoneSafeAreaGeometry() {
        auto *view = load({{"barHeight", 40}, {"barEdge", QStringLiteral("top")}, {"outputName", QString()},
                           {"safeAreaLeft", 94}, {"safeAreaRight", 54}, {"phoneProfile", true}});
        QVERIFY(view);
        auto *root = view->rootObject();
        QVERIFY(root);
        QVERIFY(root->height() >= 64);

        const QRect hole(45, 21, 26, 26);
        for (const QString &name : {QStringLiteral("taosButton"), QStringLiteral("networkItem"),
                                    QStringLiteral("audioItem"), QStringLiteral("clockButton")}) {
            auto *item = find(root, name, true);
            QVERIFY2(item, qPrintable(name));
            QVERIFY(item->isVisible());
            QVERIFY(!rectInRoot(item, root).toRect().intersects(hole));
            QRectF r = rectInRoot(item, root);
            QVERIFY(r.x() >= 0 && r.x() + r.width() <= root->width());
            QVERIFY(r.y() >= 0 && r.y() + r.height() <= root->height());
            QVERIFY(item->width() >= 48 && item->height() >= 48);
        }

        auto *battery = find(root, QStringLiteral("batteryItem"), true);
        QVERIFY(battery);
        QVERIFY(rectInRoot(battery, root).right() <= root->width() - 54);
        // A phone has no icon desktop to switch to and one launcher button is enough.
        QVERIFY(!find(root, QStringLiteral("desktopViewItem"), true));
        QVERIFY(!find(root, QStringLiteral("launcherButton"), true));

        delete view;
    }

    // The phone at its fullest: battery at 100 %, a display, a long app name and two tray icons.
    void nothingLiesOnTheHomeButton() {
        auto *view = load({{"barHeight", 40}, {"outputName", QString()}, {"safeAreaLeft", 94}, {"safeAreaRight", 54},
                           {"phoneProfile", true}, {"focusedAppName", QStringLiteral("A program with a very long name")}});
        QVERIFY(view);
        auto *root = view->rootObject();
        QList<QRectF> places;
        for (const char *name : {"taosButton", "networkItem", "audioItem", "batteryItem", "clockButton"}) {
            auto *item = find(root, QString::fromLatin1(name), true);
            QVERIFY2(item, name);
            // the row places its items just before the first picture
            QTRY_VERIFY2_WITH_TIMEOUT(rectInRoot(item, root).left() >= 94 && rectInRoot(item, root).right() <= root->width() - 54,
                                      qPrintable(QStringLiteral("%1 at %2, width %3, bar %4").arg(QLatin1String(name)).arg(rectInRoot(item, root).left()).arg(item->width()).arg(root->width())), 3000);
            const QRectF r = rectInRoot(item, root);
            for (const QRectF &other : std::as_const(places)) QVERIFY2(!other.intersects(r), name);
            places << r;
        }
        for (const char *name : {"displayItem", "windowSlot", "statusArea"})
            QVERIFY2(!find(root, QString::fromLatin1(name), true), name);
        QTest::mouseClick(view, Qt::LeftButton, Qt::NoModifier, places.first().center().toPoint());
        QCOMPARE(menuHost.property("opened").toInt(), 1);
        delete view;
    }

    void noSafeAreaEqualsToday() {
        auto *view = load({{"barHeight", 40}, {"barEdge", QStringLiteral("top")}, {"outputName", QString()},
                           {"phoneProfile", false}});
        QVERIFY(view);
        auto *root = view->rootObject();
        QVERIFY(root);
        QCOMPARE(root->height(), 40);
        auto *taos = find(root, QStringLiteral("taosButton"), true);
        QVERIFY(taos);
        QCOMPARE(rectInRoot(taos, root).x(), 8.0);  // sidePadding - 4
        QVERIFY(find(root, QStringLiteral("batteryPercent"), true));
        QVERIFY(find(root, QStringLiteral("audioItem"), true));
        delete view;
    }

    void desktopProfileAt540Unchanged() {
        auto *view = loadAt({{"barHeight", 40}, {"outputName", QString()}, {"phoneProfile", false}}, 540);
        QVERIFY(view);
        auto *root = view->rootObject();
        QVERIFY(root);
        QTRY_COMPARE_WITH_TIMEOUT(int(root->width()), 540, 2000);
        QVERIFY(find(root, QStringLiteral("taosButton"), true));
        QVERIFY(find(root, QStringLiteral("launcherButton"), true));
        QVERIFY(find(root, QStringLiteral("desktopViewItem"), true));
        QVERIFY(find(root, QStringLiteral("displayItem"), true));
        QVERIFY(find(root, QStringLiteral("networkItem"), true));
        QVERIFY(find(root, QStringLiteral("audioItem"), true));
        QVERIFY(find(root, QStringLiteral("batteryItem"), true));
        QVERIFY(find(root, QStringLiteral("batteryPercent"), true));
        QVERIFY(find(root, QStringLiteral("clockButton"), true));
        QCOMPARE(root->height(), 40);
        delete view;
    }

    void noOverlapAtPhoneWidths() {
        for (int width : {360, 393, 540}) {
            auto *view = loadAt({{"barHeight", 40}, {"outputName", QString()}, {"safeAreaLeft", 94}, {"safeAreaRight", 54},
                               {"phoneProfile", true}, {"focusedAppName", QStringLiteral("A program with a very long name")}}, width);
            QVERIFY(view);
            auto *root = view->rootObject();
            QVERIFY(root);
            QTRY_COMPARE_WITH_TIMEOUT(int(root->width()), width, 2000);
            QList<QRectF> places;
            QStringList names;
            const QStringList wanted = {QStringLiteral("taosButton"), QStringLiteral("networkItem"),
                                        QStringLiteral("audioItem"), QStringLiteral("batteryItem"),
                                        QStringLiteral("clockButton")};
            for (const QString &name : wanted) {
                auto *item = find(root, name, true);
                if (!item) continue;
                const QRectF r = rectInRoot(item, root);
                QVERIFY2(r.left() >= 94, qPrintable(QStringLiteral("%1 left %2 at %3").arg(name).arg(r.left()).arg(width)));
                QVERIFY2(r.right() <= root->width() - 54, qPrintable(QStringLiteral("%1 right %2 at %3").arg(name).arg(r.right()).arg(width)));
                for (int i = 0; i < places.size(); ++i)
                    QVERIFY2(!places.at(i).intersects(r), qPrintable(QStringLiteral("%1 overlaps %2 at %3 wide").arg(name, names.at(i)).arg(width)));
                places << r;
                names << name;
            }
            for (const char *name : {"taosButton", "networkItem", "batteryItem", "clockButton"})
                QVERIFY2(find(root, QString::fromLatin1(name), true), qPrintable(QStringLiteral("%1 missing at %2").arg(QLatin1String(name)).arg(width)));
            const QRect hole(45, 21, 26, 26);
            for (const QString &name : names)
                QVERIFY2(!rectInRoot(find(root, name, true), root).toRect().intersects(hole),
                         qPrintable(QStringLiteral("%1 in hole at %2").arg(name).arg(width)));
            delete view;
        }
    }

    void narrowWidthDropsLeastImportantFirst() {
        for (int width : {360, 393}) {
            auto *view = loadAt({{"barHeight", 40}, {"outputName", QString()}, {"safeAreaLeft", 94}, {"safeAreaRight", 54},
                               {"phoneProfile", true}, {"focusedAppName", QStringLiteral("A program with a very long name")}}, width);
            QVERIFY(view);
            auto *root = view->rootObject();
            QVERIFY(root);
            QTRY_COMPARE_WITH_TIMEOUT(int(root->width()), width, 2000);
            QVERIFY2(find(root, QStringLiteral("taosButton"), true), qPrintable(QString::number(width)));
            QVERIFY2(find(root, QStringLiteral("networkItem"), true), qPrintable(QString::number(width)));
            QVERIFY2(find(root, QStringLiteral("batteryItem"), true), qPrintable(QString::number(width)));
            QVERIFY2(find(root, QStringLiteral("clockButton"), true), qPrintable(QString::number(width)));
            QVERIFY2(!find(root, QStringLiteral("audioItem"), true), qPrintable(QStringLiteral("audio should drop first at %1").arg(width)));
            delete view;
        }
    }

    void phone540KeepsBatteryPercent() {
        auto *view = loadAt({{"barHeight", 40}, {"outputName", QString()}, {"safeAreaLeft", 94}, {"safeAreaRight", 54},
                           {"phoneProfile", true}, {"focusedAppName", QStringLiteral("A program with a very long name")}}, 540);
        QVERIFY(view);
        auto *root = view->rootObject();
        QVERIFY(root);
        QTRY_COMPARE_WITH_TIMEOUT(int(root->width()), 540, 2000);
        QVERIFY2(find(root, QStringLiteral("batteryItem"), true), "battery stays at 540");
        QVERIFY2(find(root, QStringLiteral("batteryPercent"), true), "battery percent visible at 540 like today");
        QVERIFY2(find(root, QStringLiteral("audioItem"), true), "audio fits at 540");
        delete view;
    }

    void onlyThreeWholeNumbersAreASafeArea() {
        QMargins area(1, 2, 3, 0);
        for (const char *bad : {"", "bad", "1,2", "1,2,3,4", "94,0,401", "-1,0,54", "94,0,5.5"}) {
            QVERIFY2(!BarManager::parseSafeArea(QString::fromLatin1(bad), &area), bad);
            QCOMPARE(area, QMargins(1, 2, 3, 0));
        }
        QVERIFY(BarManager::parseSafeArea(QStringLiteral("94, 0,54"), &area));
        QCOMPARE(area, QMargins(94, 0, 54, 0));
    }

    void safeAreaAcceptsScaleAndConverts() {
        QMargins area;
        qreal refScale = 0;
        for (const char *bad : {"1,2,3,4,5", "94,0,54,0", "94,0,54,-1", "94,0,54,nan", "94,0,54,9", "94,0,54,abc"})
            QVERIFY2(!BarManager::parseSafeArea(QString::fromLatin1(bad), &area, &refScale), bad);
        QVERIFY(BarManager::parseSafeArea(QStringLiteral("94,0,54"), &area, &refScale));
        QCOMPARE(area, QMargins(94, 0, 54, 0));
        QCOMPARE(refScale, 2.0);
        QVERIFY(BarManager::parseSafeArea(QStringLiteral("94,0,54,2"), &area, &refScale));
        QCOMPARE(refScale, 2.0);
        const QMargins at2 = BarManager::scaleSafeArea(area, refScale, 2.0);
        const QMargins at275 = BarManager::scaleSafeArea(area, refScale, 2.75);
        QCOMPARE(at2, QMargins(94, 0, 54, 0));
        QCOMPARE(at275.left(), qRound(94.0 * 2.0 / 2.75));
        QCOMPARE(at275.right(), qRound(54.0 * 2.0 / 2.75));
        QVERIFY(qAbs(qRound(at2.left() * 2.0) - qRound(at275.left() * 2.75)) <= 2);
        QVERIFY(qAbs(qRound(at2.right() * 2.0) - qRound(at275.right() * 2.75)) <= 2);
    }

    // The order in which things go is fixed: never sound without the battery's number, and what went stays away.
    void narrowerNeverBringsSomethingBack() {
        auto *view = loadAt({{"barHeight", 40}, {"outputName", QString()}, {"safeAreaLeft", 94}, {"safeAreaRight", 54},
                             {"phoneProfile", true}}, 540);
        QVERIFY(view);
        auto *root = view->rootObject();
        bool audio = true, percent = true, sawPercentAlone = false;
        for (int width = 540; width >= 360; width -= 4) {
            view->resize(width, view->height());
            QTRY_COMPARE_WITH_TIMEOUT(int(root->width()), width, 2000);
            const bool a = find(root, QStringLiteral("audioItem"), true), p = find(root, QStringLiteral("batteryPercent"), true);
            QVERIFY2(!a || p, qPrintable(QStringLiteral("sound without the battery's number at %1").arg(width)));
            QVERIFY2((audio || !a) && (percent || !p), qPrintable(QStringLiteral("something came back at %1").arg(width)));
            sawPercentAlone = sawPercentAlone || (p && !a);
            audio = a;
            percent = p;
            QTRY_VERIFY2_WITH_TIMEOUT(rectInRoot(find(root, QStringLiteral("taosButton"), true), root).right()
                                      <= rectInRoot(find(root, QStringLiteral("networkItem"), true), root).left(), qPrintable(QString::number(width)), 2000);
        }
        QVERIFY(sawPercentAlone);
        QVERIFY(!audio && !percent);
        delete view;
    }
};

QTEST_MAIN(TestBarSafeArea)
#include "test_bar_safe_area.moc"
