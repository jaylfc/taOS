// SPDX-License-Identifier: AGPL-3.0-or-later
// Game Studio's faces: the project conversation against the stand-in controller (the real REST calls and the real
// /ws/chat socket through the Messages engine), and the real QML window loaded offscreen at the three window
// classes: phone 390x844, desktop 1920x1080, ultrawide 3840x1200. Every test gets its own data folder.
#include <QJsonDocument>
#include <QQmlProperty>
#include <QTemporaryDir>

#include "apphost.h"
#include "gamestudio.h"

using namespace Qt::StringLiterals;
using namespace Taos::Game;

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
QJsonObject item(const char *kind, int x, int y, int w, int h)
{
    return {{u"kind"_s, QString::fromLatin1(kind)}, {u"x"_s, x}, {u"y"_s, y}, {u"w"_s, w}, {u"h"_s, h}};
}
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QList<QQuickItem *> allNamed(QQuickWindow *w, const QString &prefix)
{
    return findItems(w->contentItem(), [&](QQuickItem *i) { return i->objectName().startsWith(prefix); });
}
bool shown(QQuickItem *i) { return i && i->isVisible() && i->width() > 0 && i->height() > 0; }
void click(QQuickWindow *w, QQuickItem *i)
{
    QVERIFY2(shown(i), "the thing to click is not on screen");
    QTest::mouseClick(w, Qt::LeftButton, {}, i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint());
}
QString textOf(QQuickItem *i) { return i ? i->property("text").toString() : QString(); }
} // namespace

class TstGameUi : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    quint16 m_port = 0;
    std::unique_ptr<QTemporaryDir> m_data;

    void game(const QJsonObject &o) { httpRaw(m_port, "POST", "/__fake/game", QJsonDocument(o).toJson(QJsonDocument::Compact)); }
    void chatControl(const QJsonObject &o) { httpRaw(m_port, "POST", "/__fake/chat", QJsonDocument(o).toJson(QJsonDocument::Compact)); }
    QJsonArray created() { return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/game", {})).object().value(u"created"_s).toArray(); }
    QStringList posted()
    {
        QStringList out;
        for (const QJsonValue &v : QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/chat", {})).object().value(u"posts"_s).toArray())
            if (v.toObject().contains(u"content"_s))
                out << v.toObject().value(u"content"_s).toString();
        return out;
    }
    void say(const QString &channel, const QString &content)
    {
        game({{u"say"_s, QJsonObject{{u"channel"_s, channel}, {u"content"_s, content}}}});
    }
    QString dir() const { return m_data->path(); }
    QQuickWindow *load(const QSize &size)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.gamestudio/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(size);
        QTest::qWait(150);
        return w;
    }
    Studio *studio(QQuickWindow *w) { return qmlEngine(w)->singletonInstance<Studio *>(u"Taos.Game"_s, u"GameStudio"_s); }
    // The project's conversation is open, its history is read and the socket has joined its channel: from here on
    // a message the agent posts reaches the window.
    bool threadOpen(Studio &s)
    {
        return waitFor([&] {
            if (s.chat()->state() != u"ready"_s || !s.chat()->live() || s.chat()->engine()->messagesLoading())
                return false;
            const QString id = s.chat()->engine()->selectedId();
            for (const QJsonValue &v : QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/chat", {})).object().value(u"joined"_s).toArray())
                if (v.toArray().contains(id))
                    return true;
            return false;
        });
    }
    QQuickItem *inShape(QQuickWindow *w, const QString &name)
    {
        return findItem(byName(w, u"shapePreview"_s), [&](QQuickItem *i) { return i->objectName() == name; });
    }

private Q_SLOTS:
    void initTestCase()
    {
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "the stand-in controller did not start");
        m_port = quint16(m_fake->url().port());
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.gamestudio"_s);
        QVERIFY(m_host->waitSignedIn());
        registerGameStudioQml();
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        chatControl({{u"seed"_s, true}});
        game({{u"deny_channels"_s, false}});
        m_data.reset(new QTemporaryDir);
        qputenv("TAOS_GAME_DIR", dir().toUtf8());
        qputenv("TAOS_GAME_GODOT", "");
        qputenv("TAOS_GAME_BLENDER", "");
        qputenv("TAOS_GAME_BLENDER_MCP", "");
        qputenv("TAOS_GAME_PREVIEW_WRAPPER", "none");
    }
    void cleanup() { m_host->unload(); }

    // ---- the conversation ----------------------------------------------------------------------------------------
    void chat_says_why_there_is_no_conversation()
    {
        Studio s(dir());
        s.chat()->setClient(m_host->session().client());
        QCOMPARE(s.chat()->state(), u"signed-out"_s);
        s.chat()->setSignedIn(true);
        QCOMPARE(s.chat()->state(), u"no-project"_s);
        QVERIFY(!s.createProject(u"Fox"_s, u"runner"_s, QString()).isEmpty());
        // nobody to talk to
        game({{u"no_agents"_s, true}});
        s.chat()->reconnect();
        QVERIFY(waitFor([&] { return s.chat()->state() == u"no-agent"_s; }));
        chatControl({{u"seed"_s, true}});
        // the controller refuses the new conversation: said in words, and Try again works once it is allowed
        const int before = int(created().size());
        game({{u"deny_channels"_s, true}});
        s.chat()->reconnect();
        QVERIFY(waitFor([&] { return s.chat()->state() == u"error"_s; }));
        QVERIFY(!s.chat()->errorText().isEmpty());
        QCOMPARE(int(created().size()), before);
        game({{u"deny_channels"_s, false}});
        s.chat()->reconnect();
        QVERIFY(waitFor([&] { return s.chat()->state() == u"ready"_s; }));
    }

    void chat_one_thread_per_project()
    {
        Studio s(dir());
        s.chat()->setClient(m_host->session().client());
        s.chat()->setSignedIn(true);
        const int before = int(created().size());
        QVERIFY(!s.createProject(u"Fox"_s, u"runner"_s, QString()).isEmpty());
        QVERIFY(waitFor([&] { return s.chat()->state() == u"ready"_s; }));
        QJsonArray made = created();
        QCOMPARE(int(made.size()), before + 1);
        const QJsonObject ch = made.last().toObject();
        QCOMPARE(ch.value(u"name"_s).toString(), u"game-fox"_s);
        QCOMPARE(ch.value(u"members"_s).toArray(), (QJsonArray{u"user"_s, u"alpha"_s}));
        QCOMPARE(s.projectStore().get(u"fox"_s).value.value(u"channel"_s).toString(), ch.value(u"id"_s).toString());
        QCOMPARE(s.chat()->agent(), u"alpha"_s);        // the running agent, not the paused one
        QCOMPARE(s.chat()->agentName(), u"Alpha"_s);

        QVERIFY(!s.createProject(u"Harbour"_s, u"racing"_s, QString()).isEmpty());
        QVERIFY(waitFor([&] { return created().size() == before + 2; }));
        QVERIFY(waitFor([&] { return s.chat()->state() == u"ready"_s; }));
        // going back to the first project finds its thread again and makes nothing new
        QVERIFY(s.openProject(u"fox"_s));
        QVERIFY(waitFor([&] { return s.chat()->state() == u"ready"_s && s.chat()->engine()->selectedId() == ch.value(u"id"_s).toString(); }));
        QTest::qWait(300);
        QCOMPARE(int(created().size()), before + 2);
    }

    void chat_proposal_card_accept_and_reject()
    {
        Studio s(dir());
        s.chat()->setClient(m_host->session().client());
        s.chat()->setSignedIn(true);
        QVERIFY(!s.createProject(u"Fox"_s, u"runner"_s, QString()).isEmpty());
        QVERIFY(threadOpen(s));
        const Level before = Level::fromJson(s.projectStore().get(u"fox"_s).value.value(u"level"_s).toObject());
        Level after = before;
        after.items.append(item("block", 25, 9, 4, 1));
        after.items.append(item("pickup", 27, 7, 1, 1));
        const Outcome p1 = s.proposalStore().create(u"fox"_s, {{u"title"_s, u"Add a high ledge"_s}, {u"agent"_s, u"alpha"_s}, {u"kind"_s, u"level"_s},
            {u"level"_s, after.toJson()}, {u"checks"_s, QJsonArray{QJsonObject{{u"name"_s, u"Scene loads"_s}, {u"state"_s, u"passed"_s}}}}});
        QVERIFY2(p1.ok, qPrintable(p1.error));
        Level other = before;
        other.items.removeAt(0);
        QVERIFY(s.proposalStore().create(u"fox"_s, {{u"title"_s, u"Remove the first roof"_s}, {u"agent"_s, u"alpha"_s}, {u"kind"_s, u"level"_s}, {u"level"_s, other.toJson()}}).ok);

        // the agent works, then posts what it proposes: an ordinary chat message that carries the reference
        game({{u"thinking"_s, QJsonObject{{u"channel"_s, u"game-fox"_s}, {u"slug"_s, u"alpha"_s}, {u"state"_s, u"start"_s}, {u"phase"_s, u"tool"_s}}}});
        QVERIFY(waitFor([&] { return !s.chat()->statusText().isEmpty(); }));
        QVERIFY2(s.chat()->statusText().startsWith(u"Alpha"_s), qPrintable(s.chat()->statusText()));
        game({{u"thinking"_s, QJsonObject{{u"channel"_s, u"game-fox"_s}, {u"slug"_s, u"alpha"_s}, {u"state"_s, u"end"_s}}}});
        say(u"game-fox"_s, u"Here is a ledge with a gem. "_s + ProposalStore::reference(u"fox"_s, u"p-1"_s));
        say(u"game-fox"_s, u"Or a harder start: "_s + ProposalStore::reference(u"fox"_s, u"p-2"_s));
        QVERIFY(waitFor([&] { return s.chat()->rows()->rowCount() == 2; }));
        QVERIFY(waitFor([&] { return s.chat()->statusText().isEmpty(); }));
        const auto &rows = s.chat()->rows()->rows();
        QCOMPARE(rows.at(0).kind, u"proposal"_s);
        QCOMPARE(rows.at(0).text, u"Here is a ledge with a gem."_s);          // the reference is not shown as text
        QCOMPARE(rows.at(0).author, u"Alpha"_s);
        QCOMPARE(rows.at(0).proposal.value(u"title"_s).toString(), u"Add a high ledge"_s);
        QCOMPARE(rows.at(0).proposal.value(u"state"_s).toString(), u"open"_s);
        QCOMPARE(rows.at(0).proposal.value(u"added"_s).toInt(), 2);
        QCOMPARE(rows.at(0).proposal.value(u"removed"_s).toInt(), 0);
        QVERIFY(rows.at(0).proposal.value(u"afterUrl"_s).toString().endsWith(u"/fox/p-1/after"_s));
        QCOMPARE(s.chat()->openProposals(), 2);

        // accept: the project changes, the card says so, the agent is told once
        QCOMPARE(s.chat()->accept(u"fox"_s, u"p-1"_s), QString());
        QCOMPARE(Level::fromJson(s.projectStore().get(u"fox"_s).value.value(u"level"_s).toObject()).items.size(), before.items.size() + 2);
        QCOMPARE(s.chat()->rows()->rows().at(0).proposal.value(u"state"_s).toString(), u"accepted"_s);
        QCOMPARE(s.chat()->openProposals(), 1);
        QVERIFY(waitFor([&] { return posted().filter(u"Accepted: Add a high ledge"_s).size() == 1; }));
        QCOMPARE(s.chat()->accept(u"fox"_s, u"p-1"_s), QString());                  // twice changes nothing
        QTest::qWait(300);
        QCOMPARE(posted().filter(u"Accepted:"_s).size(), 1);
        QVERIFY(!s.chat()->reject(u"fox"_s, u"p-1"_s).isEmpty());                   // and it cannot be taken back as a reject

        // reject: nothing changes
        QCOMPARE(s.chat()->reject(u"fox"_s, u"p-2"_s), QString());
        QCOMPARE(Level::fromJson(s.projectStore().get(u"fox"_s).value.value(u"level"_s).toObject()).items.size(), before.items.size() + 2);
        QVERIFY(waitFor([&] { return posted().filter(u"Rejected: Remove the first roof"_s).size() == 1; }));
        QVERIFY(waitFor([&] { return s.chat()->rows()->rowCount() == 4; }));          // the two cards and the two outcomes
        QCOMPARE(s.chat()->rows()->rows().at(1).proposal.value(u"state"_s).toString(), u"rejected"_s);
        QCOMPARE(s.chat()->rows()->rows().at(2).kind, u"message"_s);
        QVERIFY(s.chat()->rows()->rows().at(2).own);
    }

    void chat_a_reference_to_nothing_is_a_card_not_a_gap()
    {
        Studio s(dir());
        s.chat()->setClient(m_host->session().client());
        s.chat()->setSignedIn(true);
        QVERIFY(!s.createProject(u"Fox"_s, u"runner"_s, QString()).isEmpty());
        QVERIFY(threadOpen(s));
        say(u"game-fox"_s, u"I tried a moving platform. taos-game://proposal/fox/p-41"_s);
        QVERIFY(waitFor([&] { return s.chat()->rows()->rowCount() == 1; }));
        const auto row = s.chat()->rows()->rows().at(0);
        QCOMPARE(row.kind, u"missing"_s);
        QCOMPARE(row.proposal.value(u"id"_s).toString(), u"p-41"_s);
        QCOMPARE(row.text, u"I tried a moving platform."_s);
        QVERIFY(!s.chat()->accept(u"fox"_s, u"p-41"_s).isEmpty());
        QCOMPARE(s.chat()->openProposals(), 0);
    }

    void chat_send_and_a_failed_send()
    {
        Studio s(dir());
        s.chat()->setClient(m_host->session().client());
        s.chat()->setSignedIn(true);
        QVERIFY(!s.createProject(u"Fox"_s, u"runner"_s, QString()).isEmpty());
        QVERIFY(waitFor([&] { return s.chat()->state() == u"ready"_s; }));
        s.chat()->send(u"Make the start easier"_s);
        QVERIFY(waitFor([&] { return posted().contains(u"@alpha Make the start easier"_s); }));   // addressed to the project's agent
        QVERIFY(waitFor([&] { return s.chat()->rows()->rowCount() == 1 && s.chat()->rows()->rows().at(0).state == u"complete"_s; }));
        QVERIFY(s.chat()->rows()->rows().at(0).own);
        QCOMPARE(s.chat()->rows()->rows().at(0).text, u"Make the start easier"_s);       // the address is not shown back
        chatControl({{u"fail_send"_s, u"@alpha this one fails"_s}});
        s.chat()->send(u"this one fails"_s);
        QVERIFY(waitFor([&] { return s.chat()->rows()->rowCount() == 2 && s.chat()->rows()->rows().at(1).state == u"failed"_s; }));
        QVERIFY(!s.chat()->sendError().isEmpty());
        QVERIFY(!s.chat()->rows()->rows().at(1).localId.isEmpty());      // so Try again and Discard have something to name
    }

    // ---- the window at the three classes ---------------------------------------------------------------------------
    void layout_desktop_1920()
    {
        QVERIFY(ProjectStore(dir()).create(u"Fox"_s, u"runner"_s, u"A fox on rooftops"_s).ok);
        QQuickWindow *w = load(QSize(1920, 1080));
        QVERIFY(w);
        QVERIFY(waitFor([&] { return shown(byName(w, u"homeContinue"_s)); }));
        QQuickItem *sidebar = byName(w, u"sidebar"_s), *agent = byName(w, u"agentColumn"_s);
        QVERIFY(shown(sidebar));
        QCOMPARE(int(sidebar->width()), 232);
        QVERIFY(shown(agent));
        QCOMPARE(int(agent->width()), 360);
        QVERIFY(!shown(byName(w, u"phoneTabs"_s)));
        QCOMPARE(allNamed(w, u"room-"_s).size(), 7);
        // three panes that add up to the window, the room between the other two
        QQuickItem *stack = byName(w, u"roomStack"_s);
        QCOMPARE(int(stack->x()), 232);
        QCOMPARE(int(stack->width()), 1920 - 232 - 360);
        // template cards keep to their width range and nothing is wider than the room
        const auto cards = allNamed(w, u"template-"_s);
        QCOMPARE(cards.size(), 8);
        for (QQuickItem *c : cards) {
            QVERIFY2(c->width() >= 280 && c->width() <= 360, qPrintable(QString::number(c->width())));
            QVERIFY(c->mapToScene(QPointF(c->width(), 0)).x() <= stack->x() + stack->width());
        }
        // closing the agent gives its width to the room
        click(w, byName(w, u"agentToggle"_s));
        QVERIFY(waitFor([&] { return !shown(agent); }));
        QCOMPARE(int(stack->width()), 1920 - 232);
    }

    void layout_phone_390()
    {
        QVERIFY(ProjectStore(dir()).create(u"Fox"_s, u"runner"_s, u"A fox on rooftops"_s).ok);
        QQuickWindow *w = load(QSize(390, 844));
        QVERIFY(w);
        QVERIFY(waitFor([&] { return shown(byName(w, u"homeContinue"_s)); }));
        QVERIFY(!shown(byName(w, u"sidebar"_s)));
        QVERIFY(!shown(byName(w, u"agentColumn"_s)));
        QQuickItem *tabs = byName(w, u"phoneTabs"_s);
        QVERIFY(shown(tabs));
        QCOMPARE(tabs->property("model").toList().size(), 5);
        QQuickItem *stack = byName(w, u"roomStack"_s);
        QCOMPARE(int(stack->width()), 390);
        // nothing on the page is wider than the screen: no sideways scroll, nothing cut off
        for (QQuickItem *c : allNamed(w, u"template-"_s) + allNamed(w, u"homeContinue"_s)) {
            QVERIFY2(c->width() <= 390 - 32, qPrintable(c->objectName() + u' ' + QString::number(c->width())));
            const qreal left = c->mapToScene(QPointF(0, 0)).x();
            QVERIFY2(left >= 16 && left + c->width() <= 390 - 16, qPrintable(c->objectName()));
        }
        // the agent is its own tab, the full width, and the room steps aside
        w->setProperty("room", u"agent"_s);
        QVERIFY(waitFor([&] { return shown(byName(w, u"agentColumn"_s)); }));
        QCOMPARE(int(byName(w, u"agentColumn"_s)->width()), 390);
        QVERIFY(!stack->isVisible());
        // rooms without a tab are reached through More and lead back to it
        w->setProperty("room", u"more"_s);
        QVERIFY(waitFor([&] { return shown(byName(w, u"more-play"_s)); }));
        click(w, byName(w, u"more-shape"_s));
        QVERIFY(waitFor([&] { return w->property("room").toString() == u"shape"_s; }));
        QVERIFY(shown(byName(w, u"phoneBar"_s)));
        QCOMPARE(tabs->property("currentId").toString(), u"more"_s);
        // the assets panel covers the page on a phone instead of squeezing beside it
        QVERIFY(studio(w)->openProject(u"fox"_s));
        w->setProperty("room", u"assets"_s);
        click(w, byName(w, u"assetsImport"_s));
        QVERIFY(waitFor([&] { return shown(byName(w, u"assetsPanel"_s)); }));
        QCOMPARE(int(byName(w, u"assetsPanel"_s)->width()), 390);
    }

    void layout_ultrawide_3840()
    {
        const ProjectStore store(dir());
        for (const QString &t : {u"One"_s, u"Two"_s, u"Three"_s})
            QVERIFY(store.create(t, u"runner"_s, QString()).ok);
        QQuickWindow *w = load(QSize(3840, 1200));
        QVERIFY(w);
        QVERIFY(waitFor([&] { return shown(byName(w, u"homeContinue"_s)); }));
        QCOMPARE(int(byName(w, u"sidebar"_s)->width()), 248);
        QCOMPARE(int(byName(w, u"agentColumn"_s)->width()), 420);
        QQuickItem *stack = byName(w, u"roomStack"_s);
        QCOMPARE(int(stack->width()), 3840 - 248 - 420);
        // the content stops at the cap and sits in the middle of the room; it does not stretch to 3172
        QQuickItem *column = findItem(stack, [](QQuickItem *i) { return i->objectName() == u"pageColumn"_s && i->isVisible(); });
        QVERIFY(column);
        QCOMPARE(int(column->width()), 2400);
        const qreal left = column->mapToItem(stack, QPointF(0, 0)).x();
        QVERIFY2(qAbs(left - (stack->width() - 2400) / 2) <= 1, qPrintable(QString::number(left)));
        // the grid adds columns instead of stretching cards
        const auto cards = allNamed(w, u"template-"_s);
        QCOMPARE(cards.size(), 8);
        qreal firstRow = cards.first()->mapToScene(QPointF(0, 0)).y();
        int inFirstRow = 0;
        for (QQuickItem *c : cards) {
            QVERIFY2(c->width() >= 280 && c->width() <= 360, qPrintable(QString::number(c->width())));
            if (qAbs(c->mapToScene(QPointF(0, 0)).y() - firstRow) < 1)
                ++inFirstRow;
        }
        QVERIFY2(inFirstRow >= 7, qPrintable(QString::number(inFirstRow)));
        // the last game and the other projects share the row instead of one panel stretched across it
        QQuickItem *resume = byName(w, u"homeContinue"_s), *recent = byName(w, u"homeProjects"_s);
        QVERIFY2(resume->width() >= 900 && resume->width() <= 1040, qPrintable(QString::number(resume->width())));
        QVERIFY2(recent->width() >= 900, qPrintable(QString::number(recent->width())));
        QVERIFY(recent->mapToScene(QPointF(0, 0)).x() >= resume->mapToScene(QPointF(resume->width(), 0)).x());
        // height is the scarce side: the preview and its controls fit the room without scrolling
        QVERIFY(studio(w)->openProject(u"one"_s));
        w->setProperty("room", u"shape"_s);
        QVERIFY(waitFor([&] { return shown(inShape(w, u"previewStage"_s)) && shown(inShape(w, u"previewState"_s)); }));
        QQuickItem *chip = inShape(w, u"previewState"_s);
        QVERIFY2(waitFor([&] { return chip->mapToScene(QPointF(0, chip->height())).y() <= 1200; }),
                 qPrintable(QString::number(chip->mapToScene(QPointF(0, chip->height())).y())));
        QVERIFY(inShape(w, u"previewStage"_s)->width() >= 1200);     // and it is still a big picture
        // running text keeps a readable measure even here
        w->setProperty("room", u"play"_s);
        QVERIFY(waitFor([&] { return shown(findItem(stack, [](QQuickItem *i) { return i->objectName() == u"roomSoon"_s && i->isVisible(); })); }));
        QVERIFY(findItem(stack, [](QQuickItem *i) { return i->objectName() == u"roomSoon"_s && i->isVisible(); })->width() <= 720);
    }

    void home_states_empty_and_unreadable()
    {
        QQuickWindow *w = load(QSize(1920, 1080));
        QVERIFY(w);
        QVERIFY(waitFor([&] { return shown(byName(w, u"homeEmpty"_s)); }));
        QVERIFY(!shown(byName(w, u"homeContinue"_s)));
        QVERIFY(!shown(byName(w, u"homeLoading"_s)));
        QCOMPARE(allNamed(w, u"template-"_s).size(), 8);       // an empty studio still shows how to start
        // a project that appears on disk shows up without a reload (made by the command line, or by an agent)
        QVERIFY(ProjectStore(dir()).create(u"Fox"_s, u"runner"_s, QString()).ok);
        QVERIFY(waitFor([&] { return shown(byName(w, u"homeContinue"_s)); }));
        QVERIFY(!shown(byName(w, u"homeEmpty"_s)));
        // one that cannot be read is shown as that, never left out
        QVERIFY(QDir(dir()).mkpath(u"projects/broken"_s));
        QFile f(dir() + u"/projects/broken/game.json"_s);
        QVERIFY(f.open(QIODevice::WriteOnly));
        f.write("{ nope");
        f.close();
        QVERIFY(waitFor([&] { return byName(w, u"project-broken"_s) != nullptr; }));
        QVERIFY(!byName(w, u"project-broken"_s)->property("problem").toString().isEmpty());
    }

    void create_makes_a_project_opens_shape_and_hands_the_idea_to_the_agent()
    {
        QQuickWindow *w = load(QSize(1920, 1080));
        QVERIFY(w);
        click(w, byName(w, u"room-create"_s));
        QVERIFY(waitFor([&] { return shown(byName(w, u"createIdea"_s)); }));
        QCOMPARE(allNamed(w, u"pick-"_s).size(), 8);
        click(w, byName(w, u"pick-racing"_s));
        QVERIFY(waitFor([&] { return byName(w, u"pick-racing"_s)->property("on").toBool(); }));
        // the template's own level is what the pane shows before anything exists
        QVERIFY(QQmlProperty::read(byName(w, u"createPreview"_s), u"placeholder"_s).toString().endsWith(u"template/racing"_s));
        QVERIFY(QQmlProperty::write(byName(w, u"createIdea"_s), u"text"_s, u"A harbour race at dusk"_s));
        click(w, byName(w, u"createGo"_s));
        QVERIFY(waitFor([&] { return w->property("room").toString() == u"shape"_s; }));
        const QJsonArray list = ProjectStore(dir()).list();
        QCOMPARE(list.size(), 1);
        QCOMPARE(list.at(0).toObject().value(u"title"_s).toString(), u"Harbour Race Dusk"_s);
        QCOMPARE(list.at(0).toObject().value(u"template"_s).toString(), u"racing"_s);
        QCOMPARE(textOf(byName(w, u"shapeTitle"_s)), u"Harbour Race Dusk"_s);
        // the preview starts by itself: with no engine binary it is the still picture, and it says so
        Studio *s = studio(w);
        QVERIFY(waitFor([&] { return s->preview()->state() == PreviewSource::Live; }));
        QCOMPARE(s->preview()->kind(), u"snapshot"_s);
        QCOMPARE(textOf(inShape(w, u"previewState"_s)), u"Still picture"_s);
        // the idea is the first message of the project's own conversation
        QVERIFY(waitFor([&] { return posted().contains(u"@alpha A harbour race at dusk"_s); }));
        QCOMPARE(created().last().toObject().value(u"name"_s).toString(), u"game-harbour-race-dusk"_s);
    }

    void preview_pane_follows_the_runner()
    {
        QImage img(64, 36, QImage::Format_RGB32);
        img.fill(Qt::darkGray);
        const QString frame = dir() + u"/frame.png"_s;
        QVERIFY(img.save(frame));
        qputenv("TAOS_GAME_GODOT", FAKE_GODOT);
        qputenv("FAKE_GODOT_FRAME", frame.toUtf8());
        qputenv("FAKE_GODOT_MODE", "run");
        QVERIFY(ProjectStore(dir()).create(u"Fox"_s, u"runner"_s, QString()).ok);
        QQuickWindow *w = load(QSize(1920, 1080));
        QVERIFY(w);
        Studio *s = studio(w);
        QVERIFY(s->openProject(u"fox"_s));
        QCOMPARE(s->preview()->state(), PreviewSource::Idle);      // nothing runs for a room nobody is looking at
        click(w, byName(w, u"room-shape"_s));
        QVERIFY(waitFor([&] { return s->preview()->state() == PreviewSource::Live; }));
        QCOMPARE(s->preview()->kind(), u"godot"_s);
        QCOMPARE(textOf(inShape(w, u"previewState"_s)), u"Live"_s);
        click(w, inShape(w, u"previewPause"_s));
        QVERIFY(waitFor([&] { return s->preview()->state() == PreviewSource::Paused; }));
        QCOMPARE(textOf(inShape(w, u"previewState"_s)), u"Paused"_s);
        click(w, inShape(w, u"previewResume"_s));
        QVERIFY(waitFor([&] { return s->preview()->state() == PreviewSource::Live; }));
        click(w, inShape(w, u"previewStop"_s));
        QVERIFY(waitFor([&] { return s->preview()->state() == PreviewSource::Idle; }));
        QVERIFY(shown(inShape(w, u"previewStart"_s)));
        // a run that fails shows the engine's own words and offers another try
        qputenv("FAKE_GODOT_MODE", "fail");
        click(w, inShape(w, u"previewStart"_s));
        QVERIFY(waitFor([&] { return s->preview()->state() == PreviewSource::Error; }));
        QVERIFY(shown(inShape(w, u"previewError"_s)));
        QCOMPARE(textOf(inShape(w, u"previewState"_s)), u"Stopped"_s);
        qputenv("FAKE_GODOT_MODE", "run");
        click(w, inShape(w, u"previewRetry"_s));
        QVERIFY(waitFor([&] { return s->preview()->state() == PreviewSource::Live; }));
        s->stopPreview();
    }

    void assets_grid_filters_detail_and_import()
    {
        const ProjectStore store(dir());
        const AssetStore assets(&store);
        QVERIFY(store.create(u"Fox"_s, u"runner"_s, QString()).ok);
        QTemporaryDir outside;
        auto file = [&](const QString &name, const QByteArray &bytes) {
            QFile f(outside.path() + u'/' + name);
            f.open(QIODevice::WriteOnly);
            f.write(bytes);
            return f.fileName();
        };
        QVERIFY(assets.import(u"fox"_s, file(u"Gem.png"_s, "x"), {{u"licence"_s, u"CC-BY-4.0"_s}, {u"author"_s, u"Kay"_s}}).ok);
        QVERIFY(assets.import(u"fox"_s, file(u"Jump.ogg"_s, "x"), {{u"licence"_s, u"CC-BY-SA-4.0"_s}}).ok);
        QVERIFY(assets.import(u"fox"_s, file(u"Sky.png"_s, "x"), {}).ok);
        QQuickWindow *w = load(QSize(1920, 1080));
        QVERIFY(w);
        click(w, byName(w, u"room-assets"_s));
        QVERIFY(waitFor([&] { return shown(byName(w, u"assetsNoProject"_s)); }));     // assets belong to a game
        QVERIFY(studio(w)->openProject(u"fox"_s));
        QVERIFY(waitFor([&] { return allNamed(w, u"asset-"_s).size() == 3; }));
        QVERIFY(waitFor([&] { return shown(byName(w, u"assetsLicenceNote"_s)); }));  // one asset has no licence stated
        QQuickItem *page = findItem(w->contentItem(), [](QQuickItem *i) { return isType(i, "AssetsPage"); });
        QVERIFY(page);
        page->setProperty("kind", u"audio"_s);
        QVERIFY(waitFor([&] { return allNamed(w, u"asset-"_s).size() == 1; }));
        page->setProperty("licenceClass", u"free"_s);
        QVERIFY(waitFor([&] { return shown(byName(w, u"assetsNoMatch"_s)); }));
        page->setProperty("kind", u"all"_s);
        QVERIFY(waitFor([&] { return allNamed(w, u"asset-"_s).size() == 1; }));
        page->setProperty("licenceClass", u"any"_s);
        QVERIFY(waitFor([&] { return allNamed(w, u"asset-"_s).size() == 3; }));

        // detail: the record, beside the grid
        click(w, byName(w, u"asset-gem.png"_s));
        QVERIFY(waitFor([&] { return shown(byName(w, u"assetDetail"_s)); }));
        QCOMPARE(textOf(byName(w, u"panelTitle"_s)), u"Gem"_s);
        QCOMPARE(byName(w, u"detailLicence"_s)->property("label").toString(), u"CC BY 4.0"_s);
        QCOMPARE(int(byName(w, u"assetsPanel"_s)->width()), 400);
        QVERIFY(shown(byName(w, u"assetsGrid"_s)));                                  // the grid stays
        click(w, byName(w, u"panelClose"_s));
        QVERIFY(waitFor([&] { return !shown(byName(w, u"assetsPanel"_s)); }));

        // import: the file the person names, the licence they state
        click(w, byName(w, u"assetsImport"_s));
        QVERIFY(waitFor([&] { return shown(byName(w, u"assetImport"_s)); }));
        QQuickItem *form = byName(w, u"assetImport"_s);
        QVERIFY(!byName(w, u"importAdd"_s)->isEnabled());                            // nothing chosen yet
        const QString src = file(u"Roof Tiles.png"_s, "PNG-bytes");
        form->setProperty("file", QUrl::fromLocalFile(src));
        form->setProperty("licence", u"CC0-1.0"_s);
        QVERIFY(waitFor([&] { return byName(w, u"importAdd"_s)->isEnabled(); }));
        click(w, byName(w, u"importAdd"_s));
        QVERIFY(waitFor([&] { return allNamed(w, u"asset-"_s).size() == 4; }));
        const Outcome added = assets.get(u"fox"_s, u"roof-tiles.png"_s);
        QVERIFY2(added.ok, qPrintable(added.error));
        QCOMPARE(added.value.value(u"licence"_s).toString(), u"CC0-1.0"_s);
        QVERIFY(QFile::exists(src));
        QVERIFY(!shown(byName(w, u"assetsPanel"_s)));
    }

    void assets_create_with_blender_and_without()
    {
        const ProjectStore store(dir());
        QVERIFY(store.create(u"Fox"_s, u"runner"_s, QString()).ok);
        // without Blender: a finished state that says what to do
        {
            QQuickWindow *w = load(QSize(1920, 1080));
            QVERIFY(w);
            QVERIFY(studio(w)->openProject(u"fox"_s));
            w->setProperty("room", u"assets"_s);
            click(w, byName(w, u"assetsCreate"_s));
            QVERIFY(waitFor([&] { return shown(byName(w, u"createInstallBlender"_s)); }));
            QVERIFY(!shown(byName(w, u"createPrompt"_s)));
            QVERIFY(!byName(w, u"installBlender"_s)->isEnabled());                   // the Store page is not there yet
            m_host->unload();
        }
        qputenv("TAOS_GAME_BLENDER", FAKE_BLENDER);
        qputenv("TAOS_GAME_BLENDER_MCP", FAKE_BLENDER_MCP);
        qputenv("FAKE_BLENDER_MODE", "ok");
        QQuickWindow *w = load(QSize(1920, 1080));
        QVERIFY(w);
        Studio *s = studio(w);
        QVERIFY(s->openProject(u"fox"_s));
        w->setProperty("room", u"assets"_s);
        click(w, byName(w, u"assetsCreate"_s));
        QVERIFY(waitFor([&] { return shown(byName(w, u"createPrompt"_s)); }));
        QVERIFY(!shown(byName(w, u"createInstallBlender"_s)));
        QVERIFY(QQmlProperty::write(byName(w, u"createPrompt"_s), u"text"_s, u"an old oil barrel"_s));
        QVERIFY(QQmlProperty::write(byName(w, u"createAssetName"_s), u"text"_s, u"Oil barrel"_s));
        click(w, byName(w, u"createHere"_s));
        // made, and waiting: nothing has joined the game
        QVERIFY(waitFor([&] { return s->assetProposals().size() == 1; }, 15000));
        QCOMPARE(s->assetJob(), u"idle"_s);
        QCOMPARE(s->assets().size(), 0);
        QVERIFY(waitFor([&] { return shown(byName(w, u"waiting-p-1"_s)); }));
        QCOMPARE(s->assetProposals().at(0).toMap().value(u"turntable"_s).toList().size(), 8);
        // accept on the card: it joins the game with its recipe
        QQuickItem *card = byName(w, u"waiting-p-1"_s);
        QQuickItem *accept = findItem(card, [](QQuickItem *i) { return i->objectName() == u"proposalAccept"_s; });
        QMetaObject::invokeMethod(byName(w, u"assetsPanel"_s)->parentItem(), "closePanel");
        QVERIFY(waitFor([&] { return shown(accept); }));
        click(w, accept);
        QVERIFY(waitFor([&] { return s->assets().size() == 1; }));
        QCOMPARE(s->assets().at(0).toMap().value(u"credit"_s).toString(), u"Made with Blender by "_s + qEnvironmentVariable("USER", u"you"_s));
        QCOMPARE(s->assetProposals().size(), 0);
        QVERIFY(byName(w, u"asset-oil-barrel.glb"_s));

        // Blender failing is said in the panel and files nothing
        qputenv("FAKE_BLENDER_MODE", "fail");
        click(w, byName(w, u"assetsCreate"_s));
        QVERIFY(waitFor([&] { return shown(byName(w, u"createPrompt"_s)); }));
        QVERIFY(QQmlProperty::write(byName(w, u"createAssetName"_s), u"text"_s, u"Crate"_s));
        click(w, byName(w, u"createHere"_s));
        QVERIFY(waitFor([&] { return s->assetJob() == u"failed"_s; }, 15000));
        QVERIFY(shown(byName(w, u"createFailed"_s)));
        QCOMPARE(s->assetProposals().size(), 0);

        // the bridge: its licence first, then start and stop
        QCOMPARE(textOf(byName(w, u"bridgeState"_s)), u"Needs your OK"_s);
        QVERIFY(!shown(byName(w, u"bridgeStart"_s)));
        QQuickItem *acceptLicence = byName(w, u"bridgeAccept"_s);
        QMetaObject::invokeMethod(acceptLicence, "clicked");
        QVERIFY(waitFor([&] { return textOf(byName(w, u"bridgeState"_s)) == u"Ready"_s; }));
        QMetaObject::invokeMethod(byName(w, u"bridgeStart"_s), "clicked");
        QVERIFY(waitFor([&] { return s->bridgeRunning(); }));
        QCOMPARE(textOf(byName(w, u"bridgeState"_s)), u"Running"_s);
        QMetaObject::invokeMethod(byName(w, u"bridgeStop"_s), "clicked");
        QVERIFY(waitFor([&] { return !s->bridgeRunning(); }));
    }

    void agent_panel_shows_the_thread_and_accepts_from_the_card()
    {
        const ProjectStore store(dir());
        const AssetStore assets(&store);
        const ProposalStore proposals(&store, &assets);
        QVERIFY(store.create(u"Fox"_s, u"runner"_s, QString()).ok);
        Level after = Level::fromJson(store.get(u"fox"_s).value.value(u"level"_s).toObject());
        const int before = int(after.items.size());
        after.items.append(item("pickup", 4, 9, 1, 1));
        QVERIFY(proposals.create(u"fox"_s, {{u"title"_s, u"One more gem"_s}, {u"agent"_s, u"alpha"_s}, {u"kind"_s, u"level"_s}, {u"level"_s, after.toJson()}}).ok);
        QQuickWindow *w = load(QSize(1920, 1080));
        QVERIFY(w);
        Studio *s = studio(w);
        // no project: the panel says so and the composer is off
        QVERIFY(waitFor([&] { return shown(byName(w, u"agentState-no-project"_s)); }));
        QVERIFY(!byName(w, u"agentComposer"_s)->isEnabled());
        QVERIFY(s->openProject(u"fox"_s));
        QVERIFY(threadOpen(*s));
        QVERIFY(waitFor([&] { return shown(byName(w, u"agentStarters"_s)); }));       // ready, nothing said yet
        say(u"game-fox"_s, u"A gem near the start. taos-game://proposal/fox/p-1"_s);
        QVERIFY(waitFor([&] { return shown(byName(w, u"proposalCard"_s)); }));
        QQuickItem *card = byName(w, u"proposalCard"_s);
        QCOMPARE(textOf(findItem(card, [](QQuickItem *i) { return i->objectName() == u"proposalTitle"_s; })), u"One more gem"_s);
        QCOMPARE(textOf(findItem(card, [](QQuickItem *i) { return i->objectName() == u"proposalState"_s; })), u"Waiting for you"_s);
        // live status while the agent works
        game({{u"thinking"_s, QJsonObject{{u"channel"_s, u"game-fox"_s}, {u"slug"_s, u"alpha"_s}, {u"state"_s, u"start"_s}, {u"phase"_s, u"tool"_s}}}});
        QVERIFY(waitFor([&] { return shown(byName(w, u"agentStatus"_s)); }));
        QVERIFY(textOf(byName(w, u"agentStatusText"_s)).startsWith(u"Alpha"_s));
        // Accept on the card
        click(w, findItem(card, [](QQuickItem *i) { return i->objectName() == u"proposalAccept"_s; }));
        QVERIFY(waitFor([&] { return Level::fromJson(store.get(u"fox"_s).value.value(u"level"_s).toObject()).items.size() == before + 1; }));
        QVERIFY(waitFor([&] { return textOf(findItem(byName(w, u"proposalCard"_s), [](QQuickItem *i) { return i->objectName() == u"proposalState"_s; })) == u"Accepted"_s; }));
        QVERIFY(waitFor([&] { return posted().filter(u"Accepted: One more gem"_s).size() == 1; }));
        // typing and Return sends
        QQuickItem *composer = byName(w, u"agentComposer"_s);
        QVERIFY(composer->isEnabled());
        QVERIFY(QQmlProperty::write(composer, u"text"_s, u"Thanks, now a hazard"_s));
        click(w, byName(w, u"agentSend"_s));
        QVERIFY(waitFor([&] { return posted().contains(u"@alpha Thanks, now a hazard"_s); }));
        QCOMPARE(QQmlProperty::read(composer, u"text"_s).toString(), QString());
    }
};

QTEST_MAIN(TstGameUi)
#include "tst_game_ui.moc"
