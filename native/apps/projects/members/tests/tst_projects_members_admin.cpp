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

QJsonArray reqs(quint16 port) { return fakeState(port).value(u"reqs"_s).toArray(); }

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

QObject *objNamed(QQuickWindow *w, const char *name)
{
    return w->findChild<QObject *>(name, Qt::FindChildrenRecursively);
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
    QQuickWindow *m_window = nullptr;

    QQuickWindow *openMembersTab(int w, int h)
    {
        // Load the Members tab page itself in a window with a project context and a board stub, rather than
        // through the app's page Host: the page owns the four actions and the phone layout. The app's own
        // shell is covered by the other tests; this drives the page the card is about.
        QQuickView *view = new QQuickView;
        QQmlEngine *engine = view->engine();
        view->resize(w, h);
        view->show();
        QQuickWindow *win = view;
        win->requestActivate();

        QObject *context = new QObject(win);
        context->setProperty("projectId", QStringLiteral("prj-taos"));
        context->setProperty("name", QStringLiteral("taOS"));
        QObject *board = new QObject(win);
        view->engine()->addImportPath(QStringLiteral("qrc:/my.taos.projects"));
        view->engine()->addImportPath(QStringLiteral("qrc:/taos/qml"));
        QQmlComponent component(view->engine(), QUrl(QStringLiteral("qrc:/my.taos.projects/members/MembersTab.qml")));
        if (component.status() != QQmlComponent::Ready) {
            qDebug() << "MembersTab component error:" << component.errors();
            delete win;
            return nullptr;
        }
        QQuickItem *page = qobject_cast<QQuickItem *>(component.create(nullptr));
        if (!page) {
            qDebug() << "MembersTab create failed" << component.errors();
            delete win;
            return nullptr;
        }
        page->setProperty("context", QVariant::fromValue(context));
        page->setProperty("board", QVariant::fromValue(board));
        // The page's own properties before the first frame, so the engines get the project id at once.
        qDebug() << "context set:" << context->property("projectId").toString() << "page ctx:" << page->property("context").typeName()
                 << "page id:" << page->objectName() << "parent:" << page->parent();
        qDebug() << "before any set, admin:" << (objNamed(win, "membersAdmin") ? "yes" : "no")
                 << "children:" << page->childItems().size() << "engine:" << (objNamed(win, "membersEngine") ? "yes" : "no")
                 << "engine child0:" << page->childItems().value(0)->childItems().size()
                 << "engine child0 name:" << page->childItems().value(0)->childItems().value(0)->metaObject()->className()
                 << "root child0:" << win->contentItem()->childItems().value(0)->metaObject()->className();
        page->setProperty("narrow", w < 700);
        qDebug() << "before show, admin parent:" << (objNamed(win, "membersAdmin") ? "yes" : "no")
                 << "page parent is root:" << (page->parent() == win->contentItem())
                 << "root kids:" << win->contentItem()->childItems().size();
        page->setProperty("mid", w >= 700 && w < 1100);
        page->setProperty("active", true);
        page->setProperty("startupArgs", QVariantList());
        qDebug() << "before parent, page parent is root:" << (page->parent() == win->contentItem())
                 << "kids:" << win->contentItem()->childItems().size();
        page->setParent(view->contentItem());
        qDebug() << "after parent, page parent is root:" << (page->parent() == win->contentItem())
                 << "kids:" << win->contentItem()->childItems().size()
                 << "page rect:" << page->width() << page->height()
                 << "page visible:" << page->isVisible() << "enabled:" << page->isEnabled()
                 << "parent rect:" << win->contentItem()->width() << win->contentItem()->height();
        page->setWidth(w);
        page->setHeight(h);
        qDebug() << "after size, page rect:" << page->width() << page->height()
                 << "parent rect:" << win->contentItem()->width() << win->contentItem()->height()
                 << "win width:" << win->width() << "win height:" << win->height();
        qDebug() << "early admin:" << (objNamed(win, "membersAdmin") ? "yes" : "no");
        page->setX(0);
        page->setY(0);
        win->show();
        QTest::qWait(50);

        QObject *admin = objNamed(win, "membersAdmin");
        qDebug() << "poll start:" << (admin ? admin->property("state").toString() : QString())
                 << "ctx:" << admin->property("projectId").toString() << "active:" << admin->property("active").toBool()
                 << "members:" << admin->property("members").toList().size();
        QObject *pageCtx = page->property("context").value<QObject *>();
        qDebug() << "page ctx object:" << (pageCtx ? "yes" : "no")
                 << "same as context:" << (pageCtx == context)
                 << "page ctx id:" << (pageCtx ? pageCtx->property("projectId").toString() : QString());
        qDebug() << "page props before ctx set:" << page->property("narrow").toBool() << page->property("active").toBool();
        qDebug() << "props now:" << admin->property("projectId").toString()
                 << page->property("narrow").toBool() << page->property("active").toBool();
        if (!admin || !poll([&] { return admin->property("state").toString() == QStringLiteral("ready"); }, 15000)) {
            qDebug() << "admin not ready" << (admin ? admin->property("state").toString() : QStringLiteral("no admin"))
                     << "error" << (admin ? admin->property("errorText").toString() : QString());
            delete win;
            return nullptr;
        }
        m_window = win;
        return win;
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
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8().constData());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "the members admin fake did not start");
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
    }
    void cleanupTestCase()
    {
        delete m_window;
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        control(m_port, {{ u"seed"_s,  true}, { u"unreachable"_s,  false}, { u"forbid"_s,  QJsonArray()},
                         { u"lead_refused"_s,  false}, { u"canvas_refused"_s,  false}, { u"registry_refused"_s,  false}});
    }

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
        control(m_port, {{ u"seed"_s,  true}, { u"canvas_refused"_s,  false}});
        m_host->unload();
        w = openMembersTab(1280, 820);
        QVERIFY2(w, "the Members tab did not reopen");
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
        control(m_port, {{ u"canvas_refused"_s,  true}});
        QQuickItem *edit = steady(w, "canvasEditCheck");
        QVERIFY2(edit, "the edit checkbox was not shown");
        QVERIFY(edit->property("enabled").toBool());
        clickItem(w, edit);
        QVERIFY2(poll([&] { return objNamed(w, "membersActionError") != nullptr; }),
                 "a refused canvas change showed no error");
        QVERIFY(!objNamed(w, "membersActionError")->property("text").toString().isEmpty());
        QVERIFY2(poll([&] { return !objNamed(w, "canvasEditCheck")->property("checked").toBool(); }),
                 "the page kept an edit it did not get");
        QVERIFY(objNamed(w, "canvasReadCheck")->property("checked").toBool());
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