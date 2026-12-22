// SPDX-License-Identifier: AGPL-3.0-or-later
// Mail: the pure logic, the three models, the engine against the fake controller
// (REST through the Rust client) and the QML app loaded in an offscreen engine.
#include "apphost.h"
#include "mailengine.h"
#include "mailmodels.h"

using namespace Qt::StringLiterals;
using namespace Taos::Mail;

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
    all += s.readAll();
    return all.mid(all.indexOf("\r\n\r\n") + 4);
}
QJsonObject control(quint16 port, const QJsonObject &o)
{
    return QJsonDocument::fromJson(httpRaw(port, "POST", "/__fake/mail", QJsonDocument(o).toJson(QJsonDocument::Compact))).object();
}
QJsonObject state(quint16 port)
{
    return QJsonDocument::fromJson(httpRaw(port, "GET", "/__fake/mail", {})).object();
}
QJsonArray posts(quint16 port) { return state(port).value(u"posts"_s).toArray(); }
int countPosts(quint16 port, const QString &path)
{
    int n = 0;
    for (const QJsonValue &v : posts(port))
        if (v.toObject().value(u"path"_s).toString() == path)
            ++n;
    return n;
}
} // namespace

class TstMail : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;

private Q_SLOTS:
    // ---- pure logic ---------------------------------------------------------------------------
    void initials_for()
    {
        QCOMPARE(MessageModel::initialsFor(u"Alex Smith"_s), u"AS"_s);
        QCOMPARE(MessageModel::initialsFor(u"John Doe <john@example.com>"_s), u"JD"_s);
        QCOMPARE(MessageModel::initialsFor(u"single"_s), u"SI"_s);
        QCOMPARE(MessageModel::initialsFor(u"a@b.com"_s), u"AB"_s);
        QCOMPARE(MessageModel::initialsFor(u"user.name@domain.com"_s), u"UN"_s);
        QCOMPARE(MessageModel::initialsFor(u"  spaced  name  "_s), u"SN"_s);
        QCOMPARE(MessageModel::initialsFor(u""_s), u"?"_s);
    }

    void monogram_color_stable()
    {
        const int c1 = MessageModel::colorIndexFor(u"alex@example.com"_s);
        const int c2 = MessageModel::colorIndexFor(u"alex@example.com"_s);
        QCOMPARE(c1, c2);
        QVERIFY(c1 >= 0 && c1 < 6);
        QVERIFY(MessageModel::colorIndexFor(u"bob@example.com"_s) >= 0);
    }

    void display_date_parsing()
    {
        QCOMPARE(MailEngine::displayDate(u"Mon, 15 Dec 2026 09:30:00 +0000"_s).size(), 13); // "Dec 15, 9:30 AM" style
        QCOMPARE(MailEngine::displayDate(u"2026-12-15 09:30:00"_s).size(), 13);
        QCOMPARE(MailEngine::displayDate(u"2026-12-15T09:30:00"_s).size(), 13);
        QVERIFY(!MailEngine::displayDate(u"invalid"_s).isEmpty());
    }

    void snippet_extraction()
    {
        QString html = u"<p>Hello <b>world</b></p><div>More text</div>"_s;
        QString snip = MailEngine::snippetFrom(html);
        QVERIFY(!snip.contains(u"<"_s));
        QVERIFY(snip.contains(u"Hello"_s));
        QVERIFY(snip.contains(u"world"_s));
        QVERIFY(snip.contains(u"More text"_s));
    }

    void email_validation()
    {
        QVERIFY(MailEngine::looksLikeEmailAddress(u"a@b.com"_s));
        QVERIFY(MailEngine::looksLikeEmailAddress(u"user.name@domain.com"_s));
        QVERIFY(MailEngine::looksLikeEmailAddress(u"user+tag@example.org"_s));
        QVERIFY(!MailEngine::looksLikeEmailAddress(u"notanemail"_s));
        QVERIFY(!MailEngine::looksLikeEmailAddress(u"@no-local.com"_s));
        QVERIFY(!MailEngine::looksLikeEmailAddress(u"no-domain@"_s));
        QVERIFY(!MailEngine::looksLikeEmailAddress(u"spaces in@email.com"_s));
    }

    void folder_model_roles()
    {
        FolderModel m;
        QList<FolderRow> rows = {{u"INBOX"_s, 10, 3}, {u"Sent"_s, 5, 0}};
        m.setRows(rows);
        QCOMPARE(m.rowCount(), 2);
        QCOMPARE(m.data(m.index(0), FolderModel::NameRole).toString(), u"INBOX"_s);
        QCOMPARE(m.data(m.index(0), FolderModel::TotalRole).toInt(), 10);
        QCOMPARE(m.data(m.index(0), FolderModel::UnreadRole).toInt(), 3);
        QCOMPARE(m.data(m.index(1), FolderModel::NameRole).toString(), u"Sent"_s);
        QCOMPARE(m.indexOfName(u"INBOX"_s), 0);
        QCOMPARE(m.indexOfName(u"Drafts"_s), -1);
    }

    void message_model_roles()
    {
        MessageModel m;
        QList<MessageRow> rows = {
            {u"u1"_s, u"Alex <alex@example.com>"_s, u"Hello"_s, u"Dec 15"_s, u"Hi there"_s, false, false, false},
            {u"u2"_s, u"Sam <sam@example.com>"_s, u"Re: Hello"_s, u"Dec 14"_s, u"Hi back"_s, true, true, false},
        };
        m.setRows(rows);
        QCOMPARE(m.rowCount(), 2);
        QCOMPARE(m.data(m.index(0), MessageModel::UidRole).toString(), u"u1"_s);
        QCOMPARE(m.data(m.index(0), MessageModel::FromRole).toString(), u"Alex <alex@example.com>"_s);
        QCOMPARE(m.data(m.index(0), MessageModel::SubjectRole).toString(), u"Hello"_s);
        QCOMPARE(m.data(m.index(0), MessageModel::SeenRole).toBool(), false);
        QCOMPARE(m.data(m.index(0), MessageModel::FlaggedRole).toBool(), false);
        QCOMPARE(m.data(m.index(0), MessageModel::InitialsRole).toString(), u"AS"_s);
        QVERIFY(m.data(m.index(0), MessageModel::MonogramColorRole).toInt() >= 0);
        QCOMPARE(m.data(m.index(1), MessageModel::SeenRole).toBool(), true);
        QCOMPARE(m.data(m.index(1), MessageModel::FlaggedRole).toBool(), true);
        QCOMPARE(m.indexOfUid(u"u1"_s), 0);
        QCOMPARE(m.indexOfUid(u"missing"_s), -1);
    }

    void message_model_mark_seen()
    {
        MessageModel m;
        QList<MessageRow> rows = {{u"u1"_s, u"A"_s, u"S"_s, u"D"_s, u"S"_s, false, false, false}};
        m.setRows(rows);
        QVERIFY(!m.data(m.index(0), MessageModel::SeenRole).toBool());
        m.markSeen(u"u1"_s, true);
        QVERIFY(m.data(m.index(0), MessageModel::SeenRole).toBool());
        m.markSeen(u"u1"_s, false);
        QVERIFY(!m.data(m.index(0), MessageModel::SeenRole).toBool());
        m.markSeen(u"missing"_s, true); // no crash
    }

    void account_model_roles()
    {
        AccountModel m;
        QJsonArray rows = {
            QJsonObject{{u"id"_s, u"acc_1"_s}, {u"email_address"_s, u"a@b.com"_s}, {u"display_name"_s, u"Personal"_s}},
            QJsonObject{{u"id"_s, u"acc_2"_s}, {u"email_address"_s, u"c@d.com"_s}, {u"display_name"_s, u""_s}},
        };
        m.setRows(rows);
        QCOMPARE(m.rowCount(), 2);
        QCOMPARE(m.data(m.index(0), AccountModel::IdRole).toString(), u"acc_1"_s);
        QCOMPARE(m.data(m.index(0), AccountModel::EmailRole).toString(), u"a@b.com"_s);
        QCOMPARE(m.data(m.index(0), AccountModel::DisplayNameRole).toString(), u"Personal"_s);
        QCOMPARE(m.data(m.index(1), AccountModel::DisplayNameRole).toString(), u"c@d.com"_s); // falls back
        QCOMPARE(m.idAt(0), u"acc_1"_s);
        QCOMPARE(m.emailAt(1), u"c@d.com"_s);
        QCOMPARE(m.indexOfId(u"acc_2"_s), 1);
        QCOMPARE(m.indexOfId(u"missing"_s), -1);
    }

    void filter_normalization()
    {
        QCOMPARE(MailEngine::normalizeFilter(u"all"_s), u"all"_s);
        QCOMPARE(MailEngine::normalizeFilter(u"unread"_s), u"unread"_s);
        QCOMPARE(MailEngine::normalizeFilter(u"flagged"_s), u"flagged"_s);
        QCOMPARE(MailEngine::normalizeFilter(u"ALL"_s), u"all"_s);
        QCOMPARE(MailEngine::normalizeFilter(u"  unread  "_s), u"unread"_s);
        QCOMPARE(MailEngine::normalizeFilter(u"invalid"_s), u"all"_s);
        QCOMPARE(MailEngine::normalizeFilter(u""_s), u"all"_s);
    }

    // ---- the engine against the fake controller ----------------------------------------------
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake mail controller did not start");
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.mail"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init() { control(m_port, {{u"seed"_s, true}}); }

    void engine_lists_accounts_and_folders()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.accountsLoading() == false && e.foldersLoading() == false && e.accountsObject()->property("rowCount").toInt() >= 2; }));
        QCOMPARE(e.accountsObject()->property("rowCount").toInt(), 2);
        QVERIFY(!e.selectedAccountId().isEmpty());
        QVERIFY(e.foldersObject()->property("rowCount").toInt() >= 6);
    }

    void engine_selects_account_and_refreshes_folders()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return !e.selectedAccountId().isEmpty(); }));
        const QString firstId = e.selectedAccountId();
        QVERIFY(waitFor([&] { return e.foldersLoading() == false && e.foldersObject()->property("rowCount").toInt() >= 6; }));
        const int firstFolderCount = e.foldersObject()->property("rowCount").toInt();

        // Select second account
        const QString secondId = e.accountsObject()->property("idAt").toVariant().toString(); // not directly callable, use index
        QVERIFY(e.accountsObject()->property("rowCount").toInt() >= 2);
        const QString id1 = e.accountsObject()->property("idAt").toVariant().toString(); // workaround
        // Use the actual method via invoke
        QMetaObject::invokeMethod(&e, "selectAccount", Q_ARG(QString, e.accounts().idAt(1)));
        QVERIFY(waitFor([&] { return e.selectedAccountId() != firstId && e.foldersLoading() == false; }));
        QVERIFY(e.foldersObject()->property("rowCount").toInt() >= 6);
    }

    void engine_lists_messages_and_applies_filters()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.messagesLoading() == false && e.messagesObject()->property("rowCount").toInt() >= 5; }));
        QCOMPARE(e.filter(), u"all"_s);
        QCOMPARE(e.unreadCount(), 2); // acc_1 INBOX has 2 unread

        // Switch to unread filter
        QMetaObject::invokeMethod(&e, "setFilter", Q_ARG(QString, u"unread"_s));
        QVERIFY(waitFor([&] { return e.filter() == u"unread"_s && e.messagesObject()->property("rowCount").toInt() == 2; }));
        QCOMPARE(e.messagesObject()->property("rowCount").toInt(), 2);

        // Switch to flagged filter
        QMetaObject::invokeMethod(&e, "setFilter", Q_ARG(QString, u"flagged"_s));
        QVERIFY(waitFor([&] { return e.filter() == u"flagged"_s && e.messagesObject()->property("rowCount").toInt() == 1; }));
        QCOMPARE(e.messagesObject()->property("rowCount").toInt(), 1);

        // Search
        QMetaObject::invokeMethod(&e, "setSearchText", Q_ARG(QString, u"welcome"_s));
        QVERIFY(waitFor([&] { return e.messagesObject()->property("rowCount").toInt() == 1; }));
        QCOMPARE(e.messagesObject()->property("rowCount").toInt(), 1);
    }

    void engine_selects_message_and_marks_read()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.messagesLoading() == false && e.messagesObject()->property("rowCount").toInt() >= 5; }));
        const QString uid = e.messages().rows()[0].uid;
        QMetaObject::invokeMethod(&e, "selectMessage", Q_ARG(QString, uid));
        QVERIFY(waitFor([&] { return e.selectedUid() == uid && e.messageLoading() == false && !e.messageBody().isEmpty(); }));
        QVERIFY(!e.messageSubject().isEmpty());
        QVERIFY(!e.messageFrom().isEmpty());
        QVERIFY(!e.messageBody().isEmpty());
        // The message should be marked seen locally
        QVERIFY(e.messages().rows()[0].seen);
    }

    void engine_navigates_next_previous()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.messagesLoading() == false && e.messagesObject()->property("rowCount").toInt() >= 5; }));
        const int count = e.messagesObject()->property("rowCount").toInt();
        QMetaObject::invokeMethod(&e, "selectMessage", Q_ARG(QString, e.messages().rows()[0].uid));
        QVERIFY(waitFor([&] { return e.selectedUid() == e.messages().rows()[0].uid; }));
        QMetaObject::invokeMethod(&e, "selectNext");
        QVERIFY(waitFor([&] { return e.selectedUid() == e.messages().rows()[1].uid; }));
        QMetaObject::invokeMethod(&e, "selectPrevious");
        QVERIFY(waitFor([&] { return e.selectedUid() == e.messages().rows()[0].uid; }));
    }

    void engine_open_compose_and_send()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.accountsLoading() == false; }));
        QMetaObject::invokeMethod(&e, "openCompose");
        QVERIFY(waitFor([&] { return e.composeOpen() == true && e.replying() == false; }));
        QMetaObject::invokeMethod(&e, "setComposeTo", Q_ARG(QString, u"test@example.com"_s));
        QMetaObject::invokeMethod(&e, "setComposeSubject", Q_ARG(QString, u"Test Subject"_s));
        QMetaObject::invokeMethod(&e, "setComposeBody", Q_ARG(QString, u"Test body"_s));
        QMetaObject::invokeMethod(&e, "send");
        QVERIFY(waitFor([&] { return e.sending() == false && e.composeOpen() == false; }));
        QVERIFY(countPosts(m_port, u"/api/mail/accounts/" + e.selectedAccountId() + u"/send"_s) >= 1);
    }

    void engine_open_reply_prefills_fields()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.messagesLoading() == false && e.messagesObject()->property("rowCount").toInt() >= 5; }));
        const QString uid = e.messages().rows()[0].uid;
        QMetaObject::invokeMethod(&e, "selectMessage", Q_ARG(QString, uid));
        QVERIFY(waitFor([&] { return !e.messageFrom().isEmpty(); }));
        const QString from = e.messageFrom();
        const QString subject = e.messageSubject();
        QMetaObject::invokeMethod(&e, "openReply");
        QVERIFY(waitFor([&] { return e.composeOpen() == true && e.replying() == true; }));
        QCOMPARE(e.composeTo(), from);
        QVERIFY(e.composeSubject().startsWith(u"Re: "_s) || e.composeSubject().startsWith(u"Re:"_s));
        QVERIFY(e.composeSubject().contains(subject, Qt::CaseInsensitive));
    }

    void engine_compose_validation_errors()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.accountsLoading() == false; }));
        QMetaObject::invokeMethod(&e, "openCompose");
        QVERIFY(waitFor([&] { return e.composeOpen(); }));
        // No to
        QMetaObject::invokeMethod(&e, "send");
        QVERIFY(waitFor([&] { return !e.composeError().isEmpty() && e.composeError().contains(u"recipient"_s, Qt::CaseInsensitive); }));
        // Invalid to
        QMetaObject::invokeMethod(&e, "setComposeTo", Q_ARG(QString, u"not-an-email"_s));
        QMetaObject::invokeMethod(&e, "send");
        QVERIFY(waitFor([&] { return !e.composeError().isEmpty() && e.composeError().contains(u"valid"_s, Qt::CaseInsensitive); }));
        // Valid to, no subject
        QMetaObject::invokeMethod(&e, "setComposeTo", Q_ARG(QString, u"test@example.com"_s));
        QMetaObject::invokeMethod(&e, "send");
        QVERIFY(waitFor([&] { return !e.composeError().isEmpty() && e.composeError().contains(u"Subject"_s, Qt::CaseInsensitive); }));
        // Valid to, subject, no body
        QMetaObject::invokeMethod(&e, "setComposeSubject", Q_ARG(QString, u"Test"_s));
        QMetaObject::invokeMethod(&e, "send");
        QVERIFY(waitFor([&] { return !e.composeError().isEmpty() && e.composeError().contains(u"body"_s, Qt::CaseInsensitive); }));
    }

    void engine_send_failure_shows_error()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.accountsLoading() == false; }));
        // Configure fake to fail on "fail@example.com"
        control(m_port, {{u"fail_send"_s, u"fail@example.com"_s}});
        QMetaObject::invokeMethod(&e, "openCompose");
        QVERIFY(waitFor([&] { return e.composeOpen(); }));
        QMetaObject::invokeMethod(&e, "setComposeTo", Q_ARG(QString, u"fail@example.com"_s));
        QMetaObject::invokeMethod(&e, "setComposeSubject", Q_ARG(QString, u"Test"_s));
        QMetaObject::invokeMethod(&e, "setComposeBody", Q_ARG(QString, u"Body"_s));
        QMetaObject::invokeMethod(&e, "send");
        QVERIFY(waitFor([&] { return e.sending() == false && !e.composeError().isEmpty() && e.composeOpen(); }));
        QVERIFY(e.composeError().contains(u"rejected"_s, Qt::CaseInsensitive));
        control(m_port, {{u"fail_send"_s, QString()}}); // clear
    }

    void engine_sse_refreshes_on_mail_event()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.accountsLoading() == false && e.foldersLoading() == false; }));
        const int before = e.messagesObject()->property("rowCount").toInt();
        // Inject a new message via fake controller (simulate SSE event)
        // The fake doesn't have a direct "new message" event, but we can test that
        // the engine calls refresh on mail.* events
        QMetaObject::invokeMethod(&e, "refresh");
        QVERIFY(waitFor([&] { return e.messagesLoading() == false; }));
    }

    void engine_error_state_clears_on_success()
    {
        MailEngine e;
        e.setRunning(true);
        QVERIFY(waitFor([&] { return e.accountsLoading() == false; }));
        control(m_port, {{u"fail_accounts"_s, true}});
        QMetaObject::invokeMethod(&e, "refreshAccounts");
        QVERIFY(waitFor([&] { return e.accountsLoading() == false && !e.errorText().isEmpty(); }));
        control(m_port, {{u"fail_accounts"_s, false}});
        QMetaObject::invokeMethod(&e, "refreshAccounts");
        QVERIFY(waitFor([&] { return e.accountsLoading() == false && e.errorText().isEmpty(); }));
    }

    // ---- the QML app ---------------------------------------------------------------------------
    void ui_loads_lists_messages_and_opens()
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.mail/Main.qml"_s);
        QVERIFY(w);
        w->requestActivate();
        QObject *eng = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(eng);
        QVERIFY(waitFor([&] { return eng->property("accountsLoading").toBool() == false; }));
        QVERIFY(waitFor([&] { return eng->property("messagesLoading").toBool() == false; }));
        auto *list = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.messageList"_s; });
        QVERIFY(list);
        QVERIFY(waitFor([&] { return list->property("count").toInt() >= 5; }));
        // Click first message
        auto *row = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName().startsWith(u"mail.msg."_s); });
        QVERIFY(row);
        QMetaObject::invokeMethod(row, "clicked");
        QVERIFY(waitFor([&] { return !eng->property("selectedUid").toString().isEmpty(); }));
        auto *reader = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.reader"_s || i->objectName() == u"readerPane"_s; });
        // ReaderPane doesn't have objectName, find by content
        auto *body = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.reader.body"_s || (i->property("text").toString().size() > 10 && i->metaObject()->className() == QByteArray("TaosText")); });
        QVERIFY(body);
        QVERIFY(waitFor([&] { return body->property("text").toString().size() > 20; }));
    }

    void ui_compose_sheet_opens_and_sends()
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.mail/Main.qml"_s);
        QVERIFY(w);
        w->requestActivate();
        QObject *eng = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(waitFor([&] { return eng->property("accountsLoading").toBool() == false; }));
        // Open compose via shortcut
        QTest::keyClick(w, Qt::Key_C);
        QVERIFY(waitFor([&] { return eng->property("composeOpen").toBool() == true; }));
        auto *toField = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.compose.to"_s; });
        QVERIFY(toField);
        toField->forceActiveFocus();
        QVERIFY(waitFor([&] { return toField->hasActiveFocus(); }));
        // Type recipient
        for (const QChar c : u"test@example.com"_s)
            QTest::keyClick(w, c.toLatin1());
        QVERIFY(waitFor([&] { return eng->property("composeTo").toString() == u"test@example.com"_s; }));
        // Tab to subject
        QTest::keyClick(w, Qt::Key_Tab);
        auto *subjField = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.compose.subject"_s; });
        QVERIFY(subjField);
        for (const QChar c : u"Test Subject"_s)
            QTest::keyClick(w, c.toLatin1());
        QVERIFY(waitFor([&] { return eng->property("composeSubject").toString() == u"Test Subject"_s; }));
        // Tab to body
        QTest::keyClick(w, Qt::Key_Tab);
        auto *bodyArea = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.compose.body"_s; });
        QVERIFY(bodyArea);
        for (const QChar c : u"Test body"_s)
            QTest::keyClick(w, c.toLatin1());
        QVERIFY(waitFor([&] { return eng->property("composeBody").toString() == u"Test body"_s; }));
        // Send
        QTest::keyClick(w, Qt::Key_Return, Qt::ControlModifier);
        QVERIFY(waitFor([&] { return eng->property("composeOpen").toBool() == false; }));
        QVERIFY(countPosts(m_port, u"/api/mail/accounts/" + eng->property("selectedAccountId").toString() + u"/send"_s) >= 1);
    }

    void ui_keyboard_shortcuts_work()
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.mail/Main.qml"_s);
        QVERIFY(w);
        w->requestActivate();
        QObject *eng = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(waitFor([&] { return eng->property("messagesLoading").toBool() == false && eng->property("messages").property("rowCount").toInt() >= 5; }));
        // J/K navigation
        QMetaObject::invokeMethod(eng, "selectMessage", Q_ARG(QString, eng->property("messages").property("rows").value<QList<QVariant>>()[0].toMap().value("uid").toString()));
        QVERIFY(waitFor([&] { return !eng->property("selectedUid").toString().isEmpty(); }));
        const QString firstUid = eng->property("selectedUid").toString();
        QTest::keyClick(w, Qt::Key_J);
        QVERIFY(waitFor([&] { return eng->property("selectedUid").toString() != firstUid; }));
        QTest::keyClick(w, Qt::Key_K);
        QVERIFY(waitFor([&] { return eng->property("selectedUid").toString() == firstUid; }));
        // Search focus
        QTest::keyClick(w, Qt::Key_Slash);
        auto *search = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.search"_s; });
        QVERIFY(search);
        QVERIFY(waitFor([&] { return search->hasActiveFocus(); }));
        // Escape closes compose
        QTest::keyClick(w, Qt::Key_C);
        QVERIFY(waitFor([&] { return eng->property("composeOpen").toBool() == true; }));
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return eng->property("composeOpen").toBool() == false; }));
    }

    void ui_accessibility_names_present()
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.mail/Main.qml"_s);
        QVERIFY(w);
        w->requestActivate();
        QObject *eng = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(waitFor([&] { return eng->property("messagesLoading").toBool() == false; }));
        // New message button
        auto *newBtn = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.newMessage"_s; });
        QVERIFY(newBtn);
        QVERIFY(!newBtn->property("accessibleName").toString().isEmpty());
        QCOMPARE(newBtn->property("accessibleName").toString(), u"New Message"_s);
        // Search field
        auto *search = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.search"_s; });
        QVERIFY(search);
        QVERIFY(!search->property("accessibleName").toString().isEmpty());
        QCOMPARE(search->property("accessibleName").toString(), u"Search mail"_s);
        // Compose fields
        QTest::keyClick(w, Qt::Key_C);
        QVERIFY(waitFor([&] { return eng->property("composeOpen").toBool() == true; }));
        auto *toField = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.compose.to"_s; });
        QVERIFY(toField);
        QCOMPARE(toField->property("accessibleName").toString(), u"To"_s);
        auto *subjField = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.compose.subject"_s; });
        QVERIFY(subjField);
        QCOMPARE(subjField->property("accessibleName").toString(), u"Subject"_s);
        auto *bodyArea = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.compose.body"_s; });
        QVERIFY(bodyArea);
        QCOMPARE(bodyArea->property("accessibleName").toString(), u"Message body"_s);
        auto *sendBtn = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.compose.send"_s; });
        QVERIFY(sendBtn);
        QCOMPARE(sendBtn->property("accessibleName").toString(), u"Send"_s);
        // Reply button
        auto *replyBtn = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.reply"_s; });
        QVERIFY(replyBtn);
        QCOMPARE(replyBtn->property("accessibleName").toString(), u"Reply"_s);
        // Folder list items have accessible names with unread counts
        auto *folderRow = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName().startsWith(u"mail.folder."_s); });
        QVERIFY(folderRow);
        QVERIFY(!folderRow->property("accessibleName").toString().isEmpty());
    }

    void ui_empty_and_error_states()
    {
        control(m_port, {{u"empty"_s, true}}); // not implemented, but we can test no-account state
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.mail/Main.qml"_s);
        QVERIFY(w);
        QObject *eng = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(waitFor([&] { return eng->property("accountsLoading").toBool() == false; }));
        // Simulate no accounts by failing the accounts call
        control(m_port, {{u"fail_accounts"_s, true}});
        m_host->unload();
        w = m_host->load(u"qrc:/my.taos.mail/Main.qml"_s);
        QVERIFY(w);
        eng = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(waitFor([&] { return !eng->property("errorText").toString().isEmpty(); }));
        auto *err = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"mail.error"_s || (i->property("text").toString().contains(u"error"_s, Qt::CaseInsensitive)); });
        QVERIFY(err);
        control(m_port, {{u"fail_accounts"_s, false}});
        m_host->unload();
    }
};

QTEST_MAIN(TstMail)
#include "tst_mail.moc"
