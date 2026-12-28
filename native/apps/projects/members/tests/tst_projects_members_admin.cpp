// SPDX-License-Identifier: AGPL-3.0-or-later
// The Members tab admin: the lead moves and clears, a rename goes out by the agent's canonical id (a member
// id may be a legacy handle), canvas rights roll back when the controller refuses, people have no
// agent-only controls, and on a phone the details open as a page with Back. Loaded against the standalone
// fake (tests/fake_members_admin.py) which owns exactly these routes.
//
// The build defines QT_NO_CAST_FROM_ASCII, so object names and property names are const char* and every
// QString is built explicitly (u"..."_s or QString::fromUtf8).
#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQuickItem>
#include <QQuickWindow>
#include <QQuickView>
#include <QTcpSocket>
#include <QTemporaryDir>
#include <QQmlComponent>
#include <QQuickItem>
#include <QQmlEngine>
#include <functional>
#include <QtTest>
#include <string>

#include "apphost.h"

using namespace Qt::StringLiterals;

namespace {

QByteArray httpRaw(quint16 port, const QString &method, const QString &path, const QByteArray &body)
{
    QTcpSocket s;
    s.connectToHost(QStringLiteral("127.0.0.1"), port);
    if (!s.waitForConnected(3000))
        return {};
    QByteArray head;
    head += method.toUtf8();
    head += " ";
    head += path.toUtf8();
    head += " HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Length: ";
    head += QByteArray::number(body.size());
    head += "\r\n\r\n";
    s.write(head + body);
    s.waitForBytesWritten(3000);
    QByteArray all;
    while (s.waitForReadyRead(3000))
        all += s.readAll();
    all += s.readAll();
    return all.mid(all.indexOf("\r\n\r\n") + 4);
}

QJsonObject control(quint16 port, const QJsonObject &o)
{
    return QJsonDocument::fromJson(httpRaw(port, QStringLiteral("POST"), QStringLiteral("/__fake/projects"),
                                         QJsonDocument(o).toJson(QJsonDocument::Compact))).object();
}

QJsonObject fakeState(quint16 port)
{
    return QJsonDocument::fromJson(httpRaw(port, QStringLiteral("GET"), QStringLiteral("/__fake/projects"), QByteArray())).object();
}

QJsonArray reqs(quint16 port) { return fakeState(port).value(u"admin_reqs"_s).toArray(); }

bool sent(quint16 port, const char *method, const char *path)
{
    for (const QJsonValue &v : reqs(port)) {
        const QJsonObject o = v.toObject();
        if (o.value(u"method"_s).toString() == QString::fromLatin1(method)
            && o.value(u"path"_s).toString() == QString::fromLatin1(path))
            return true;
    }
    return false;
}

QString lastLead(quint16 port) { return fakeState(port).value(u"lead"_s).toString(); }

// A stable pointer to a message's bytes for the duration of the QVERIFY2 call.
const char *cs(const QString &s)
{
    static thread_local std::string buf;
    buf = s.toUtf8().toStdString();
    return buf.c_str();
}



QQuickItem *shown(QQuickWindow *w, const char *name)
{
    return findItem(w->contentItem(), [name](QQuickItem *i) {
        return i->objectName() == QLatin1String(name) && i->isVisible() && i->width() > 0 && i->height() > 0;
    });
}

QQuickItem *withText(QQuickWindow *w, const QString &text)
{
    return findItem(w->contentItem(), [&text](QQuickItem *i) {
        return i->isVisible() && i->width() > 0 && i->height() > 0 && i->property("text").toString().contains(text);
    });
}

bool poll(const std::function<bool()> &cond, int ms = 8000)
{
    const QDateTime deadline = QDateTime::currentDateTime().addMSecs(ms);
    while (QDateTime::currentDateTime() < deadline) {
        QCoreApplication::processEvents();
        if (cond())
            return true;
        QTest::qWait(20);
    }
    return cond();
}

// An engine of the Members page: the app's pages are not QObject children of the window.
QObject *objNamed(QQuickWindow *w, const char *name)
{
    QQuickItem *page = findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"membersTab"_s; });
    return page ? page->findChild<QObject *>(name, Qt::FindChildrenRecursively) : nullptr;
}

// The item once it is shown, enabled and has stopped moving.
QQuickItem *steady(QQuickWindow *w, const char *name)
{
    QQuickItem *item = nullptr;
    QPoint last(-1, -1);
    poll([&] {
        item = shown(w, name);
        if (!item || !item->isEnabled())
            return false;
        const QPoint now = item->mapToScene(QPointF(item->width() / 2, item->height() / 2)).toPoint();
        const bool still = now == last;
        last = now;
        QTest::qWait(40);
        return still;
    });
    const QPoint now = item ? item->mapToScene(QPointF(item->width() / 2, item->height() / 2)).toPoint() : QPoint(-1, -1);
    return (item && item->isEnabled() && now == last) ? item : nullptr;
}

QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
void clickItem(QQuickWindow *w, QQuickItem *i) { QTest::mouseClick(w, Qt::LeftButton, {}, centre(i)); }

} // namespace

class TstProjectsMembersAdmin : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    // The real app, signed in, on its Members tab.
    QQuickWindow *openMembersTab(int w, int h)
    {
        QQuickWindow *win = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!win)
            return nullptr;
        win->resize(w, h);
        win->requestActivate();
        QObject *board = win->findChild<QObject *>(u"engine"_s);
        if (!board || !poll([&] { return board->property("state").toString() == u"ready"_s && board->property("readyCount").toInt() > 0; }, 20000))
            return nullptr;
        QObject *tabs = win->findChild<QObject *>(u"tabRegistry"_s);
        if (!tabs || !poll([&] { return tabs->property("ids").toStringList().contains(u"members"_s); }))
            return nullptr;
        QMetaObject::invokeMethod(tabs, "pick", Q_ARG(QVariant, u"members"_s));
        if (!poll([&] { return shown(win, "membersTab") != nullptr && objNamed(win, "membersAdmin") != nullptr; }))
            return nullptr;
        QObject *admin = objNamed(win, "membersAdmin");
        if (!poll([&] { return admin->property("state").toString() == u"ready"_s; }, 15000)) {
            qWarning() << "members not ready:" << admin->property("state").toString() << admin->property("errorText").toString();
            return nullptr;
        }
        return win;
    }

    // Text of the named item on screen; empty when it is not there.
    static QString text(QQuickWindow *w, const char *name)
    {
        QQuickItem *i = shown(w, name);
        return i ? i->property("text").toString() : QString();
    }
    static bool checked(QQuickWindow *w, const char *name)
    {
        QQuickItem *i = shown(w, name);
        return i && i->property("checked").toBool();
    }
    // The body of the last PATCH to a path ending so.
    QJsonObject lastBody(const QString &path)
    {
        QJsonObject out;
        for (const QJsonValue &v : reqs(m_port))
            if (v.toObject().value(u"path"_s).toString().endsWith(path))
                out = v.toObject().value(u"body"_s).toObject();
        return out;
    }
    void refuse(const QString &what) { control(m_port, {{u"members_admin"_s, QJsonObject{{what, true}}}}); }
    QQuickWindow *details(const char *row, int width = 1280, int height = 820)
    {
        QQuickWindow *w = openMembersTab(width, height);
        if (!w)
            return nullptr;
        QQuickItem *item = steady(w, row);
        if (!item)
            return nullptr;
        clickItem(w, item);
        return poll([&] { return shown(w, "memberDetails") != nullptr; }) ? w : nullptr;
    }

    QObject *admin(QQuickWindow *w) { return objNamed(w, "membersAdmin"); }

    QStringList memberIds(QQuickWindow *w)
    {
        QStringList ids;
        for (const QVariant &v : admin(w)->property("members").toList())
            ids << v.toMap().value(u"id"_s).toString();
        return ids;
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY2(m_cache.isValid(), "no temporary folder for the app's cache");
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8().constData());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "the members admin fake did not start");
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        control(m_port, {{u"seed"_s, true}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s, u"*.ini"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
    }
    void cleanup() { m_host->unload(); }

    // The lead moves and clears, and the page reads back what the controller holds.
    void the_lead_moves_and_clears()
    {
        QQuickWindow *w = openMembersTab(1280, 820);
        QVERIFY2(w, "the Members tab did not open");
        QVERIFY(poll([&] { return memberIds(w).contains(QStringLiteral("ag-7f3a21")); }));
        // ag-7f3a21 starts as the lead, so clear it first.
        QQuickItem *clear = steady(w, "clearlead-ag-7f3a21");
        QVERIFY2(clear, "the clear-lead control for the current lead was not shown");
        clickItem(w, clear);
        QVERIFY2(poll([&] { return lastLead(m_port).isEmpty(); }), cs(u"lead did not clear: "_s + lastLead(m_port)));
        QVERIFY(sent(m_port, "PATCH", "/api/projects/prj-taos/lead"));

        // Then set a different member as lead and read it back from the controller.
        QQuickItem *lead = steady(w, "lead-hognek");
        QVERIFY2(lead, "the set-lead control for hognek was not shown");
        clickItem(w, lead);
        QVERIFY2(poll([&] { return lastLead(m_port) == QStringLiteral("hognek"); }), cs(u"lead did not move: "_s + lastLead(m_port)));
        QCOMPARE(lastLead(m_port), QStringLiteral("hognek"));
        QVERIFY(poll([&] { return shown(w, "member-pick-hognek") != nullptr; }));
    }

    // A rename goes out by the canonical id, not the member id/handle, and the new name reaches the page.
    void rename_uses_the_canonical_id()
    {
        QQuickWindow *w = openMembersTab(1280, 820);
        QVERIFY2(w, "the Members tab did not open");
        QVERIFY(poll([&] { return memberIds(w).contains(QStringLiteral("hognek")); }));
        // hognek is a member id that is also a handle; its registry canonical id is ag-1b2c3d.
        clickItem(w, steady(w, "member-pick-hognek"));
        QVERIFY2(poll([&] { return shown(w, "memberDetails") != nullptr; }), "the details did not open");
        QQuickItem *field = steady(w, "renameField");
        QVERIFY2(field, "the rename field was not shown for an agent");
        field->setProperty("text", QStringLiteral("hognek renamed"));
        clickItem(w, steady(w, "renameSave"));
        QVERIFY2(poll([&] { return sent(m_port, "PATCH", "/api/agents/registry/ag-1b2c3d"); }),
                 "the rename did not go out by the canonical id ag-1b2c3d");
        QVERIFY(!sent(m_port, "PATCH", "/api/agents/registry/hognek"));
        // After the refresh the field shows the new display name and the handle is still there.
        QVERIFY(poll([&] { return shown(w, "renameField") != nullptr; }));
        const QString text = objNamed(w, "renameField") ? objNamed(w, "renameField")->property("text").toString() : QString();
        QVERIFY2(text.contains(QStringLiteral("hognek renamed")), cs(u"the new name did not reach the field: "_s + text));
        QVERIFY(withText(w, QStringLiteral("hognek")) != nullptr);
    }

    // Canvas rights roll back when the controller refuses: a refused change leaves the page showing the
    // controller's state with the controller's words, not a change the page kept.
    void canvas_rights_roll_back_when_refused()
    {
        QQuickWindow *w = openMembersTab(1280, 820);
        QVERIFY2(w, "the Members tab did not open");
        QVERIFY(poll([&] { return memberIds(w).contains(QStringLiteral("ag-7f3a21")); }));
        clickItem(w, steady(w, "member-pick-ag-7f3a21"));
        QVERIFY2(poll([&] { return shown(w, "memberDetails") != nullptr; }), "the details did not open");

        // Read on: accepted, and the page shows it.
        QQuickItem *read = steady(w, "canvasReadCheck");
        QVERIFY2(read, "the read checkbox was not shown");
        QVERIFY(!read->property("checked").toBool());
        clickItem(w, read);
        QVERIFY2(poll([&] { return sent(m_port, "PATCH", "/api/projects/prj-taos/canvas/permissions/ag-7f3a21"); }),
                 "the read change did not go out");
        QVERIFY2(poll([&] { return objNamed(w, "canvasReadCheck")->property("checked").toBool(); }),
                 "the page did not show read on after it was accepted");

        // Now refuse an edit: the controller answers 403, the page shows the error, and edit stays off.
        refuse(u"canvas_refused"_s);
        QQuickItem *edit = steady(w, "canvasEditCheck");
        QVERIFY2(edit, "the edit checkbox was not shown");
        QVERIFY(edit->property("enabled").toBool());
        clickItem(w, edit);
        QVERIFY2(poll([&] { return text(w, "membersActionError").contains(u"owner or an admin"_s, Qt::CaseInsensitive); }),
                 cs(u"a refused canvas change showed no words: "_s + text(w, "membersActionError")));
        QVERIFY2(poll([&] { return !objNamed(w, "canvasEditCheck")->property("checked").toBool(); }),
                 "the page kept an edit it did not get");
        QVERIFY(objNamed(w, "canvasReadCheck")->property("checked").toBool());
    }

    // The route takes can_read_canvas and can_edit_canvas, and a right can be taken away again. Taking away the
    // reading takes the editing with it.
    void canvas_rights_use_the_routes_words_and_can_be_taken_away()
    {
        QQuickWindow *w = details("member-pick-ag-7f3a21");
        QVERIFY(w);
        clickItem(w, steady(w, "canvasReadCheck"));
        QVERIFY2(poll([&] { return checked(w, "canvasReadCheck"); }), "read did not turn on");
        QCOMPARE(lastBody(u"/permissions/ag-7f3a21"_s).value(u"can_read_canvas"_s), QJsonValue(true));
        clickItem(w, steady(w, "canvasEditCheck"));
        QVERIFY2(poll([&] { return checked(w, "canvasEditCheck"); }), "edit did not turn on");
        clickItem(w, steady(w, "canvasReadCheck"));
        QVERIFY2(poll([&] { return !checked(w, "canvasReadCheck") && !checked(w, "canvasEditCheck"); }), "read did not turn off");
        const QJsonObject sentBody = lastBody(u"/permissions/ag-7f3a21"_s);
        QCOMPARE(sentBody.value(u"can_read_canvas"_s), QJsonValue(false));
        QCOMPARE(sentBody.value(u"can_edit_canvas"_s), QJsonValue(false));
        QVERIFY(!shown(w, "membersActionError"));
    }

    void the_framework_is_named()
    {
        QQuickWindow *w = details("member-pick-ag-7f3a21");
        QVERIFY(w);
        QCOMPARE(text(w, "frameworkChip"), u"Claude Code"_s);
    }

    // A refused lead change and a refused rename say why, and nothing changes.
    void a_refused_change_says_why()
    {
        QQuickWindow *w = openMembersTab(1280, 820);
        QVERIFY(w);
        QVERIFY(!shown(w, "membersActionError"));
        refuse(u"lead_refused"_s);
        clickItem(w, steady(w, "lead-hognek"));
        QVERIFY2(poll([&] { return !text(w, "membersActionError").isEmpty(); }), "a refused lead change says nothing");
        QCOMPARE(lastLead(m_port), u"ag-7f3a21"_s);
        refuse(u"registry_refused"_s);
        clickItem(w, steady(w, "member-pick-hognek"));
        QQuickItem *field = steady(w, "renameField");
        QVERIFY(field);
        field->setProperty("text", u"other name"_s);
        clickItem(w, steady(w, "renameSave"));
        QVERIFY2(poll([&] { return text(w, "membersActionError").contains(u"name was not changed"_s, Qt::CaseInsensitive); }),
                 cs(u"a refused rename says: "_s + text(w, "membersActionError")));
    }

    // Desktop: the list stays beside the details. Escape closes them.
    void the_desktop_keeps_the_list_beside_the_details()
    {
        QQuickWindow *w = details("member-pick-ag-7f3a21");
        QVERIFY(w);
        QVERIFY2(shown(w, "member-pick-hognek"), "the list is gone while the details are open");
        clickItem(w, steady(w, "member-pick-hognek"));
        QVERIFY2(poll([&] { return shown(w, "memberDetails") && shown(w, "memberDetails")->property("memberId").toString() == u"hognek"_s; }),
                 "the list beside the details does not change them");
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY2(poll([&] { return !shown(w, "memberDetails"); }), "Escape did not close the details");
    }

    // Down moves along the list, Enter opens the member, Escape closes it and the row has the keyboard again.
    void the_list_works_from_the_keyboard()
    {
        QQuickWindow *w = openMembersTab(1280, 820);
        QVERIFY(w);
        QQuickItem *first = steady(w, "member-pick-ag-7f3a21");
        QVERIFY(first);
        first->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(w, Qt::Key_Down);
        QVERIFY2(poll([&] { QQuickItem *i = shown(w, "member-pick-hognek"); return i && i->hasActiveFocus(); }), "Down did not move");
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY2(poll([&] { QQuickItem *d = shown(w, "memberDetails"); return d && d->property("memberId").toString() == u"hognek"_s; }),
                 "Enter did not open the member");
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY2(poll([&] { QQuickItem *i = shown(w, "member-pick-hognek");
                            return !shown(w, "memberDetails") && i && i->hasActiveFocus(); }), "Escape did not give the row back");
    }

    // People have no agent-only controls: no rename, no canvas checks, no framework chip.
    void people_have_no_agent_controls()
    {
        QQuickWindow *w = openMembersTab(1280, 820);
        QVERIFY2(w, "the Members tab did not open");
        QVERIFY(poll([&] { return memberIds(w).contains(QStringLiteral("ct-maya")); }));
        clickItem(w, steady(w, "member-pick-ct-maya"));
        QVERIFY2(poll([&] { return shown(w, "memberDetails") != nullptr; }), "the details did not open");
        QVERIFY(!shown(w, "renameAgent"));       // the rename button is agent-only
        QVERIFY(!shown(w, "renameField"));
        QVERIFY(!shown(w, "canvasReadCheck"));
        QVERIFY(!shown(w, "canvasEditCheck"));
        QVERIFY(!shown(w, "frameworkChip"));
        // The person is still named in the details, and their member id is not shown as a label.
        QVERIFY(poll([&] { return withText(w, QStringLiteral("Person")) != nullptr; }));
        QVERIFY(!withText(w, QStringLiteral("ct-maya")));
    }

    // On a phone the details open as a page with a Back control, and the desktop side panel is not used.
    void the_phone_opens_details_as_a_page()
    {
        QQuickWindow *w = openMembersTab(390, 844);
        QVERIFY2(w, "the Members tab did not open on the phone");
        QVERIFY(poll([&] { return memberIds(w).contains(QStringLiteral("ag-7f3a21")); }));
        clickItem(w, steady(w, "member-pick-ag-7f3a21"));
        QVERIFY2(poll([&] { return shown(w, "memberDetails") != nullptr; }), "the details did not open on the phone");
        QVERIFY2(poll([&] { return shown(w, "membersPhoneBack") != nullptr; }), "the phone Back control was not shown");
        // Back returns to the list.
        clickItem(w, steady(w, "membersPhoneBack"));
        QVERIFY2(poll([&] { return shown(w, "memberDetails") == nullptr; }), "Back did not close the details page");
    }
};

QTEST_MAIN(TstProjectsMembersAdmin)
#include "tst_projects_members_admin.moc"