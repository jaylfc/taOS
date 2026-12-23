// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings: every pressable must have a 44 px touch reach in a phone window (../../tests/touchwalk.h).
// Fake engines and temporary folders, as in settings_shots and gpu_shots.
#include <QQmlApplicationEngine>
#include <QtQml/qqml.h>

#include "apphost.h"
#include "fakebluez.h"
#include "rig.h"
#include "storeengine.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstSettingsTouch : public QObject
{
    Q_OBJECT
    PrivateBus m_bus;
    std::unique_ptr<FakeHost> m_fake;
    std::unique_ptr<FakeBluez> m_bluez;
    std::unique_ptr<Rig> m_rig;
    std::unique_ptr<Taos::Client> m_client;
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_context;
    std::unique_ptr<QQmlApplicationEngine> m_engine;
    QQuickWindow *m_win = nullptr;

    void show(const QString &section, const QString &setting = QString())
    {
        m_rig->ctx->nav()->setQuery(QString());
        m_rig->ctx->nav()->navigate(section, setting);
        m_win->setProperty("inDetail", true);
        QTest::qWait(700);
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY2(m_bus.start(), "no dbus-daemon");
        QDBusConnection bluez = m_bus.connect(QStringLiteral("fakebz"));
        m_bluez = std::make_unique<FakeBluez>(bluez);
        m_bluez->addDevice("05", "AirPods Pro", true, true, -40);
        m_bluez->addDevice("01", "Keyboard K380", true, true, -50, 90);
        bluez.registerService(BZ);
        m_fake = std::make_unique<FakeHost>();
        QVERIFY(m_fake->ok());
        m_rig = std::make_unique<Rig>(QStringLiteral("two.json"), true, m_bus.address());
        QTest::qWait(400);
        m_client = std::make_unique<Taos::Client>(hostOptions(m_fake->url()));
        m_client->setBearerToken(u"touch"_s);
        m_rig->ctx->gpu()->setClient(m_client.get());
        m_rig->ctx->gpu()->setAppGroupsProgram(QStringLiteral(FAKE_APPGROUPS));
        m_fake->config({{u"fixture"_s, u"two_mixed"_s}});

        m_session = std::make_unique<Taos::Session>(Taos::ClientOptions());
        Taos::registerQmlTypes();
        Taos::Store::registerStoreQmlTypes();
        m_context = std::make_unique<Taos::AppContext>(m_session.get(), u"my.taos.settings"_s);
        m_context->setStyle(m_rig->ctx->style());
        m_engine = std::make_unique<QQmlApplicationEngine>();
        m_context->setEngine(m_engine.get());
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", m_context.get());
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", m_rig->ctx);
        m_engine->addImportPath(u"qrc:/taos/qml"_s);
        m_engine->load(QUrl(u"qrc:/my.taos.settings/Main.qml"_s));
        QVERIFY(!m_engine->rootObjects().isEmpty());
        m_win = qobject_cast<QQuickWindow *>(m_engine->rootObjects().first());
        QVERIFY(m_win);
        m_win->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_win));
        touch::toPhone(m_win);
        const QString error = touch::controls(m_engine.get());
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase()
    {
        m_engine.reset();
        m_context.reset();
        m_session.reset();
        m_rig.reset();
        m_client.reset();
        m_bluez.reset();
        m_fake.reset();
    }

    void section_list()
    {
        m_win->setProperty("inDetail", false);
        QTest::qWait(500);
        TOUCH_PAGE(m_win, "settings", u"section-list"_s);
    }
    // every section the catalogue has, so a new one is walked without a change here
    void sections()
    {
        QObject *catalog = m_rig->ctx->property("catalog").value<QObject *>();
        QVERIFY(catalog);
        const QVariantList sections = catalog->property("sections").toList();
        QVERIFY(!sections.isEmpty());
        QStringList failed;
        for (const QVariant &s : sections) {
            const QString id = s.toMap().value(u"id"_s).toString();
            show(id);
            if (id == u"gpu"_s) {
                m_rig->ctx->gpu()->refresh();
                QTest::qWait(1500);
            }
            const QString error = touch::check(m_win, u"settings"_s, id);
            if (!error.isEmpty())
                failed << id + u": "_s + error;
        }
        QVERIFY2(failed.isEmpty(), qPrintable(failed.join(u"; "_s)));
    }
    void gpu_engine()
    {
        show(u"gpu"_s);
        m_rig->ctx->gpu()->refresh();
        QTest::qWait(1500);
        m_rig->ctx->gpu()->select(u"engine"_s, u"image-maker"_s);
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "settings", u"gpu-engine"_s);
        m_rig->ctx->gpu()->closeSubject();
    }
    void lock_advanced()
    {
        show(u"lock"_s, u"lock.keepOnMedia"_s);
        TOUCH_PAGE(m_win, "settings", u"lock-advanced"_s);
    }
    void search()
    {
        show(u"appearance"_s);
        m_win->setProperty("inDetail", false);
        m_rig->ctx->nav()->setQuery(u"zoom"_s);
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "settings", u"search"_s);
        m_rig->ctx->nav()->setQuery(QString());
    }
    void display_keep_bar()
    {
        show(u"display"_s);
        DisplayController *c = m_rig->ctx->display()->controller();
        const QVariantMap o = c->outputs().first().toMap();
        for (const QVariant &v : o.value(u"rates"_s).toList())
            if (!v.toMap().value(u"current"_s).toBool()) {
                c->setRefresh(o.value(u"name"_s).toString(), v.toMap().value(u"mHz"_s).toInt());
                break;
            }
        QTest::qWait(600);
        TOUCH_PAGE(m_win, "settings", u"display-keep"_s);
        c->revert();
    }
};

TOUCH_MAIN(TstSettingsTouch)
#include "tst_settings_touch.moc"
