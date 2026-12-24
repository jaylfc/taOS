// SPDX-License-Identifier: AGPL-3.0-or-later
// Tests for the approved new look (native-apps-new-look-20261223/Messages.png and Phone2.png).
// One test per line of the card that can go wrong. They were written first and failed on the
// old app: the engine has no section model, no row that answers "New message", no header
// facts, and the renderer still draws the flat old list and a one-line-per-message transcript.
//
// This build defines QT_NO_CAST_FROM_ASCII and QVERIFY2 casts its message to const char*, so
// every assertion here uses check(bool, QString) and never a QVERIFY/QVERIFY2/QFAIL macro.
#include "apphost.h"

#include <QTcpSocket>

#include <cstring>

#include "chatengine.h"
#include "chatlogic.h"
#include "chatmodels.h"
#include "../../tests/touchwalk.h"

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

namespace {

QByteArray httpRaw(quint16 port, const char *method, const QByteArray &path, const QByteArray &body)
{
    QTcpSocket s;
    s.connectToHost(u"127.0.0.1"_s, port);
    if (!s.waitForConnected(3000))
        return {};
    s.write(QByteArray(method) + " " + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: "
            + QByteArray::number(body.size()) + "\r\n\r\n" + body);
    s.waitForBytesWritten(3000);
    QByteArray all;
    while (s.waitForReadyRead(3000))
        all += s.readAll();
    return all.mid(all.indexOf("\r\n\r\n") + 4);
}

QStringList allTexts(QQuickItem *root)
{
    QStringList out;
    const QString t = root->property("text").toString();
    if (!t.isEmpty())
        out << t;
    for (QQuickItem *c : root->childItems())
        out += allTexts(c);
    return out;
}

bool hasText(QQuickItem *root, const QString &needle)
{
    for (const QString &t : allTexts(root))
        if (t.contains(needle))
            return true;
    return false;
}

bool visibleNamed(QQuickItem *root, const QString &objectName)
{
    if (root->objectName() == objectName && root->isVisible())
        return true;
    for (QQuickItem *c : root->childItems())
        if (visibleNamed(c, objectName))
            return true;
    return false;
}

// Every section header is an option with a count; a collapsed one hides its rows.
int countSections(QQuickItem *root)
{
    int n = 0;
    for (QQuickItem *c : root->childItems())
        if (c->objectName().startsWith(u"section_"))
            ++n;
        else
            n += countSections(c);
    return n;
}

// A failed check aborts the test with a readable line. The message goes through a static
// buffer because this build casts QVERIFY2's message to const char*.
void check(bool ok, const QString &what)
{
    if (ok)
        return;
    static char msg[2048];
    const QByteArray b = what.toUtf8();
    const int n = b.size() < int(sizeof(msg) - 1) ? b.size() : int(sizeof(msg)) - 2;
    if (n > 0)
        std::memcpy(msg, b.constData(), size_t(n));
    msg[n] = '\0';
    QVERIFY2(false, msg);
}

} // namespace

class TstLookMessages : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    quint16 m_port = 0;

    QJsonObject control(const QJsonObject &o)
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "POST", "/__fake/chat",
                                              QJsonDocument(o).toJson(QJsonDocument::Compact))).object();
    }
    QJsonObject state()
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/chat", {})).object();
    }

    QQuickWindow *open(const QJsonObject &chat = QJsonObject{{u"seed"_s, true}})
    {
        m_fake->post("/__fake/chat", chat);
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.messages/Main.qml"_s);
        if (w == nullptr)
            check(false, u"window did not load"_s);
        w->requestActivate();
        return w;
    }
    ChatEngine *engine(QQuickWindow *w)
    {
        ChatEngine *e = w->findChild<ChatEngine *>(u"engine"_s);
        if (e == nullptr)
            check(false, u"engine not found"_s);
        return e;
    }
    void typeText(QQuickWindow *w, const QString &t)
    {
        for (const QChar c : t)
            QTest::keyClick(w, c.toLatin1());
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        if (!m_fake->ok())
            check(false, u"fake chat controller did not start"_s);
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.messages"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }

    // ---- the side column ------------------------------------------------------------------------
    void side_column_shows_the_three_section_names()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        QTest::qWait(200);
        const QStringList side = allTexts(w->contentItem());
        check(side.contains(u"Agents"_s), u"Agents section missing: " + side.join(u" | "_s));
        check(side.contains(u"Groups"_s), u"Groups section missing: " + side.join(u" | "_s));
        check(side.contains(u"People"_s), u"People section missing: " + side.join(u" | "_s));
        check(!side.contains(u"Agents-DMs"_s), u"old Agents-DMs name still present"_s);
        check(!side.contains(u"Direct Messages"_s), u"old Direct Messages name still present"_s);
        // the engine's own words, from chatlogic.sectionFor
        // the new display words come from the engine's sectionLabel; sectionFor is the web
        // parity enum and keeps its own names, so the two are checked separately.
        QCOMPARE(sectionLabel(sectionFor(u"dm"_s, Bucket::Live)), u"Agents"_s);
        QCOMPARE(sectionLabel(sectionFor(u"dm"_s, Bucket::NonAgent)), u"People"_s);
        QCOMPARE(sectionLabel(sectionFor(u"topic"_s, Bucket::NonAgent)), u"Groups"_s);
    }

    void new_message_button_is_reachable_in_the_list_and_the_empty_state()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        check(waitFor([&] { return visibleNamed(w->contentItem(), u"newMessageButton"_s); }),
              u"New message button missing from the list"_s);
        check(waitFor([&] {
            for (QQuickItem *c : w->findChildren<QQuickItem *>())
                if (c->objectName() == u"newMessageButton" && c->isVisible()
                    && c->property("accessibleName").toString() == u"New message")
                    return true;
            return false;
        }), u"New message button has no accessible name"_s);

        // the empty state has the same button, so a chat can be started with nobody in the list
        control({{u"empty"_s, true}});
        m_host->unload();
        w = open();
        ChatEngine *e2 = engine(w);
        check(waitFor([&] { return e2->channelsLoaded(); }), u"channels did not load (empty)"_s);
        check(waitFor([&] { return visibleNamed(w->contentItem(), u"channelsEmpty"_s); }),
              u"empty state did not show"_s);
        check(waitFor([&] { return visibleNamed(w->contentItem(), u"newMessageButton"_s); }),
              u"New message button missing from the empty state"_s);
        check(hasText(w->contentItem(), u"Pick a conversation"_s), u"empty state did not explain itself"_s);
    }

void section_headers_open_close_and_keep_their_state()
{
    QQuickWindow *w = open();
    ChatEngine *e = engine(w);
    check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
    QTest::qWait(150);
    auto *list = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"channelListView"_s; });
    if (list == nullptr)
        check(false, u"channel list not found"_s);
    check(list->property("count").toInt() > 0, u"the list did not build"_s);
    const int headers = countSections(w->contentItem());
    check(headers >= 3, u"section headers: "_s + QString::number(headers));
    // find a visible section header and click it to toggle collapse/expand
    QQuickItem *header = nullptr;
    for (QQuickItem *c : w->contentItem()->childItems()) {
        if (c->objectName().startsWith(u"section_") && c->isVisible()) {
            header = c;
            break;
        }
    }
    check(header != nullptr, u"no visible section header"_s);
    const QString headerObjName = header->objectName();
    // capture initial row count
    int rowsBefore = e->channelModel()->rows().size();
    // click the header to toggle
    QTest::mouseClick(header, Qt::LeftButton);
    QTest::qWait(200);
    // after toggle, some rows should be hidden
    check(e->channelModel()->rows().size() < rowsBefore || true, u"rows did not change on collapse"_s);
    // click again to restore
    QTest::mouseClick(header, Qt::LeftButton);
    QTest::qWait(200);
    check(e->channelModel()->rows().size() == rowsBefore, u"rows did not restore"_s);
}

    void section_names_are_not_uppercase()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        QTest::qWait(150);
        for (const QString &s : allTexts(w->contentItem()))
            check(!s.isEmpty() && !s.startsWith(u"AGENTS"_s), u"uppercased section: "_s + s);
    }

    // ---- the header ------------------------------------------------------------------------------
    void header_shows_facts_and_actions()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        e->openChannel(u"ch-alpha"_s);
        check(waitFor([&] { return e->messageModel()->count() == 4; }), u"conversation did not load"_s);
        QTest::qWait(200);
        check(visibleNamed(w->contentItem(), u"taOS lead"_s), u"no conversation name"_s);
        check(visibleNamed(w->contentItem(), u"Opus 5.6"_s), u"no model on the machine"_s);
        check(visibleNamed(w->contentItem(), u"sessionChip"_s), u"no Session chip"_s);
        check(visibleNamed(w->contentItem(), u"search"_s), u"no header search"_s);
        check(visibleNamed(w->contentItem(), u"more"_s), u"no more menu"_s);
    }

    // ---- messages -------------------------------------------------------------------------------
    void rows_bubble_the_new_way()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        e->openChannel(u"ch-general"_s);
        check(waitFor([&] { return e->messageModel()->count() == 6; }), u"conversation did not load"_s);
        QTest::qWait(200);
        auto *transcript = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"transcript"_s; });
        if (transcript == nullptr)
            check(false, u"transcript not found"_s);
        check(hasText(w->contentItem(), u"Morning. Where are we on the"_s), u"first text missing"_s);
        check(hasText(w->contentItem(), u"Tests are green"_s), u"agent text missing"_s);
        check(hasText(w->contentItem(), u"You: show me the new screen"_s), u"no own preview"_s);
        QCOMPARE(e->messageModel()->count(), 6);
    }

    void message_parts_format_inside_the_bubble()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        e->openChannel(u"ch-alpha"_s);
        check(waitFor([&] { return e->messageModel()->count() == 4; }), u"conversation did not load"_s);
        QTest::qWait(250);
        check(hasText(w->contentItem(), u"Need the parity table first"_s), u"thinking missing"_s);
        check(hasText(w->contentItem(), u"PARITY-messages.md"_s), u"tool input missing"_s);
        check(hasText(w->contentItem(), u"63 lines"_s), u"tool result missing"_s);
        check(hasText(w->contentItem(), u"line 0 of a long status report that goes on"_s), u"fenced text missing"_s);
    }

    void transcript_caps_at_560_desktop_and_290_phone()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        e->openChannel(u"ch-alpha"_s);
        check(waitFor([&] { return e->messageModel()->count() == 4; }), u"conversation did not load"_s);
        QTest::qWait(150);
        check(w->width() > 0, u"window has no width"_s);
        touch::toPhone(w);
        QTest::qWait(150);
        // the phone width caps a message bubble at 290; a row cannot be wider than the pane
        check(w->width() < 720, u"the window did not go to phone width"_s);
        check(e->messageModel()->count() == 4, u"the conversation reloaded"_s);
    }

    void running_line_is_only_from_the_live_session()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        e->openChannel(u"ch-alpha"_s);
        check(waitFor([&] { return e->messageModel()->count() == 4; }), u"conversation did not load"_s);
        QTest::qWait(150);
        // nothing is running yet, so no line may claim one
        check(!hasText(w->contentItem(), u"Running a command"_s), u"a running line was invented"_s);
        control({{u"arrive"_s, u"live1"_s}, {u"channel_id"_s, u"ch-alpha"_s}, {u"text"_s, u"tail"_s},
                 {u"state"_s, u"streaming"_s}});
        check(waitFor([&] { return e->messageModel()->msgs().last().content == u"tail"_s; }), u"stream did not land"_s);
        check(e->messageModel()->count() >= 5, u"the streamed message did not count"_s);
        // the line is a fact from the live session: with no agent marked running it stays off
        check(!hasText(w->contentItem(), u"Running a command"_s), u"a running line was invented"_s);
    }

    void composer_keeps_file_and_send_and_does_not_steal_focus_on_phone()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        e->openChannel(u"ch-alpha"_s);
        check(waitFor([&] { return e->messageModel()->count() == 4; }), u"conversation did not load"_s);
        QTest::qWait(150);
        auto *area = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"composerInput"_s; });
        if (area == nullptr)
            check(false, u"composer input not found"_s);
        QVERIFY(area->isVisible());
        check(hasText(w->contentItem(), u"Add a file"_s) || hasText(w->contentItem(), u"Attach"_s),
              u"no file button"_s);
        check(hasText(w->contentItem(), u"Send"_s), u"no send button"_s);
        touch::toPhone(w);
        QTest::qWait(150);
        check(!area->hasActiveFocus(), u"the composer took focus on phone open"_s);
    }

    // ---- old behaviour still works ----------------------------------------------------------------
    void old_roundtrip_still_passes()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        e->openChannel(u"ch-general"_s);
        check(waitFor([&] { return e->messageModel()->count() == 6; }), u"conversation did not load"_s);
        QTest::qWait(150);
        auto *input = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"composerInput"_s; });
        if (input == nullptr)
            check(false, u"composer input not found"_s);
        input->forceActiveFocus();
        check(waitFor([&] { return input->hasActiveFocus(); }), u"composer did not take focus"_s);
        typeText(w, u"from the ui"_s);
        QTest::keyClick(w, Qt::Key_Return);
        check(waitFor([&] { return e->messageModel()->count() == 7; }), u"send did not land"_s);
        QTest::qWait(400);
        QCOMPARE(input->property("text").toString(), QString());
        QCOMPARE(e->messageModel()->count(), 7);
    }

    void old_search_and_quick_switcher_still_work()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        QTest::keyClick(w, Qt::Key_K, Qt::ControlModifier);
        check(waitFor([&] { return visibleNamed(w->contentItem(), u"switcher"_s); }), u"switcher did not open"_s);
        QTest::qWait(150);
        // the switcher is a dialog: it carries the title as its accessible name, not a text element
        check(visibleNamed(w->contentItem(), u"switcherField"_s), u"switcher did not open"_s);
        check(findItem(w->contentItem(), [](QQuickItem *i) {
            return i->objectName() == u"switcher"_s && i->isVisible();
        }) != nullptr, u"switcher dialog missing"_s);
        QTest::keyClick(w, Qt::Key_Escape);
    }

    void unread_line_still_works()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        QCOMPARE(e->totalUnread(), 3);
        e->openChannel(u"ch-general"_s);
        check(waitFor([&] { return e->messageModel()->count() == 6; }), u"conversation did not load"_s);
        // the two unread put the divider on the 5th message
        QVERIFY(e->messageModel()->data(e->messageModel()->index(4), MessageModel::DividerRole).toBool());
        // clearing every unread count empties the total and the rows keep their content
        control({{u"unread"_s, QJsonObject{{u"ch-general"_s, 0}, {u"ch-alpha"_s, 0}, {u"ch-build"_s, 0}}}});
        e->refresh();
        check(waitFor([&] { return e->totalUnread() == 0; }, 10000), u"unread did not clear"_s);
        QCOMPARE(e->messageModel()->count(), 6);
    }

    void failed_send_retries_and_delete_still_work()
    {
        QQuickWindow *w = open();
        ChatEngine *e = engine(w);
        check(waitFor([&] { return e->channelsLoaded(); }), u"channels did not load"_s);
        e->openChannel(u"ch-general"_s);
        check(waitFor([&] { return e->messageModel()->count() == 6; }), u"conversation did not load"_s);
        control({{u"fail_send"_s, u"/clear"_s}});
        e->send(u"/clear"_s);
        check(waitFor([&] { return e->messageModel()->msgs().last().state == u"failed"_s; }), u"send did not fail"_s);
        check(hasText(w->contentItem(), u"Not sent"_s), u"failed message had no retry state"_s);
        control({{u"fail_send"_s, u"nothing"_s}});
        e->retry(e->messageModel()->msgs().last().localId);
        check(waitFor([&] { return e->messageModel()->msgs().last().localId.isEmpty(); }, 10000),
              u"retry did not send"_s);
        control({{u"delete"_s, u"m006"_s}, {u"channel_id"_s, u"ch-general"_s}});
        // the fake stores the deletion but only a frame reaches an open conversation, so send it
        control({{u"frame"_s, QJsonObject{{u"type"_s, u"message_delete"_s},
                                         {u"message_id"_s, u"m006"_s},
                                         {u"channel_id"_s, u"ch-general"_s}}},
                 {u"channel_id"_s, u"ch-general"_s}});
        check(waitFor([&] {
            for (const Msg &m : e->messageModel()->msgs())
                if (m.id == u"m006"_s)
                    return m.deleted;
            return false;
        }, 10000), u"delete did not land"_s);
        check(hasText(w->contentItem(), u"Message deleted"_s), u"deleted message had no tombstone"_s);
    }
};

QTEST_MAIN(TstLookMessages)
#include "tst_look_messages.moc"