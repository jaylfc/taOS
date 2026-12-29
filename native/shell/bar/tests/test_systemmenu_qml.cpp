// SPDX-License-Identifier: AGPL-3.0-or-later
// The real SystemMenu.qml with real clicks and keys, over fakes for everything that would touch the machine.
#include <QtTest>
#include <QQuickItem>
#include <QQuickView>
#include <QtQml>
#include <memory>

#include "audio.h"
#include "bluezclient.h"
#include "fakeaudio.h"
#include "menuhost.h"
#include "nmclient.h"
#include "systemfake.h"
#include "theme.h"
#include "thememanager.h"

namespace {
QQuickItem *find(QQuickItem *at, const QString &name) {
    if (at->objectName() == name) return at;
    for (QQuickItem *c : at->childItems())
        if (QQuickItem *f = find(c, name)) return f;
    return nullptr;
}
}

class TestSystemMenuQml : public QObject {
    Q_OBJECT

    FakeSystem *m_fake = nullptr;
    SystemMenu *m_menu = nullptr;
    QQuickView *m_view = nullptr;
    SystemMenu::Deps m_deps;
    Theme m_theme;

    QQuickItem *item(const QString &name) { return find(m_view->rootObject(), name); }
    bool closing() { return m_view->rootObject()->property("closing").toBool(); }
    void click(const QString &name, qreal atX = -1) {
        QQuickItem *i = item(name);
        QVERIFY2(i && i->isVisible(), qPrintable(name));
        QTest::mouseClick(m_view, Qt::LeftButton, {},
                          i->mapToScene(QPointF(atX < 0 ? i->width() / 2 : atX, i->height() / 2)).toPoint());
    }
    QString focused() {
        QQuickItem *f = m_view->activeFocusItem();
        return f ? f->objectName() : QString();
    }
    void open() {
        m_view->setSource(QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/SystemMenu.qml")));
        QVERIFY(m_view->status() == QQuickView::Ready);
        QVERIFY(QTest::qWaitForWindowExposed(m_view));
        QTest::qWait(250);  // the open animation
    }

private slots:
    void initTestCase() {
        static NmClient nm{QDBusConnection(QStringLiteral("none"))};
        static BluezClient bt{QDBusConnection(QStringLiteral("none"))};
        static FakeAudioBackend backend;
        static Audio audio(&backend);
        static MenuHost host(&nm, &bt, &audio);
        static ThemeManager::Options opts;
        opts.reduceMotion = true;
        static ThemeManager themes(&m_theme, opts);
        QString err;
        QVERIFY2(themes.start(&err), qPrintable(err));
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "Theme", &m_theme);
        qmlRegisterSingletonInstance("Taos.Bar", 1, 0, "MenuHost", &host);
        qmlRegisterSingletonType<SystemMenu>("Taos.Bar", 1, 0, "SystemMenu", [this](QQmlEngine *, QJSEngine *) {
            QJSEngine::setObjectOwnership(m_menu, QJSEngine::CppOwnership);
            return m_menu;
        });
    }
    void init() {
        m_fake = new FakeSystem;
        for (const char *m : {"CanSuspend", "CanReboot", "CanPowerOff"})
            m_fake->login1[QString::fromLatin1(m)] = FakeSystem::says(QStringLiteral("yes"));
    }
    void cleanup() {
        delete m_view;
        delete m_menu;
        delete m_fake;
        m_view = nullptr;
        m_menu = nullptr;
    }
    void start() {
        m_menu = new SystemMenu(m_fake->deps());
        m_view = new QQuickView;
        m_view->setResizeMode(QQuickView::SizeRootObjectToView);
        m_view->resize(800, 700);
        m_view->show();
        open();
    }

    void aRefusedSleepKeepsTheMenuAndSaysWhy() {
        m_fake->login1[QStringLiteral("Suspend")] = FakeSystem::errs(QStringLiteral("org.freedesktop.DBus.Error.AccessDenied"));
        start();
        click(QStringLiteral("sysRow_sleep"));
        QVERIFY(!closing());
        QVERIFY(item(QStringLiteral("systemError"))->isVisible());
        m_fake->login1[QStringLiteral("Suspend")] = FakeSystem::says({});
        click(QStringLiteral("sysRow_sleep"));
        QVERIFY(closing());
    }

    void aFailedLockKeepsTheMenu() {
        m_fake->sessionNames = {QStringLiteral("org.freedesktop.ScreenSaver")};
        m_fake->sessionOk = false;
        start();
        click(QStringLiteral("sysRow_lock"));
        QVERIFY(!closing());
        QVERIFY(item(QStringLiteral("systemError"))->isVisible());
    }

    void aFailedConfirmKeepsTheMenu() {
        m_fake->login1[QStringLiteral("Reboot")] = FakeSystem::errs(QStringLiteral("org.freedesktop.DBus.Error.AccessDenied"));
        start();
        click(QStringLiteral("sysRow_restart"));
        QTRY_COMPARE(focused(), QStringLiteral("confirmNo"));
        QTest::qWait(100);  // the card takes its place
        click(QStringLiteral("confirmYes"));
        QVERIFY(m_fake->login1Calls.contains(QStringLiteral("Reboot")));
        QVERIFY(!closing());
        QVERIFY(item(QStringLiteral("systemError"))->isVisible());
    }

    void theQuestionOpensOnCancelAndCancelGoesBack() {
        start();
        item(QStringLiteral("sysRow_restart"))->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(m_view, Qt::Key_Return);
        QTRY_COMPARE(focused(), QStringLiteral("confirmNo"));
        QTest::keyClick(m_view, Qt::Key_Return);
        QCOMPARE(m_menu->armedAction(), QString());
        QTRY_COMPARE(focused(), QStringLiteral("sysRow_restart"));
        QTest::keyClick(m_view, Qt::Key_Return);
        QTRY_COMPARE(focused(), QStringLiteral("confirmNo"));
        QTest::keyClick(m_view, Qt::Key_Escape);
        QCOMPARE(m_menu->armedAction(), QString());
        QVERIFY(!closing());
        QTRY_COMPARE(focused(), QStringLiteral("sysRow_restart"));
        QVERIFY(!m_fake->login1Calls.contains(QStringLiteral("Reboot")));
    }

    void closingTheMenuCancelsTheQuestion() {
        start();
        click(QStringLiteral("sysRow_shutdown"));
        QCOMPARE(m_menu->armedAction(), QStringLiteral("shutdown"));
        delete m_view;
        m_view = nullptr;
        QCOMPARE(m_menu->armedAction(), QString());
    }

    void onlyTheButtonClosesAnApp() {
        m_fake->openWindow(3, kFakePid, QStringLiteral("Draft"));
        start();
        click(QStringLiteral("sysRow_forcequit"));
        QTRY_VERIFY(item(QStringLiteral("quitRow_3")));
        QTest::qWait(50);
        click(QStringLiteral("quitRow_3"), 30);  // on the name
        QCOMPARE(m_fake->count(QStringLiteral("taos-window close 3")), 0);
        click(QStringLiteral("quitButton_3"));
        QCOMPARE(m_fake->count(QStringLiteral("taos-window close 3")), 1);
        QTRY_COMPARE(item(QStringLiteral("quitButton_3"))->property("text").toString(), QStringLiteral("Force quit"));
        QVERIFY(m_fake->killed.isEmpty());
        QTest::qWait(50);
        click(QStringLiteral("quitButton_3"));
        QCOMPARE(m_fake->killed, QList<qint64>{kFakePid});
    }

    void menuRowsArePlainAndPanelRowsKeepTheirIcon() {
        start();
        QQuickItem *row = item(QStringLiteral("sysRow_sleep"));
        QCOMPARE(row->height(), 36.0);
        QVERIFY(!find(row, QStringLiteral("rowIcon"))->isVisible());
        QQmlComponent ordinary(m_view->engine());
        ordinary.setData("import Taos.Bar\nMenuRow { width: 300; title: \"Home\" }",
                         QUrl::fromLocalFile(QStringLiteral(TAOS_BAR_QML_DIR "/inline.qml")));
        std::unique_ptr<QQuickItem> other(qobject_cast<QQuickItem *>(ordinary.create()));
        QVERIFY2(other, qPrintable(ordinary.errorString()));
        other->setParentItem(m_view->rootObject());
        QVERIFY(find(other.get(), QStringLiteral("rowIcon"))->isVisible());
        QVERIFY(other->height() >= 46);
    }

    void withOnlyActivityTheRowOpensActivity() {
        m_fake->present = {QStringLiteral("taos-activity")};
        start();
        click(QStringLiteral("sysRow_forcequit"));
        QCOMPARE(m_fake->launched.value(0).first, QStringLiteral("taos-activity"));
        QVERIFY(closing());
    }
};

QTEST_MAIN(TestSystemMenuQml)
#include "test_systemmenu_qml.moc"
