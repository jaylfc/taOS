// SPDX-License-Identifier: AGPL-3.0-or-later
// The Agents window in the new look, against the fake controller: one filter menu holds what the pills, the
// device box and the toggle did; the button shows a filter that is on; rows say state and place in words; a
// device group closes; the detail puts activity before the facts, has no empty line and no idle button; and the
// page logs no QML warning at a desktop, a small and a phone size.
#include "apphost.h"

#include <QMetaMethod>
#include <QRegularExpression>

using namespace Qt::StringLiterals;

namespace {
QStringList g_log;
QtMessageHandler g_prev = nullptr;
void catcher(QtMsgType type, const QMessageLogContext &ctx, const QString &msg)
{
    if (type != QtDebugMsg && type != QtInfoMsg)
        g_log << QString::fromUtf8(ctx.file ? ctx.file : "") + u' ' + msg;
    if (g_prev)
        g_prev(type, ctx, msg);
}
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *shown(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
}
void click(QQuickItem *b) { QMetaObject::invokeMethod(b, "clicked"); }
QQuickItem *rowFor(QQuickWindow *w, const QString &agent)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->property("agentName").toString() == agent && i->isVisible(); });
}
QQuickItem *groupFor(QQuickWindow *w, const QString &device)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) {
        return i->objectName() == u"deviceGroup"_s && i->property("title").toString() == device && i->isVisible();
    });
}
qreal sceneY(QQuickItem *i) { return i->mapToScene(QPointF(0, 0)).y(); }
// isSignalConnected is protected; it also sees the onClicked handlers written in QML
struct Peek : QObject {
    using QObject::isSignalConnected;
};
} // namespace

class TstAgentsLook : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;
    QQuickWindow *m_win = nullptr;
    QObject *m_dir = nullptr;

    void open(int width = 1040, int height = 700)
    {
        delete m_host;
        m_host = nullptr;
        m_fake->config({{u"agents"_s, u"seed"_s}, {u"admin"_s, false}, {u"list_fail"_s, 0}});
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.agents"_s);
        QVERIFY(m_host->waitSignedIn());
        m_win = m_host->load(u"qrc:/my.taos.agents/Main.qml"_s);
        QVERIFY(m_win);
        m_win->resize(width, height);
        m_dir = m_win->findChild<QObject *>(u"directory"_s);
        QVERIFY(m_dir);
        QVERIFY(waitFor([this] { return listCount() == 5; }));
    }
    int listCount() { auto *l = byName(m_win, u"agentList"_s); return l ? l->property("count").toInt() : -1; }
    // the side's second round button opens the filter menu
    bool openMenu()
    {
        QQuickItem *b = shown(m_win, u"sideFilter"_s);
        if (!b)
            return false;
        click(b);
        return waitFor([this] { return shown(m_win, u"filterMenu"_s) != nullptr; }, 3000);
    }
    bool choose(const QString &item)
    {
        if (!shown(m_win, u"filterMenu"_s) && !openMenu())
            return false;
        QQuickItem *i = shown(m_win, item);
        if (!i)
            return false;
        click(i);
        return true;
    }
    void select(const QString &agent)
    {
        QMetaObject::invokeMethod(m_win, "open", Q_ARG(QVariant, QVariant(agent)));
        QVERIFY(waitFor([this] { return shown(m_win, u"detailState"_s) != nullptr; }));
    }

private Q_SLOTS:
    void initTestCase()
    {
        g_prev = qInstallMessageHandler(catcher);
        m_fake = new FakeHost;
        QVERIFY(m_fake->ok());
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
        qInstallMessageHandler(g_prev);
    }

    void the_filter_menu_does_what_the_pills_did()
    {
        open();
        QVERIFY2(!shown(m_win, u"deviceFilter"_s), "the device filter sits in the menu, not on the page");
        QVERIFY2(!shown(m_win, u"groupToggle"_s), "the grouping toggle sits in the menu, not on the page");
        QVERIFY2(openMenu(), "the side has no filter button that opens a menu");
        // every state with its count, and the device choice, the grouping and Refresh, all in the one menu
        QVERIFY(shown(m_win, u"stateAll"_s));
        QVERIFY(shown(m_win, u"stateAll"_s)->property("text").toString().contains(u"5"_s));
        QVERIFY(shown(m_win, u"state_running"_s)->property("text").toString().contains(u"2"_s));
        QVERIFY(shown(m_win, u"state_paused"_s)->property("text").toString().contains(u"1"_s));
        QVERIFY(shown(m_win, u"state_stopped"_s));
        QVERIFY(shown(m_win, u"state_error"_s));
        QVERIFY(shown(m_win, u"deviceFilter"_s));
        QVERIFY(shown(m_win, u"groupToggle"_s));
        QVERIFY(shown(m_win, u"refreshButton"_s));

        QVERIFY(choose(u"state_running"_s));
        QVERIFY(waitFor([this] { return listCount() == 2; }));
        QCOMPARE(m_dir->property("stateFilter").toString(), u"running"_s);
        QVERIFY(choose(u"stateAll"_s));
        QVERIFY(waitFor([this] { return listCount() == 5; }));
        QCOMPARE(m_dir->property("stateFilter").toString(), QString());

        QVERIFY(choose(u"device_pixel"_s));
        QVERIFY(waitFor([this] { return listCount() == 2; }));
        QCOMPARE(m_dir->property("deviceFilter").toString(), u"pixel"_s);
        QVERIFY(choose(u"device_all"_s));
        QVERIFY(waitFor([this] { return listCount() == 5; }));

        QVERIFY(choose(u"groupToggle"_s));
        QVERIFY(m_dir->property("groupByDevice").toBool());
        QVERIFY(choose(u"groupToggle"_s));
        QVERIFY(!m_dir->property("groupByDevice").toBool());
        QVERIFY(choose(u"refreshButton"_s));
        QVERIFY(waitFor([this] { return !shown(m_win, u"filterMenu"_s); }));
        QCOMPARE(listCount(), 5);
    }

    void a_filter_that_is_on_is_seen_on_the_button()
    {
        open();
        QQuickItem *b = shown(m_win, u"sideFilter"_s);
        QVERIFY2(b, "the side has no filter button");
        QVERIFY(!b->property("primary").toBool());
        QVERIFY(openMenu());
        QVERIFY2(!shown(m_win, u"clearFilters"_s), "nothing to clear while no filter is on");
        QVERIFY(choose(u"state_paused"_s));
        QVERIFY(waitFor([&] { return b->property("primary").toBool(); }));
        // in words too, never the colour alone
        QVERIFY2(b->property("accessibleName").toString().contains(u"Paused"_s), qPrintable(b->property("accessibleName").toString()));
        m_dir->setProperty("stateFilter", QString());
        m_dir->setProperty("deviceFilter", u"pixel"_s);
        QVERIFY(waitFor([&] { return b->property("primary").toBool(); }));
        QVERIFY(b->property("accessibleName").toString().contains(u"pixel"_s));
        QVERIFY(choose(u"clearFilters"_s));
        QVERIFY(waitFor([this] { return listCount() == 5; }));
        QCOMPARE(m_dir->property("deviceFilter").toString(), QString());
        QVERIFY(!b->property("primary").toBool());
    }

    void rows_say_state_and_place_in_words()
    {
        open();
        QVERIFY(waitFor([this] { return rowFor(m_win, u"builder"_s) != nullptr; }));
        QCOMPARE(rowFor(m_win, u"scribe"_s)->property("status").toString(), u"Paused on pixel"_s);
        QCOMPARE(rowFor(m_win, u"courier"_s)->property("status").toString(), u"Running on pixel"_s);
        QCOMPARE(rowFor(m_win, u"researcher"_s)->property("status").toString(), u"Running on this device"_s);
        auto *off = rowFor(m_win, u"builder"_s);
        QVERIFY2(off->property("status").toString().startsWith(u"Stopped on ghost-box"_s), qPrintable(off->property("status").toString()));
        QVERIFY(off->property("offline").toBool());
        auto *bad = rowFor(m_win, u"analyst"_s);
        QVERIFY(bad->property("status").toString().startsWith(u"Error"_s));
        QVERIFY(bad->property("problem").toBool());
        QVERIFY(!rowFor(m_win, u"courier"_s)->property("problem").toBool());
        QVERIFY(!rowFor(m_win, u"courier"_s)->property("attention").toBool());
        // no time at the right: the list has none, and nothing is made up
        for (const QString &a : {u"scribe"_s, u"courier"_s, u"researcher"_s, u"builder"_s, u"analyst"_s})
            QCOMPARE(rowFor(m_win, a)->property("time").toString(), QString());
        // the built-in agent is a row like the others, first
        auto *taos = shown(m_win, u"taosAgentRow"_s);
        QVERIFY(taos);
        QCOMPARE(taos->property("status").toString(), u"Running on this device"_s);
        QVERIFY(sceneY(taos) < sceneY(rowFor(m_win, u"researcher"_s)));
        QVERIFY(sceneY(taos) < sceneY(rowFor(m_win, u"analyst"_s)));
    }

    void a_closed_device_group_hides_its_rows()
    {
        open();
        QVERIFY2(!shown(m_win, u"deviceGroup"_s), "no group header while grouping is off");
        m_dir->setProperty("groupByDevice", true);
        QVERIFY(waitFor([this] { return groupFor(m_win, u"pixel"_s) != nullptr; }));
        QQuickItem *pixel = groupFor(m_win, u"pixel"_s);
        QCOMPARE(pixel->property("count").toInt(), 2);
        QVERIFY(groupFor(m_win, u"This device"_s));
        QCOMPARE(groupFor(m_win, u"This device"_s)->property("count").toInt(), 2);
        click(pixel);
        QVERIFY(waitFor([this] { return !rowFor(m_win, u"scribe"_s) && !rowFor(m_win, u"courier"_s); }));
        QVERIFY(rowFor(m_win, u"researcher"_s));
        QVERIFY(groupFor(m_win, u"pixel"_s)); // the header stays, so it can be opened again
        click(groupFor(m_win, u"pixel"_s));
        QVERIFY(waitFor([this] { return rowFor(m_win, u"scribe"_s) && rowFor(m_win, u"courier"_s); }));
        m_dir->setProperty("groupByDevice", false);
        QVERIFY(waitFor([this] { return !shown(m_win, u"deviceGroup"_s); }));
    }

    void the_keyboard_walks_the_list_and_the_menu()
    {
        open();
        m_win->requestActivate();
        QVERIFY(QTest::qWaitForWindowActive(m_win));
        auto selected = [this] { return m_win->property("selected").toString(); };
        // Ctrl+F to the search box, Down into the list, Down again, Return chooses
        QTest::keyClick(m_win, Qt::Key_F, Qt::ControlModifier);
        QVERIFY(byName(m_win, u"searchField"_s)->hasActiveFocus());
        // Escape empties the box, and the list is whole again
        for (const Qt::Key key : {Qt::Key_C, Qt::Key_O, Qt::Key_U})
            QTest::keyClick(m_win, key);
        QCOMPARE(m_dir->property("filterText").toString(), u"cou"_s);
        QTest::keyClick(m_win, Qt::Key_Escape);
        QCOMPARE(byName(m_win, u"searchField"_s)->property("text").toString(), QString());
        QCOMPARE(m_dir->property("filterText").toString(), QString());
        QTest::keyClick(m_win, Qt::Key_Down);
        QTest::keyClick(m_win, Qt::Key_Down);
        QTest::keyClick(m_win, Qt::Key_Return);
        QCOMPARE(selected(), u"builder"_s);
        QTest::keyClick(m_win, Qt::Key_Up);
        QTest::keyClick(m_win, Qt::Key_Return);
        QCOMPARE(selected(), u"analyst"_s);
        // the rows of a closed group are stepped over
        m_dir->setProperty("groupByDevice", true);
        QVERIFY(waitFor([this] { return groupFor(m_win, u"ghost-box"_s) != nullptr; }));
        click(groupFor(m_win, u"ghost-box"_s));
        rowFor(m_win, u"researcher"_s)->forceActiveFocus(Qt::TabFocusReason);
        click(rowFor(m_win, u"researcher"_s));
        QTest::keyClick(m_win, Qt::Key_Down);
        QTest::keyClick(m_win, Qt::Key_Return);
        QCOMPARE(selected(), u"courier"_s);
        // the menu: Down moves, Return chooses, Escape closes
        QVERIFY(openMenu());
        // the first line has the focus once the menu has faded in
        QVERIFY(waitFor([this] { return shown(m_win, u"stateAll"_s)->hasActiveFocus(); }));
        QTest::keyClick(m_win, Qt::Key_Down);
        QTest::keyClick(m_win, Qt::Key_Return);
        QVERIFY(waitFor([this] { return m_dir->property("stateFilter").toString() == u"running"_s; }));
        QVERIFY(waitFor([this] { return !shown(m_win, u"filterMenu"_s); }));
        QVERIFY(openMenu());
        QVERIFY(waitFor([this] { return shown(m_win, u"stateAll"_s)->hasActiveFocus(); }));
        QTest::keyClick(m_win, Qt::Key_Escape);
        QVERIFY(waitFor([this] { return !shown(m_win, u"filterMenu"_s); }));
        QCOMPARE(m_dir->property("stateFilter").toString(), u"running"_s);
    }

    void activity_comes_before_the_facts()
    {
        open();
        select(u"researcher"_s);
        QVERIFY(waitFor([this] { return shown(m_win, u"activityLine"_s) != nullptr; }));
        QQuickItem *heading = shown(m_win, u"activityHeading"_s);
        QQuickItem *facts = shown(m_win, u"facts"_s);
        QVERIFY(heading && facts);
        QVERIFY2(sceneY(heading) < sceneY(facts), "Recent activity must come before the facts");
        const auto lines = findItems(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"activityLine"_s && i->isVisible(); });
        QCOMPARE(lines.size(), 2);
        for (QQuickItem *l : lines) {
            QVERIFY(sceneY(l) < sceneY(facts));
            QVERIFY2(!l->property("timeText").toString().isEmpty(), "every activity line has its time at the left");
        }
    }

    // the kinds the controller can record, read from where it defines them
    static QStringList traceKinds()
    {
        QFile f(QStringLiteral(TRACE_STORE_PY));
        if (!f.open(QIODevice::ReadOnly))
            return {};
        const QString src = QString::fromUtf8(f.readAll());
        const qsizetype from = src.indexOf(u"VALID_KINDS = frozenset({"_s);
        const qsizetype to = src.indexOf(u"})"_s, from);
        if (from < 0 || to < 0)
            return {};
        QString block = src.mid(from, to - from);
        block.remove(QRegularExpression(u"#[^\n]*"_s));
        QStringList out;
        auto it = QRegularExpression(u"\"([a-z_]+)\""_s).globalMatch(block);
        while (it.hasNext())
            out << it.next().captured(1);
        return out;
    }

    void activity_is_in_plain_words()
    {
        const QStringList kinds = traceKinds();
        QVERIFY2(kinds.size() >= 14, "VALID_KINDS was not read");
        open();
        QJsonArray events;
        const double now = double(QDateTime::currentSecsSinceEpoch());
        for (const QString &kind : kinds + QStringList{u"brand_new_kind"_s})
            events.append(QJsonObject{{u"id"_s, kind}, {u"kind"_s, kind}, {u"created_at"_s, now - 60 * events.size()}});
        m_fake->config({{u"trace"_s, events}});
        select(u"researcher"_s);
        auto lines = [this] {
            return findItems(m_win->contentItem(), [](QQuickItem *i) { return i->objectName() == u"activityLine"_s && i->isVisible(); });
        };
        QVERIFY(waitFor([&] { return lines().size() == kinds.size() + 1; }));
        const auto shownLines = lines();
        QStringList said;
        for (int i = 0; i < kinds.size(); ++i) {
            const QString words = shownLines[i]->property("words").toString();
            QVERIFY2(!words.isEmpty() && words != kinds[i] && !words.contains(u'_'), qPrintable(u"no words for "_s + kinds[i]));
            said << words;
        }
        said.removeDuplicates();
        QCOMPARE(said.size(), kinds.size()); // no two kinds read the same
        QCOMPARE(shownLines.last()->property("words").toString(), u"brand_new_kind"_s);
    }

    void no_uptime_line()
    {
        open();
        select(u"researcher"_s);
        QQuickItem *facts = shown(m_win, u"facts"_s);
        QVERIFY(facts);
        QVERIFY(waitFor([&] { return !facts->property("items").toList().isEmpty(); }));
        for (const QVariant &v : facts->property("items").toList())
            QVERIFY2(v.toMap().value(u"label"_s).toString() != u"Uptime"_s, "a line that never says anything is noise");
        QVERIFY(!findItem(m_win->contentItem(), [](QQuickItem *i) {
            return i->isVisible() && i->property("text").toString().contains(u"Not reported by the controller"_s);
        }));
    }

    void no_button_without_an_action()
    {
        open();
        select(u"researcher"_s);
        QVERIFY(openMenu());
        const auto buttons = findItems(m_win->contentItem(), [](QQuickItem *i) {
            return i->isVisible() && i->inherits("QQuickAbstractButton");
        });
        QVERIFY(buttons.size() > 10);
        QStringList idle;
        for (QQuickItem *b : buttons) {
            const int idx = b->metaObject()->indexOfSignal("clicked()");
            if (idx < 0 || !(b->*&Peek::isSignalConnected)(b->metaObject()->method(idx)))
                idle << (b->objectName() + u" \""_s + b->property("text").toString() + u'"');
        }
        QVERIFY2(idle.isEmpty(), qPrintable(u"buttons that do nothing: "_s + idle.join(u", "_s)));
        // no Session, Organise, tabs or labels: nothing is behind them yet
        for (const QString &word : {u"Session"_s, u"Organise"_s, u"Permissions"_s, u"Settings"_s})
            QVERIFY2(!findItem(m_win->contentItem(), [&](QQuickItem *i) { return i->isVisible() && i->property("text").toString() == word; }),
                     qPrintable(word));
    }

    void no_qml_warnings_on_the_page_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("1240") << 1240 << 800;
        QTest::newRow("1040") << 1040 << 700;
        QTest::newRow("390") << 390 << 844;
    }
    void no_qml_warnings_on_the_page()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        g_log.clear();
        open(width, height);
        QVERIFY(openMenu());
        QVERIFY(choose(u"groupToggle"_s));
        QTest::qWait(200);
        select(u"researcher"_s);
        QVERIFY(waitFor([this] { return shown(m_win, u"activityLine"_s) != nullptr; }));
        select(u"builder"_s);
        QTest::qWait(300);
        QStringList bad;
        for (const QString &l : std::as_const(g_log))
            if (l.contains(u".qml"_s) || l.contains(u"qrc:"_s) || l.contains(u"no glyph named"_s) || l.contains(u"RoundButton:"_s))
                bad << l;
        QVERIFY2(bad.isEmpty(), qPrintable(bad.join(u"\n"_s)));
    }
};

QTEST_MAIN(TstAgentsLook)
#include "tst_agents_look.moc"
