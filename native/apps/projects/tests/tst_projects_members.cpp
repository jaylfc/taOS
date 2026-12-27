// SPDX-License-Identifier: AGPL-3.0-or-later
// The Members panel of the Projects app, loaded in an offscreen engine against the fake controller
// (tests/fake_members.py mirrors routes/projects.py and routes/project_invites.py): an invite shows its link
// and PIN once, an open invite is revoked, a cloud agent invite says the controller's own refusal, a person
// who neither owns the project nor is an admin is offered no invite, and removing a member asks first.
// With TAOS_MEMBERS_SHOTS=<dir> each step is also saved as a picture.
#include <QDir>
#include <QFile>
#include <QRegularExpression>
#include <QTemporaryDir>

#include "apphost.h"

using namespace Qt::StringLiterals;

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
QObject *objNamed(QQuickWindow *w, const QString &name) { return w->findChild<QObject *>(name, Qt::FindChildrenRecursively); }
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *shown(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible() && i->width() > 0; });
}
QQuickItem *withText(QQuickWindow *w, const QString &text)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) {
        return i->isVisible() && i->property("text").toString().contains(text);
    });
}
QQuickItem *withTextIn(QQuickItem *root, const QString &text)
{
    return findItem(root, [&](QQuickItem *i) { return i->isVisible() && i->property("text").toString().contains(text); });
}
QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
// The item once it is shown and has stopped moving (a view that just opened lays out its wrapped text over a
// frame or two; a click at the first position can land outside the dialog and close it).
QQuickItem *steady(QQuickWindow *w, const QString &name)
{
    QQuickItem *item = nullptr;
    QPoint last(-1, -1);
    waitFor([&] {
        item = shown(w, name);
        if (!item || !item->isEnabled())
            return false;
        const QPoint now = centre(item);
        const bool still = now == last;
        last = now;
        QTest::qWait(60);
        return still;
    });
    return item && item->isEnabled() && centre(item) == last ? item : nullptr;
}
void clickItem(QQuickWindow *w, QQuickItem *i) { QTest::mouseClick(w, Qt::LeftButton, {}, centre(i)); }
} // namespace

class TstProjectsMembers : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    QJsonObject control(const QJsonObject &o)
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact))).object();
    }
    QJsonArray inviteReqs()
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object().value(u"invite_reqs"_s).toArray();
    }
    bool sent(const QString &method, const QString &path)
    {
        for (const QJsonValue &v : inviteReqs())
            if (v.toObject().value(u"method"_s).toString() == method && v.toObject().value(u"path"_s).toString() == path)
                return true;
        return false;
    }
    void shot(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_MEMBERS_SHOTS");
        if (dir.isEmpty())
            return;
        QTest::qWait(350);   // let the sheet finish its motion
        QDir().mkpath(dir);
        w->grabWindow().save(dir + u'/' + name + u"-%1x%2.png"_s.arg(w->width()).arg(w->height()));
    }
    // what the panel's engine thinks, for a failure message
    QByteArray diag(QQuickWindow *w)
    {
        QObject *m = w->findChild<QObject *>(u"membersEngine"_s);
        if (!m)
            return "no members engine";
        return u"state=%1 error=%2 canManage=%3 members=%4 project=%5"_s.arg(m->property("state").toString(), m->property("errorText").toString())
            .arg(m->property("canManage").toBool()).arg(m->property("members").toList().size()).arg(m->property("projectId").toString()).toUtf8();
    }
    QString mintDiag(QQuickWindow *w)
    {
        QObject *m = w->findChild<QObject *>(u"membersEngine"_s);
        QObject *p = objNamed(w, u"membersPanel"_s);
        return u"minting=%1 minted=%2 error=%3 view=%4 visible=%5"_s.arg(m->property("minting").toBool())
            .arg(m->property("minted").toMap().size()).arg(m->property("mintError").toString(), p->property("view").toString())
            .arg(p->property("visible").toBool());
    }
    QQuickWindow *openPanel(int width, int height)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = w->findChild<QObject *>(u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        QQuickItem *btn = nullptr;
        const QString name = width < 700 ? u"phoneMembersButton"_s : u"membersButton"_s;
        if (!waitFor([&] { btn = shown(w, name); return btn != nullptr; }))
            return nullptr;
        clickItem(w, btn);
        if (!waitFor([&] { auto *p = objNamed(w, u"membersPanel"_s); return p && p->property("visible").toBool(); }))
            return nullptr;
        return w;
    }

private Q_SLOTS:
    void initTestCase()
    {
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake projects controller did not start");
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
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
    }

    void mint_shows_link_and_pin_once_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void mint_shows_link_and_pin_once()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openPanel(width, height);
        QVERIFY2(w, "the Members button did not open the Members panel");
        // members: the registry gives the name, handle and status; an agent it does not know is "unknown", not active
        QQuickItem *dev = nullptr;
        QVERIFY2(waitFor([&] { dev = shown(w, u"member-ag-7f3a21"_s); return dev != nullptr; }), diag(w).constData());
        QCOMPARE(dev->property("title").toString(), u"taOS dev"_s);
        QVERIFY2(dev->property("subtitle").toString().contains(u"@taos-dev"_s), qPrintable(dev->property("subtitle").toString()));
        QVERIFY(withText(w, u"Status unknown"_s));
        shot(w, u"members-list"_s);

        QQuickItem *invite = nullptr;
        QVERIFY(waitFor([&] { invite = shown(w, u"inviteAgentButton"_s); return invite != nullptr; }));
        clickItem(w, invite);
        QQuickItem *label = nullptr;
        QVERIFY(waitFor([&] { label = shown(w, u"inviteLabel"_s); return label != nullptr; }));
        label->setProperty("text", u"muse"_s);
        shot(w, u"members-invite-form"_s);
        QQuickItem *mint = steady(w, u"mintInvite"_s);
        QVERIFY(mint);
        clickItem(w, mint);

        QQuickItem *link = nullptr, *pin = nullptr;
        QVERIFY(waitFor([&] { link = shown(w, u"inviteLink"_s); pin = shown(w, u"invitePin"_s); return link && pin; }));
        const QString base = m_fake->url().toString(QUrl::StripTrailingSlash);
        QVERIFY2(link->property("text").toString().startsWith(base + u"/i/"_s), qPrintable(link->property("text").toString()));
        const QString thePin = pin->property("text").toString();
        QVERIFY2(QRegularExpression(u"^\\d{4}$"_s).match(thePin).hasMatch(), qPrintable(thePin));
        QVERIFY(shown(w, u"copyLink"_s) && shown(w, u"copyPin"_s) && shown(w, u"copyInstruction"_s));
        QVERIFY(withText(w, u"label \"muse\""_s));
        shot(w, u"members-invite-minted"_s);

        // what went to the controller: the web dialog's body; the label is the agent's to send when it redeems
        QJsonObject posted;
        for (const QJsonValue &v : inviteReqs())
            if (v.toObject().value(u"method"_s).toString() == u"POST"_s)
                posted = v.toObject();
        QVERIFY(!posted.isEmpty());
        const QJsonObject body = posted.value(u"body"_s).toObject();
        QCOMPARE(body.value(u"kind"_s).toString(), u"agent"_s);
        QCOMPARE(body.value(u"approval_mode"_s).toString(), u"auto"_s);
        QCOMPARE(body.value(u"ttl_secs"_s).toInt(), 3600);
        QVERIFY(body.value(u"scopes"_s).toArray().contains(u"project_tasks"_s));
        QVERIFY(!body.contains(u"label"_s));

        // once: Done drops it, and it is not there when the panel opens again
        const QString inviteId = link->property("text").toString().section(u'/', -1);
        clickItem(w, steady(w, u"inviteDone"_s));
        QQuickItem *panel = objNamed(w, u"membersPanel"_s)->property("contentItem").value<QQuickItem *>();
        QVERIFY(panel);
        QVERIFY(waitFor([&] { return !withTextIn(panel, thePin); }));
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !objNamed(w, u"membersPanel"_s)->property("visible").toBool(); }));
        clickItem(w, shown(w, width < 700 ? u"phoneMembersButton"_s : u"membersButton"_s));
        QVERIFY(waitFor([&] { return shown(w, u"invite-"_s + inviteId) != nullptr; }));
        QVERIFY(!withTextIn(panel, thePin));
        QVERIFY(!shown(w, u"invitePin"_s));
    }

    void revoke_open_invite()
    {
        QQuickWindow *w = openPanel(1280, 820);
        QVERIFY2(w, "the Members button did not open the Members panel");
        QQuickItem *row = nullptr;
        QVERIFY(waitFor([&] { row = shown(w, u"invite-510204"_s); return row != nullptr; }));
        QVERIFY(!shown(w, u"invite-510205"_s));   // a redeemed invite is not open
        clickItem(w, steady(w, u"revoke-510204"_s));
        QVERIFY(waitFor([&] { return shown(w, u"invite-510204"_s) == nullptr; }));
        QVERIFY(sent(u"DELETE"_s, u"/api/projects/prj-taos/invites/510204"_s));
        QTest::qWait(300);
        QVERIFY(!shown(w, u"membersActionError"_s));   // the 204 with no body is a success
    }

    void cloud_agent_refusal_message()
    {
        QQuickWindow *w = openPanel(1280, 820);
        QVERIFY2(w, "the Members button did not open the Members panel");
        QQuickItem *invite = nullptr;
        QVERIFY2(waitFor([&] { invite = shown(w, u"inviteAgentButton"_s); return invite != nullptr; }), diag(w).constData());
        clickItem(w, invite);
        QQuickItem *kind = nullptr;
        QVERIFY(waitFor([&] { kind = shown(w, u"inviteKind"_s); return kind != nullptr; }));
        kind->setProperty("currentId", u"cloud_agent"_s);
        clickItem(w, steady(w, u"mintInvite"_s));
        QQuickItem *err = nullptr;
        QVERIFY(waitFor([&] { err = shown(w, u"mintError"_s); return err != nullptr && err->property("text").toString().contains(u"set up taOSgo first"_s); }));
        QVERIFY(!shown(w, u"invitePin"_s));
        shot(w, u"members-cloud-refused"_s);
    }

    void non_admin_sees_no_invite_button()
    {
        control({{u"members"_s, QJsonObject{{u"owner"_s, QJsonObject{{u"prj-taos"_s, u"usr_2"_s}}}}}});
        QQuickWindow *w = openPanel(1280, 820);
        QVERIFY2(w, "the Members button did not open the Members panel");
        QVERIFY(waitFor([&] { return shown(w, u"membersNotOwner"_s) != nullptr; }));
        QVERIFY(!shown(w, u"inviteAgentButton"_s));
        QVERIFY(!shown(w, u"member-ag-7f3a21"_s));
        shot(w, u"members-not-owner"_s);
        // an admin who does not own it may invite (require_owner_or_admin)
        control({{u"members"_s, QJsonObject{{u"admin"_s, true}}}});
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !objNamed(w, u"membersPanel"_s)->property("visible").toBool(); }));
        clickItem(w, shown(w, u"membersButton"_s));
        QVERIFY(waitFor([&] { return shown(w, u"inviteAgentButton"_s) != nullptr; }));
    }

    void mint_in_flight_when_closed_does_not_stick()
    {
        QQuickWindow *w = openPanel(1280, 820);
        QVERIFY2(w, "the Members button did not open the Members panel");
        QQuickItem *invite = nullptr;
        QVERIFY(waitFor([&] { invite = shown(w, u"inviteAgentButton"_s); return invite != nullptr; }));
        clickItem(w, invite);
        QQuickItem *mint = nullptr;
        QVERIFY((mint = steady(w, u"mintInvite"_s)) != nullptr);
        control({{u"delay_ms"_s, 1500}});
        clickItem(w, mint);
        QTest::keyClick(w, Qt::Key_Escape);   // closed before the controller answers
        QVERIFY(waitFor([&] { return !objNamed(w, u"membersPanel"_s)->property("visible").toBool(); }));
        clickItem(w, shown(w, u"membersButton"_s));   // reopened while the mint is still in flight
        QVERIFY(waitFor([&] { invite = shown(w, u"inviteAgentButton"_s); return invite != nullptr; }));
        QTest::qWait(1200);   // the old mint has answered by now
        control({{u"delay_ms"_s, 0}});
        clickItem(w, invite);
        QVERIFY((mint = steady(w, u"mintInvite"_s)) != nullptr);
        clickItem(w, mint);
        QVERIFY2(waitFor([&] { return shown(w, u"invitePin"_s) != nullptr; }), qPrintable(mintDiag(w)));
    }

    void switching_project_reloads_and_clears_the_error()
    {
        QQuickWindow *w = openPanel(1280, 820);
        QVERIFY2(w, "the Members button did not open the Members panel");
        QVERIFY(waitFor([&] { return shown(w, u"revoke-510204"_s) != nullptr; }));
        control({{u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"invite is mid-redeem, retry once it settles"_s}, {u"path"_s, u"/invites/510204"_s}}}});
        clickItem(w, steady(w, u"revoke-510204"_s));
        QVERIFY(waitFor([&] { return shown(w, u"membersActionError"_s) != nullptr; }));
        // the board moves to another project while the panel is open (an activation with --project)
        QObject *board = w->findChild<QObject *>(u"engine"_s);
        QMetaObject::invokeMethod(board, "selectProject", Q_ARG(QString, u"prj-site"_s));
        QObject *m = w->findChild<QObject *>(u"membersEngine"_s);
        QVERIFY2(waitFor([&] { return m->property("projectId").toString() == u"prj-site"_s && m->property("state").toString() == u"ready"_s; }),
                 diag(w).constData());
        QVERIFY(waitFor([&] { return !shown(w, u"membersActionError"_s); }));   // the banner slides away
        QVERIFY(!shown(w, u"member-ag-7f3a21"_s));   // prj-taos's members are gone
    }

    void switching_project_while_showing_an_invite_goes_back_to_the_list()
    {
        QQuickWindow *w = openPanel(1280, 820);
        QVERIFY2(w, "the Members button did not open the Members panel");
        QQuickItem *invite = nullptr;
        QVERIFY(waitFor([&] { invite = shown(w, u"inviteAgentButton"_s); return invite != nullptr; }));
        clickItem(w, invite);
        clickItem(w, steady(w, u"mintInvite"_s));
        QVERIFY(waitFor([&] { return shown(w, u"invitePin"_s) != nullptr; }));
        QObject *board = w->findChild<QObject *>(u"engine"_s);
        QMetaObject::invokeMethod(board, "selectProject", Q_ARG(QString, u"prj-site"_s));
        QObject *panel = objNamed(w, u"membersPanel"_s);
        QVERIFY2(waitFor([&] { return panel->property("view").toString() == u"list"_s; }),
                 qPrintable(u"view stayed "_s + panel->property("view").toString()));
        QVERIFY(!shown(w, u"invitePin"_s));
        QVERIFY(!shown(w, u"inviteLink"_s));   // no blank result fields left behind
    }

    void mint_answering_after_close_never_lands()
    {
        QQuickWindow *w = openPanel(1280, 820);
        QVERIFY2(w, "the Members button did not open the Members panel");
        QQuickItem *invite = nullptr;
        QVERIFY(waitFor([&] { invite = shown(w, u"inviteAgentButton"_s); return invite != nullptr; }));
        clickItem(w, invite);
        QQuickItem *mint = nullptr;
        QVERIFY((mint = steady(w, u"mintInvite"_s)) != nullptr);
        control({{u"delay_ms"_s, 900}});
        clickItem(w, mint);
        QTest::keyClick(w, Qt::Key_Escape);   // closed before the controller answers
        QVERIFY(waitFor([&] { return !objNamed(w, u"membersPanel"_s)->property("visible").toBool(); }));
        QTest::qWait(1500);                    // the answer has arrived by now
        control({{u"delay_ms"_s, 0}});
        QObject *m = w->findChild<QObject *>(u"membersEngine"_s);
        QVERIFY2(m->property("minted").toMap().isEmpty(), "the PIN landed in a closed panel");
        QCOMPARE(objNamed(w, u"membersPanel"_s)->property("view").toString(), u"list"_s);
        QVERIFY(!m->property("minting").toBool());
    }

    // A person reads "A project member" while no route gives their name; never their id.
    void a_person_never_shows_as_an_id()
    {
        QQuickWindow *w = openPanel(1280, 820);
        QVERIFY2(w, "the Members button did not open the Members panel");
        QObject *m = w->findChild<QObject *>(u"membersEngine"_s);
        QVERIFY(m);
        QStringList people;
        QVERIFY2(waitFor([&] {
            people.clear();
            for (const QVariant &v : m->property("members").toList())
                if (v.toMap().value(u"kind"_s).toString() == u"person"_s)
                    people << v.toMap().value(u"name"_s).toString();
            return !people.isEmpty();
        }), diag(w).constData());
        QCOMPARE(people, QStringList{u"A project member"_s});
    }

    void remove_member_asks_first()
    {
        // the open invites answer after the members, as on a slow controller: the panel must not move under the pointer
        control({{u"members"_s, QJsonObject{{u"invites_delay_ms"_s, 900}}}});
        QQuickWindow *w = openPanel(1280, 820);
        QVERIFY2(w, "the Members button did not open the Members panel");
        QQuickItem *rm = nullptr;
        QVERIFY(waitFor([&] { rm = shown(w, u"remove-hognek"_s); return rm != nullptr; }));
        const QPoint before = centre(rm);
        QTest::qWait(1300);   // the open invites have arrived
        QCOMPARE(centre(rm), before);
        clickItem(w, rm);
        QQuickItem *confirm = nullptr;
        QVERIFY((confirm = steady(w, u"confirmRemove-hognek"_s)) != nullptr);
        QVERIFY(shown(w, u"member-hognek"_s));   // nothing is removed before the second press
        clickItem(w, confirm);
        QVERIFY(waitFor([&] { return shown(w, u"member-hognek"_s) == nullptr; }));
        QVERIFY(sent(u"DELETE"_s, u"/api/projects/prj-taos/members/hognek"_s));
    }
};

QTEST_MAIN(TstProjectsMembers)
#include "tst_projects_members.moc"
