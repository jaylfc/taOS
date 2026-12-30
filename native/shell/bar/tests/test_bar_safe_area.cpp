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
                                 jsObj({{"present", true}, {"description", QString("Battery")}, {"percent", 80},
                                        {"charging", false}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "Clock",
                                 jsObj({{"date", QString("Mon 1 Jan")}, {"time", QString("12:00")}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "Display",
                                 jsObj({{"outputs", QVariantList()}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "StatusIcons",
                                 jsObj({{"items", QVariantList()}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "Workspaces",
                                 jsObj({{"list", QVariantList()}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "SystemMenu",
                                 jsObj({{"canOpenHomePanel", false}}));
        qmlRegisterSingletonType("Taos.Bar", 1, 0, "MenuHost",
                                 jsObj({}));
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

        auto *statusArea = find(root, QStringLiteral("statusArea"), true);
        QVERIFY(statusArea);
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
};

QTEST_MAIN(TestBarSafeArea)
#include "test_bar_safe_area.moc"
