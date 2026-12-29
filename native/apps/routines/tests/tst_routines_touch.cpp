// SPDX-License-Identifier: AGPL-3.0-or-later
// Routines: every pressable must have a 44 px touch reach in a phone window (tests/touchwalk.h).
#include "apphost.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstRoutinesTouch : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;

    QQuickItem *visible(const QString &name)
    {
        return findItem(m_win->contentItem(),
                        [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    bool shown(const QString &name)
    {
        return waitFor([&] { auto *i = visible(name); return i && i->height() > 0; });
    }
    void click(const QString &name)
    {
        QVERIFY2(shown(name), qPrintable(name));
        QVERIFY(waitFor([&] { return visible(name)->isEnabled(); }));
        QMetaObject::invokeMethod(visible(name), "clicked");
    }
    void open(const QJsonObject &config = {})
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"reset"_s, true}});
        m_fake->config({{u"member"_s, false}, {u"fail"_s, QJsonValue()}});
        if (!config.isEmpty())
            m_fake->config(config);
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.routines"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.routines/Main.qml"_s);
        QVERIFY(m_win);
        touch::toPhone(m_win);
    }
    void page()
    {
        open();
        click(u"routine_2"_s);
        QVERIFY(shown(u"routineName"_s));
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
        open();
        const QString error = touch::controls(qmlEngine(m_win));
        QVERIFY2(error.isEmpty(), qPrintable(error));
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    void list()
    {
        open();
        QVERIFY(shown(u"routine_2"_s));
        TOUCH_PAGE(m_win, "routines", u"list"_s);
    }
    void detail()
    {
        page();
        TOUCH_PAGE(m_win, "routines", u"detail"_s);
    }
    void choose()
    {
        open();
        click(u"sideAction"_s);
        QVERIFY(shown(u"preset_1"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "routines", u"new"_s);
    }
    void form()
    {
        open();
        click(u"sideAction"_s);
        click(u"startEmpty"_s);
        QVERIFY(shown(u"formSubmit"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "routines", u"form"_s);
    }
    void preset()
    {
        open();
        click(u"sideAction"_s);
        click(u"preset_2"_s);
        QVERIFY(shown(u"presetAdd"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "routines", u"preset"_s);
    }
    void remove_sheet()
    {
        page();
        click(u"removeRoutine"_s);
        QVERIFY(shown(u"confirmAccept"_s));
        QTest::qWait(300);
        TOUCH_PAGE(m_win, "routines", u"delete"_s);
    }
    void empty()
    {
        open({{u"routines"_s, QJsonArray()}});
        QVERIFY(shown(u"emptyRoutines"_s));
        TOUCH_PAGE(m_win, "routines", u"empty"_s);
    }
    void away()
    {
        open({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/tasks"_s}, {u"status"_s, 500}, {u"times"_s, 99}}}});
        QVERIFY(shown(u"loadError"_s));
        TOUCH_PAGE(m_win, "routines", u"away"_s);
    }
};

TOUCH_MAIN(TstRoutinesTouch)
#include "tst_routines_touch.moc"
