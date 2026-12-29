// SPDX-License-Identifier: AGPL-3.0-or-later
// Channels: every pressable must have a 44 px touch reach in a phone window (tests/touchwalk.h).
#include "apphost.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

class TstChannelsTouch : public QObject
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
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.channels"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.channels/Main.qml"_s);
        QVERIFY(m_win);
        touch::toPhone(m_win);
    }
    void page()
    {
        open();
        click(u"channel_1"_s);
        QVERIFY(shown(u"channelName"_s));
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
        QVERIFY(shown(u"channel_1"_s));
        TOUCH_PAGE(m_win, "channels", u"list"_s);
    }
    void detail()
    {
        page();
        TOUCH_PAGE(m_win, "channels", u"detail"_s);
    }
    void choose()
    {
        open();
        click(u"sideAction"_s);
        QVERIFY(shown(u"kind_telegram"_s));
        TOUCH_PAGE(m_win, "channels", u"choose"_s);
    }
    void form()
    {
        open();
        click(u"sideAction"_s);
        click(u"kind_email"_s);
        QVERIFY(shown(u"formSubmit"_s));
        TOUCH_PAGE(m_win, "channels", u"form"_s);
    }
    void edit()
    {
        page();
        click(u"editRound"_s);
        QVERIFY(shown(u"formSubmit"_s));
        TOUCH_PAGE(m_win, "channels", u"edit"_s);
    }
    void remove_sheet()
    {
        page();
        click(u"removeChannel"_s);
        QVERIFY(shown(u"confirmAccept"_s));
        TOUCH_PAGE(m_win, "channels", u"remove"_s);
    }
    void empty()
    {
        open({{u"channels"_s, QJsonArray()}});
        QVERIFY(shown(u"emptyChannels"_s));
        TOUCH_PAGE(m_win, "channels", u"empty"_s);
    }
    void away()
    {
        open({{u"fail"_s, QJsonObject{{u"path"_s, u"/api/channels"_s}, {u"status"_s, 500}, {u"times"_s, 99}}}});
        QVERIFY(shown(u"loadError"_s));
        TOUCH_PAGE(m_win, "channels", u"away"_s);
    }
};

TOUCH_MAIN(TstChannelsTouch)
#include "tst_channels_touch.moc"
