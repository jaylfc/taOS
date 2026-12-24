// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings shows no keyboard shortcuts on a phone with no typing keyboard: the group, search and a direct jump.
// Fake engines and temporary folders; the input devices are a fixture file (TAOS_INPUT_DEVICES).
#include <QQmlApplicationEngine>
#include <QtQml/qqml.h>

#include "apphost.h"
#include "inputfixtures.h"
#include "rig.h"
#include "storeengine.h"

using namespace Qt::StringLiterals;

class TstKeyboardShortcuts : public QObject
{
    Q_OBJECT
    std::unique_ptr<Rig> m_rig;
    std::unique_ptr<Taos::Session> m_session;
    std::unique_ptr<Taos::AppContext> m_context;
    std::unique_ptr<QQmlApplicationEngine> m_engine;
    QQuickWindow *m_win = nullptr;

    void devices(const QByteArray &text)
    {
        QFile f(m_rig->path(u"input-devices"_s));
        QVERIFY(f.open(QIODevice::WriteOnly | QIODevice::Truncate));
        f.write(text);
    }
    // the phone signal (C++ reads it at each use), the devices, and a window size; then the Desktop page, made anew
    void openDesktopPage(bool phone, const QByteArray &input, const QSize &size)
    {
        if (phone)
            qputenv("TAOS_PHONE_CHROME", "1");
        else
            qunsetenv("TAOS_PHONE_CHROME");
        devices(input);
        m_win->resize(size);
        QVERIFY(m_rig->ctx->nav()->navigate(u"appearance"_s));
        QTest::qWait(50);
        QVERIFY(m_rig->ctx->nav()->navigate(u"desktop"_s));
        m_win->setProperty("inDetail", true);
        QTest::qWait(150);
    }
    QQuickItem *group(const QString &heading)
    {
        return findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->property("heading").toString() == heading; });
    }
    bool shown(const QString &heading)
    {
        QQuickItem *g = group(heading);
        return g && g->isVisible();
    }
    QStringList found(const QString &query)
    {
        QStringList ids;
        for (const QVariant &v : m_rig->ctx->catalog()->search(query))
            ids << v.toMap().value(u"id"_s).toString();
        return ids;
    }
    static const QStringList &shortcutWords()
    {
        static const QStringList w{u"hotkeys"_s, u"shortcuts"_s, u"keyboard"_s, u"keys"_s, u"bindings"_s};
        return w;
    }
    void allThere()
    {
        QVERIFY(shown(u"Windows"_s));
        QVERIFY(shown(u"Keyboard shortcuts"_s));
        for (const QString &w : shortcutWords())
            QVERIFY2(found(w).contains(u"desktop.shortcuts"_s), qPrintable(w));
        for (const QString &w : {u"keyboard"_s, u"shortcuts"_s, u"keys"_s})
            QVERIFY2(found(w).contains(u"desktop"_s), qPrintable(w));
        QVERIFY(m_rig->ctx->nav()->navigate(u"appearance"_s));
        QSignalSpy reveal(m_rig->ctx->nav(), &TaosSettings::Navigator::revealRequested);
        QVERIFY(m_rig->ctx->nav()->navigate(QString(), u"desktop.shortcuts"_s));
        QCOMPARE(m_rig->ctx->nav()->section(), u"desktop"_s);
        QCOMPARE(reveal.count(), 1);
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_rig = std::make_unique<Rig>(QStringLiteral("two.json"));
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
    }
    void cleanupTestCase()
    {
        m_engine.reset();
        m_context.reset();
        m_session.reset();
        m_rig.reset();
    }

    void phoneWithoutKeyboardHasNoGroup_data()
    {
        QTest::addColumn<QSize>("size");
        QTest::newRow("upright") << QSize(540, 1200);
        QTest::newRow("as wide as a desktop") << QSize(1440, 900);   // the phone signal decides, not the width
    }
    void phoneWithoutKeyboardHasNoGroup()
    {
        QFETCH(QSize, size);
        openDesktopPage(true, InputFixtures::Phone, size);
        QVERIFY(shown(u"Windows"_s));
        QVERIFY(group(u"Keyboard shortcuts"_s));
        QVERIFY(!shown(u"Keyboard shortcuts"_s));
    }
    void phoneWithoutKeyboardSearchDoesNotLeadThere()
    {
        openDesktopPage(true, InputFixtures::Phone, {540, 1200});
        for (const QString &w : shortcutWords()) {
            const QStringList ids = found(w);
            QVERIFY2(!ids.contains(u"desktop.shortcuts"_s), qPrintable(w));
            QVERIFY2(!ids.contains(u"desktop"_s), qPrintable(w));
        }
        // the rest of the section and of the catalogue is found as before
        QVERIFY(found(u"tiling"_s).contains(u"desktop"_s));
        QVERIFY(found(u"windows"_s).contains(u"desktop"_s));
        QVERIFY(found(u"window style"_s).contains(u"desktop.mode"_s));
        QVERIFY(found(u"keyboard"_s).contains(u"network.bluetooth"_s));
    }
    void phoneWithoutKeyboardJumpStaysPut()
    {
        openDesktopPage(true, InputFixtures::Phone, {540, 1200});
        QVERIFY(m_rig->ctx->nav()->navigate(u"appearance"_s));
        QSignalSpy reveal(m_rig->ctx->nav(), &TaosSettings::Navigator::revealRequested);
        QVERIFY(!m_rig->ctx->nav()->navigate(QString(), u"desktop.shortcuts"_s));
        QVERIFY(!m_rig->ctx->nav()->applyArguments({u"--setting"_s, u"desktop.shortcuts"_s}));
        QCOMPARE(m_rig->ctx->nav()->section(), u"appearance"_s);
        QCOMPARE(m_rig->ctx->nav()->setting(), QString());
        QCOMPARE(reveal.count(), 0);
        QVERIFY(m_rig->ctx->nav()->navigate(QString(), u"desktop.mode"_s));
    }
    void phoneWithKeyboardHasAll()
    {
        openDesktopPage(true, InputFixtures::Phone + InputFixtures::Keyboard, {540, 1200});
        allThere();
    }
    void desktopHasAll_data()
    {
        QTest::addColumn<QByteArray>("input");
        QTest::addColumn<QSize>("size");
        QTest::newRow("with a keyboard") << InputFixtures::Keyboard << QSize(1440, 900);
        QTest::newRow("without a keyboard") << InputFixtures::Phone << QSize(1440, 900);
        QTest::newRow("narrow window without a keyboard") << InputFixtures::Phone << QSize(540, 900);
    }
    void desktopHasAll()
    {
        QFETCH(QByteArray, input);
        QFETCH(QSize, size);
        openDesktopPage(false, input, size);
        allThere();
    }
    // a Bluetooth keyboard connected while Settings is open counts the next time: no restart
    void keyboardConnectedLaterCounts()
    {
        openDesktopPage(true, InputFixtures::Phone, {540, 1200});
        QVERIFY(!found(u"hotkeys"_s).contains(u"desktop.shortcuts"_s));
        devices(InputFixtures::Phone + InputFixtures::Keyboard);
        QVERIFY(found(u"hotkeys"_s).contains(u"desktop.shortcuts"_s));
        // back to the list and into the same section again: the page is not made anew, and still looks again
        m_win->setProperty("inDetail", false);
        QTest::qWait(100);
        m_win->setProperty("inDetail", true);
        QTest::qWait(100);
        QVERIFY(shown(u"Keyboard shortcuts"_s));
        devices(InputFixtures::Phone);
        m_win->setProperty("inDetail", false);
        QTest::qWait(100);
        m_win->setProperty("inDetail", true);
        QTest::qWait(100);
        QVERIFY(!shown(u"Keyboard shortcuts"_s));
    }
};

int main(int argc, char *argv[])
{
    qputenv("QT_QPA_PLATFORM", "offscreen");
    qputenv("QT_QUICK_BACKEND", "software");
    QGuiApplication app(argc, argv);
    TstKeyboardShortcuts test;
    return QTest::qExec(&test, argc, argv);
}
#include "tst_keyboardshortcuts.moc"
