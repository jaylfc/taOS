// SPDX-License-Identifier: AGPL-3.0-or-later
// The display menu as the bar opens it: the real DisplayMenu.qml over a scripted compositor and screen. A choice of a
// few values is one segmented control, brightness is there when the screen can.
#include <QAccessible>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickView>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "brightness.h"
#include "displaycontroller.h"
#include "drmfixture.h"
#include "fakesway.h"
#include "menuhost.h"
#include "theme.h"
#include "thememanager.h"

class TestPanels : public QObject {
    Q_OBJECT
    QTemporaryDir dir;
    Theme theme;
    std::unique_ptr<ThemeManager> themes;
    FakeSway sway;
    std::unique_ptr<DisplayController> display;
    std::unique_ptr<Brightness> brightness;
    std::unique_ptr<MenuHost> host;
    std::unique_ptr<QQmlEngine> engine;   // singletons live in one engine
    std::unique_ptr<QQuickView> view;
    QStringList commands;

    static QQuickItem *find(QQuickItem *i, const QString &name) {
        if (i->objectName() == name && i->isVisible()) return i;
        for (QQuickItem *c : i->childItems())
            if (QQuickItem *hit = find(c, name)) return hit;
        return nullptr;
    }
    QQuickItem *item(const QString &name) const { return find(view->rootObject(), name); }
    void press(QQuickItem *i) {
        i->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(view.get(), Qt::Key_Return);
    }

private slots:
    void initTestCase() {
        ThemeManager::Options o;
        o.watch = false;
        o.transitionMs = 0;
        o.reduceMotion = true;
        o.appearancePath = dir.path() + "/appearance.json";
        themes = std::make_unique<ThemeManager>(&theme, o);
        QVERIFY(themes->start());
        QVERIFY(sway.load(QStringLiteral(TAOS_DISPLAY_FIXTURES "/owner.json")));
        const QString drm = dir.path() + "/drm";
        addConnector(drm, "HDMI-A-1", "3840x1200\n3840x1200\n3840x2160\n", makeEdid(1043, 326));
        display = std::make_unique<DisplayController>(&sway, DisplayConfigFile(dir.path() + "/display.conf"), drm);
        display->setSettleMs(0);
        QVERIFY(display->refresh());
        brightness = std::make_unique<Brightness>(
            [this](const QString &p, const QStringList &a, const Brightness::Done &done) {
                commands << p + ' ' + a.join(' ');
                const QByteArray out = a.value(0) == "-o"
                    ? QByteArray("Output: 1 HDMI-A-1 uuid\n\tBrightness control: supported, set to 73% and dimming to 100%\n")
                    : QByteArray();
                QTimer::singleShot(0, brightness.get(), [done, out] { done(true, out); });
            },
            dir.path() + "/nobacklight");
        host = std::make_unique<MenuHost>(nullptr, nullptr, nullptr);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Themes", themes.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Display", display.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Brightness", brightness.get());
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", host.get());
        engine = std::make_unique<QQmlEngine>();
    }
    void init() {
        QTest::failOnWarning(QRegularExpression(QStringLiteral("(ReferenceError|TypeError)")));
        view = std::make_unique<QQuickView>(engine.get(), nullptr);
        view->setResizeMode(QQuickView::SizeRootObjectToView);
        view->resize(1000, 1400);
        view->setInitialProperties({{"barHeight", 40}, {"anchorRight", 980.0}});
        view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/DisplayMenu.qml")));
        QCOMPARE(view->status(), QQuickView::Ready);
        view->show();
        QTest::qWait(150);
    }
    void cleanup() { view.reset(); }

    void brightnessIsReadAndSet() {
        QTRY_VERIFY(item("displayBrightness"));
        commands.clear();
        item("displayBrightness")->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(view.get(), Qt::Key_Right);
        QTRY_VERIFY2(commands.contains("kscreen-doctor output.HDMI-A-1.brightness.78"), qPrintable(commands.join(", ")));
    }
    void scaleIsOneSegmentedControl() {
        const int now = display->outputs().value(0).toMap().value("scalePercent").toInt();
        QQuickItem *mine = item(QStringLiteral("scale_%1").arg(now));
        QVERIFY(mine);
        QCOMPARE(QAccessible::queryAccessibleInterface(mine)->role(), QAccessible::RadioButton);
        QVERIFY(mine->property("checked").toBool());
        QQuickItem *other = item(QStringLiteral("scale_%1").arg(now == 100 ? 125 : 100));
        QVERIFY(other);
        QCOMPARE(other->parentItem(), mine->parentItem());   // one track
    }
    void appearanceModesAreOneSegmentedControl() {
        QQuickItem *dark = item("appearance_dark"), *light = item("appearance_light");
        QVERIFY(dark && light);
        QCOMPARE(dark->parentItem(), light->parentItem());
        press(light);
        QTRY_COMPARE(theme.variant(), QStringLiteral("light"));
    }
    // A refresh change is a trial: the question is asked with its countdown, Go back has the keyboard, Escape reverts.
    void aDisplayTrialCountsDownAndEscapeGoesBack() {
        const QString before = sway.log.join(',');
        const int hz = display->outputs().value(0).toMap().value("refreshHz").toInt();
        QQuickItem *other = item(hz == 100 ? "rate_120000" : "rate_100000");
        QVERIFY(other);
        press(other);
        QTRY_VERIFY(display->trialActive());
        QVERIFY2(sway.log.join(',') != before, "nothing was sent to the compositor");
        QTRY_VERIFY(view->activeFocusItem()
                    && view->activeFocusItem()->property("title").toString() == QStringLiteral("Go back"));
        QCOMPARE(display->trialSecondsLeft(), 10);
        QVERIFY(!item("displayBrightness"));
        QTest::keyClick(view.get(), Qt::Key_Escape);
        QTRY_VERIFY(!display->trialActive());
        QCOMPARE(display->outputs().value(0).toMap().value("refreshHz").toInt(), hz);
        QTRY_VERIFY(item("displayBrightness"));
    }
};
QTEST_MAIN(TestPanels)
#include "test_panels.moc"
