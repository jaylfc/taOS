// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QGuiApplication>
#include <QQmlEngine>
#include <QQuickView>
#include <QQuickItem>
#include <QTemporaryDir>
#include <QtQml>
#include <QtTest>

#include "controller.h"
#include "engine.h"
#include "frecency.h"
#include "glass.h"
#include "host.h"
#include "iconprovider.h"
#include "theme.h"
#include "thememanager.h"

using namespace taos::search;
using taos::launcher::Controller;
using taos::launcher::Host;

class TestHome : public QObject {
    Q_OBJECT
    QTemporaryDir m_tmp;
    SearchEngine m_engine;
    std::shared_ptr<Frecency> m_frec;
    Theme m_theme;
    std::unique_ptr<ThemeManager> m_themes;
    Style m_style{&m_theme};
    std::unique_ptr<Controller> m_c;
    QQmlEngine m_qml;
    std::unique_ptr<Host> m_host;

private slots:
    void initTestCase() {
        qRegisterMetaType<QList<taos::search::Row>>();
        m_frec = std::make_shared<Frecency>(m_tmp.path() + "/f.json");
        ThemeManager::Options to;
        to.watch = false;
        to.transitionMs = 0;
        to.reduceMotion = true;
        to.appearancePath = m_tmp.path() + QStringLiteral("/appearance.json");
        m_themes = std::make_unique<ThemeManager>(&m_theme, to);
        QVERIFY(m_themes->start());
        m_c = std::make_unique<Controller>(&m_engine, m_frec);
        m_c->setLaunchDelay(0);
        QQmlEngine::setObjectOwnership(m_c.get(), QQmlEngine::CppOwnership);
        qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Style", &m_style);
        qmlRegisterSingletonInstance("Taos.Launcher", 1, 0, "Launcher", m_c.get());
        m_qml.addImageProvider(QStringLiteral("icon"), new taos::launcher::IconProvider());
        m_host = std::make_unique<Host>(&m_qml, m_c.get(), &m_theme);
        QString err;
        QVERIFY2(m_host->load(QUrl(QStringLiteral("qrc:/taos/launcher/qml/Launcher.qml")), &err), qPrintable(err));
    }

    void homeResurfacesAndResizes() {
        m_c->setHome(true);
        m_c->show();
        QQuickView *v = m_host->view();
        QVERIFY(v);
        QTRY_VERIFY_WITH_TIMEOUT(v->isVisible(), 2000);

        // The compositor closed the layer surface: a hidden home screen must come back.
        v->hide();
        QTRY_VERIFY_WITH_TIMEOUT(v->isVisible(), 2000);
        QVERIFY(m_c->isOpen());

        QTRY_COMPARE_WITH_TIMEOUT(v->size(), QGuiApplication::primaryScreen()->geometry().size(), 2000);

        // On screen the compositor gives the size: it leaves out the bar. Our own full size put the home screen under it.
        v->resize(1200, 540);
        m_c->show();   // the supervisor's nudge after a turn
        m_host->syncToScreen();
        QTest::qWait(300);
        QCOMPARE(v->size(), QSize(1200, 540));
        QVERIFY(v->isVisible());
        QVERIFY(m_c->isOpen());
    }

    void nonHomeStaysHidden() {
        m_c->setHome(false);
        m_c->show();
        QQuickView *v = m_host->view();
        QVERIFY(v);
        QTRY_VERIFY_WITH_TIMEOUT(v->isVisible(), 2000);
        m_c->hide();
        QTRY_VERIFY_WITH_TIMEOUT(!v->isVisible(), 2000);
        QTest::qWait(200);
        QVERIFY(!v->isVisible());   // without --home it must not come back
    }

    void nonHomeDoesNotTrackGeometry() {
        m_c->setHome(true);
        m_c->show();
        QQuickView *v = m_host->view();
        QVERIFY(v);
        QTRY_VERIFY_WITH_TIMEOUT(v->isVisible(), 2000);
        QVERIFY(m_host->tracksScreen());

        m_c->setHome(false);
        m_c->hide();
        QTRY_VERIFY_WITH_TIMEOUT(!v->isVisible(), 2000);
        m_host->syncToScreen();   // transition path: must stop tracking when no longer home
        QVERIFY(!m_host->tracksScreen());

        const QSize before = v->size();
        v->resize(before + QSize(123, 45));   // stand-in for a geometry change while closed
        m_host->syncToScreen();
        QVERIFY(!m_host->tracksScreen());
        // a closed desktop launcher must not be resized back to the screen
        QCOMPARE(v->size(), before + QSize(123, 45));
    }

    void homeMobileProfileUsesPhoneStyleWhenTurned() {
        qputenv("TAOS_KWIN_PROFILE", "mobile");
        m_c->setHome(true);
        m_c->show();
        QQuickView *v = m_host->view();
        QVERIFY(v);
        QTRY_VERIFY_WITH_TIMEOUT(v->isVisible(), 2000);
        v->resize(540, 1200);
        QTRY_COMPARE_WITH_TIMEOUT(v->rootObject()->width(), 540.0, 2000);
        v->resize(1200, 540);
        QTRY_VERIFY_WITH_TIMEOUT(v->rootObject() != nullptr, 2000);
        QTRY_COMPARE_WITH_TIMEOUT(v->rootObject()->property("phone").toBool(), true, 2000);
        QCOMPARE(v->rootObject()->property("fullScreen").toBool(), true);
        qunsetenv("TAOS_KWIN_PROFILE");
    }
};

QTEST_MAIN(TestHome)
#include "launcher_test_home.moc"
