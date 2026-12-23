// SPDX-License-Identifier: AGPL-3.0-or-later
// The tab shell of the Projects app against the fake controller: only ready tabs show, switching keeps the board,
// the More menu, the phone pill row, the launch flags, the tab memory and the project context. The shipped tabs are
// all unready, so the tests swap in a registry of their own with tiny pages.
// With TAOS_SHELL_SHOTS=<dir> the shell with several tabs is also saved as pictures. The test sets no theme, so they
// show the built-in dark colours; tests/shots.sh takes dark and light from the real app.
#include <QAbstractItemModel>
#include <QAccessible>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QPointer>
#include <QRegularExpression>
#include <QTemporaryDir>

#include "shellhelpers.h"

using namespace Qt::StringLiterals;

class TstProjectsShell : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache, m_tmp;

    void control(const QJsonObject &o) { httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact)); }
    QObject *named(QQuickWindow *w, const char *name) { return w->findChild<QObject *>(QLatin1StringView(name), Qt::FindChildrenRecursively); }
    QObject *engineOf(QQuickWindow *w) { return named(w, "engine"); }
    QObject *registry(QQuickWindow *w) { return named(w, "tabRegistry"); }
    QObject *context(QQuickWindow *w) { return named(w, "projectContext"); }
    QString current(QQuickWindow *w) { return registry(w) ? registry(w)->property("currentId").toString() : QString(); }
    QStringList ids(QQuickWindow *w) { return registry(w) ? registry(w)->property("ids").toStringList() : QStringList(); }
    void select(QQuickWindow *w, const QString &project) { QMetaObject::invokeMethod(engineOf(w), "selectProject", Q_ARG(QString, project)); }
    void launch(const QStringList &args) { g_currentContext->announceActivation(args); }

    QQuickWindow *open(int width, int height)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = engineOf(w);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        return w;
    }
    // A registry of the test's own: every id in `ready` is a ready tab with a page that shows its own name.
    bool useTabs(QQuickWindow *w, const QStringList &ready, const QStringList &unready = {})
    {
        QObject *reg = registry(w);
        if (!reg)
            return false;
        QVariantList all;
        for (const QString &id : ready + unready) {
            const QString page = m_tmp.filePath(id + u"Page.qml"_s);
            QFile f(page);
            if (!f.open(QIODevice::WriteOnly))
                return false;
            f.write(u"import QtQuick\nimport Taos.Apps 1.0\nRectangle {\n"
                    "  required property var context; required property var board; required property bool narrow\n"
                    "  required property bool mid; required property bool active; required property var startupArgs\n"
                    "  objectName: \"testPage-%1\"; color: \"transparent\"\n"
                    "  EmptyState { anchors.centerIn: parent; glyph: \"info\"; title: \"%2\"; detail: \"A test page.\" }\n}\n"_s
                        .arg(id, id.left(1).toUpper() + id.mid(1)).toUtf8());
            f.close();
            QQmlComponent c(qmlEngine(w));
            c.setData(u"import QtQml\nQtObject { readonly property string id: \"%1\"; property string title: \"%2\"; property string glyph: \"info\";"
                      " property int order: %3; property bool ready: %4; property url page: \"%5\" }"_s
                          .arg(id, id.left(1).toUpper() + id.mid(1))
                          .arg((kAll.indexOf(id) + 1) * 10)
                          .arg(ready.contains(id) ? u"true"_s : u"false"_s, QUrl::fromLocalFile(page).toString())
                          .toUtf8(),
                      QUrl());
            QObject *o = c.create();
            if (!o) {
                qWarning() << c.errorString();
                return false;
            }
            o->setParent(reg);
            QQmlEngine::setObjectOwnership(o, QQmlEngine::CppOwnership);
            all << QVariant::fromValue(o);
        }
        return reg->setProperty("all", all);
    }
    QQuickItem *tab(QQuickWindow *w, const QString &id) { return shown(w, u"tab-"_s + id); }
    void clickTab(QQuickWindow *w, const QString &id)
    {
        QQuickItem *t = steady(w, {u"tab-"_s + id, u"pill-"_s + id});
        QVERIFY2(t, qPrintable(u"no tab "_s + id));
        clickItem(w, t);
        QVERIFY(waitFor([&] { return current(w) == id; }));
    }
    void shot(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_SHELL_SHOTS");
        if (dir.isEmpty())
            return;
        QDir().mkpath(dir);
        w->grabWindow().save(dir + u'/' + name + u".png"_s);
    }

    QJsonArray reqs() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"reqs"_s).toArray(); }
    int projectRows(QQuickWindow *w)
    {
        auto *m = qobject_cast<QAbstractItemModel *>(engineOf(w)->property("projects").value<QObject *>());
        return m ? m->rowCount() : -1;
    }
    bool signIn()
    {
        m_host->session().signIn(u"alex"_s, u"hunter2-secret-pw"_s);
        return m_host->waitSignedIn();
    }
    // nothing of the person who was signed in is left in the window
    void verifyForgotten(QQuickWindow *w)
    {
        QObject *c = context(w), *e = engineOf(w);
        QVERIFY(waitFor([&] { return c->property("projectId").toString().isEmpty(); }));
        for (const char *p : {"slug", "name", "description", "status", "leadMemberId", "elementId", "elementSlug"})
            QCOMPARE(c->property(p).toString(), QString());
        QCOMPARE(c->property("state").toString(), u"none"_s);
        QCOMPARE(c->property("startupArgs").toStringList(), QStringList());
        QCOMPARE(e->property("selectedProjectId").toString(), QString());
        QCOMPARE(e->property("selectedProjectName").toString(), QString());
        QCOMPARE(e->property("selectedCardId").toString(), QString());
        QCOMPARE(e->property("selected").toMap(), QVariantMap());
        QCOMPARE(e->property("filterSearch").toString(), QString());
        QCOMPARE(e->property("currentUserId").toString(), QString());
        QCOMPARE(projectRows(w), 0);
        QCOMPARE(e->property("totalCount").toInt(), 0);
        QCOMPARE(e->property("readyCount").toInt(), 0);
        QObject *panel = named(w, "membersPanel");
        QCOMPARE(panel->property("projectId").toString(), QString());
        QVERIFY(waitFor([&] { return !panel->property("visible").toBool(); }));
        QCOMPARE(named(w, "membersEngine")->property("members").toList().size(), 0);
        QCOMPARE(current(w), u"board"_s);
        QCOMPARE(QDir(m_cache.path()).entryList({u"*.json"_s}, QDir::Files), QStringList());
    }
    // a button of the phone's bottom bar, by the name a screen reader hears
    QQuickItem *section(QQuickWindow *w, const QString &name)
    {
        QQuickItem *bar = shown(w, u"phoneTabs"_s);
        return findItem(bar, [&](QQuickItem *i) {
            QAccessibleInterface *a = QAccessible::queryAccessibleInterface(i);
            return a && a->role() == QAccessible::PageTab && a->text(QAccessible::Name) == name;
        });
    }

private Q_SLOTS:
    void initTestCase()
    {
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        // a tab fake of the kind later cards add, to prove the plug-in hooks of the fake controller
        QDir().mkpath(m_tmp.filePath(u"plug/tests"_s));
        QFile f(m_tmp.filePath(u"plug/tests/fake_shellprobe.py"_s));
        QVERIFY(f.open(QIODevice::WriteOnly));
        // "mine" gives the project list of a second person, so that signing in again is somebody else
        f.write("state = {'seeds': 0, 'knob': None}\n"
                "other = {'mine': None}\n"
                "def seed():\n    state['seeds'] += 1\n    state['knob'] = None\n    other['mine'] = None\n"
                "def handle(handler, verb, path, query, body):\n"
                "    if other['mine'] and verb == 'GET' and path == '/api/projects':\n"
                "        handler.send_json({'items': other['mine']})\n        return True\n"
                "    if 'probe' not in path:\n        return False\n"
                "    handler.send_json({'verb': verb, 'path': path, 'body': body})\n    return True\n"
                "def control(body):\n    if 'probe' in body:\n        state['knob'] = body['probe']\n"
                "    if 'mine' in body:\n        other['mine'] = body['mine']\n"
                "def stats():\n    return {'probe': dict(state)}\n");
        f.close();
        qputenv("TAOS_PROJECTS_FAKE_PLUGINS", m_tmp.filePath(u"plug"_s).toUtf8());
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
        m_host->unload();
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}, {u"delay_ms"_s, 0}, {u"fail_next"_s, QJsonValue()}});
        if (m_host->session().state() != Taos::Session::SignedIn)
            QVERIFY(signIn());
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files))
            QFile::remove(m_cache.path() + u'/' + f);
    }

    // whichever tabs are ready by now: Board is there, and exactly the ready ones beside it
    void board_is_always_there_and_only_ready_tabs_show()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY2(registry(w), "no tab registry");
        const QVariantList all = registry(w)->property("all").toList();
        QCOMPARE(all.size(), 12);
        QStringList expected{u"board"_s};
        for (const QVariant &v : all) {
            auto *info = v.value<QObject *>();
            if (info->property("ready").toBool())
                expected << info->property("id").toString();
        }
        QStringList got = ids(w);
        got.sort();
        expected.sort();
        QCOMPARE(got, expected);
        QVERIFY(waitFor([&] { return ids(w).size() > 0 && steady(w, {u"tab-board"_s, u"tabMore"_s}) != nullptr; }));
        if (expected.size() == 1)
            QVERIFY(!shown(w, u"tabMore"_s));
        QVERIFY(QMetaObject::invokeMethod(registry(w), "show", Q_ARG(QVariant, u"board"_s)));
        QVERIFY(waitFor([&] { return shown(w, u"toolbar"_s) != nullptr; }));
    }

    void only_ready_tabs_show_and_overview_goes_first()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s, u"overview"_s, u"lists"_s}, {u"notes"_s}));
        QCOMPARE(ids(w), (QStringList{u"overview"_s, u"board"_s, u"files"_s, u"lists"_s}));
        QVERIFY(waitFor([&] { return tab(w, u"files"_s) && tab(w, u"lists"_s) && tab(w, u"overview"_s); }));
        QVERIFY(!byName(w, u"tab-notes"_s));
        QVERIFY(useTabs(w, {u"files"_s}));
        QCOMPARE(ids(w), (QStringList{u"board"_s, u"files"_s}));
    }

    void switching_tabs_keeps_the_board_and_loads_pages_lazily()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s, u"lists"_s}));
        QObject *e = engineOf(w);
        QObject *m = e->property("readyModel").value<QObject *>();
        QString card;
        QMetaObject::invokeMethod(m, "idAt", Q_RETURN_ARG(QString, card), Q_ARG(int, 0));
        QMetaObject::invokeMethod(e, "selectCard", Q_ARG(QString, card));
        QVERIFY(waitFor([&] { return shown(w, u"cardInspector"_s) != nullptr; }));
        QMetaObject::invokeMethod(e, "setSearch", Q_ARG(QString, u"e"_s));
        QVERIFY(!byName(w, u"testPage-files"_s));
        clickTab(w, u"files"_s);
        QQuickItem *page = nullptr;
        QVERIFY(waitFor([&] { page = byName(w, u"testPage-files"_s); return page != nullptr; }));
        QVERIFY(!byName(w, u"testPage-lists"_s));
        QCOMPARE(page->property("active").toBool(), true);
        QCOMPARE(page->property("narrow").toBool(), false);
        QCOMPARE(page->property("mid").toBool(), false);
        QCOMPARE(page->property("board").value<QObject *>(), e);
        QCOMPARE(page->property("context").value<QObject *>(), context(w));
        QVERIFY(waitFor([&] { return !shown(w, u"toolbar"_s) && !shown(w, u"cardInspector"_s) && !shown(w, u"board"_s); }));
        QVERIFY(waitFor([&] { return shown(w, u"membersButton"_s) != nullptr; }));
        clickTab(w, u"lists"_s);
        QVERIFY(waitFor([&] { return byName(w, u"testPage-lists"_s) != nullptr; }));
        QCOMPARE(page->property("active").toBool(), false);
        clickTab(w, u"board"_s);
        QVERIFY(waitFor([&] { return shown(w, u"toolbar"_s) && shown(w, u"cardInspector"_s) && shown(w, u"board"_s); }));
        QCOMPARE(e->property("selectedCardId").toString(), card);
        QCOMPARE(e->property("filterSearch").toString(), u"e"_s);
        QCOMPARE(byName(w, u"testPage-files"_s), page); // kept, not rebuilt
    }

    void board_keys_are_quiet_on_another_tab()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s}));
        QVERIFY(waitFor([&] { return w->isActive(); }));
        QTest::keyClick(w, Qt::Key_PageDown, Qt::ControlModifier);
        QVERIFY(waitFor([&] { return current(w) == u"files"_s && byName(w, u"testPage-files"_s); }));
        QObject *e = engineOf(w);
        const int progress = e->property("progressCount").toInt();
        for (Qt::Key k : {Qt::Key_Down, Qt::Key_Return, Qt::Key_C, Qt::Key_N})
            QTest::keyClick(w, k);
        QTest::qWait(300);
        QCOMPARE(e->property("selectedCardId").toString(), QString());
        QCOMPARE(e->property("progressCount").toInt(), progress);
        QObject *dialog = named(w, "newCardPopup");
        QVERIFY(dialog && !dialog->property("visible").toBool());
    }

    void keyboard_moves_between_tabs()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s, u"lists"_s}));
        QVERIFY(waitFor([&] { return w->isActive(); }));
        QTest::keyClick(w, Qt::Key_PageDown, Qt::ControlModifier);
        QCOMPARE(current(w), u"files"_s);
        QTest::keyClick(w, Qt::Key_PageDown, Qt::ControlModifier);
        QCOMPARE(current(w), u"lists"_s);
        QTest::keyClick(w, Qt::Key_PageDown, Qt::ControlModifier);
        QCOMPARE(current(w), u"board"_s);
        QTest::keyClick(w, Qt::Key_PageUp, Qt::ControlModifier);
        QCOMPARE(current(w), u"lists"_s);
        QTest::keyClick(w, Qt::Key_1, Qt::ControlModifier);
        QCOMPARE(current(w), u"board"_s);
        QTest::keyClick(w, Qt::Key_2, Qt::ControlModifier);
        QCOMPARE(current(w), u"files"_s);
        QTest::keyClick(w, Qt::Key_9, Qt::ControlModifier); // no ninth tab: stays
        QCOMPARE(current(w), u"files"_s);
        // arrows on the strip itself
        QQuickItem *strip = shown(w, u"tabStrip"_s);
        QVERIFY(strip);
        strip->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(w, Qt::Key_Right);
        QCOMPARE(current(w), u"lists"_s);
        QTest::keyClick(w, Qt::Key_Left);
        QCOMPARE(current(w), u"files"_s);
        QVERIFY(strip->hasActiveFocus() || strip->property("activeFocus").toBool());
        QAccessibleInterface *a = QAccessible::queryAccessibleInterface(strip);
        QVERIFY(a);
        QCOMPARE(a->role(), QAccessible::PageTabList);
        QAccessibleInterface *t = QAccessible::queryAccessibleInterface(tab(w, u"files"_s));
        QVERIFY(t);
        QCOMPARE(t->role(), QAccessible::PageTab);
        QCOMPARE(t->text(QAccessible::Name), u"Files"_s);
        QVERIFY(t->state().checked);
    }

    void tabs_that_do_not_fit_go_into_more()
    {
        QQuickWindow *w = open(800, 900);
        QVERIFY(w);
        QVERIFY(useTabs(w, kAll));
        QVERIFY(waitFor([&] { return shown(w, u"tabMore"_s) != nullptr; }));
        QQuickItem *strip = shown(w, u"tabStrip"_s);
        const QStringList over = strip->property("overflowIds").toStringList();
        QVERIFY(!over.isEmpty());
        int inStrip = 0;
        for (const QString &id : ids(w))
            if (QQuickItem *t = tab(w, id)) {
                ++inStrip;
                QVERIFY(!over.contains(id));
                QVERIFY(t->mapToScene(QPointF(t->width(), 0)).x() <= w->width());
            }
        QCOMPARE(inStrip + over.size(), ids(w).size());
        shot(w, u"mid-more-closed"_s);
        QQuickItem *button = steady(w, {u"tabMore"_s});
        QVERIFY(button);
        clickItem(w, button);
        QQuickItem *item = steady(w, {u"moreItem-"_s + over.last()});
        QVERIFY(item);
        shot(w, u"mid-more-open"_s);
        clickItem(w, item);
        QVERIFY(waitFor([&] { return current(w) == over.last(); }));
        // the chosen tab is then in the strip, marked
        QVERIFY(waitFor([&] { return tab(w, over.last()) != nullptr; }));
        // and by keyboard alone: open More, arrow down, Return
        const QStringList now = strip->property("overflowIds").toStringList();
        QQuickItem *more = steady(w, {u"tabMore"_s});
        QVERIFY(more);
        more->setFocus(false); // the click above left it the focus, without a ring
        more->forceActiveFocus(Qt::TabFocusReason);
        QVERIFY(more->property("visualFocus").toBool());
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY(waitFor([&] { return shown(w, u"moreItem-"_s + now.first()) != nullptr; }));
        QVERIFY(waitFor([&] { return w->activeFocusItem() && w->activeFocusItem()->objectName() == u"moreItem-"_s + now.first(); }));
        QTest::keyClick(w, Qt::Key_Down);
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY(waitFor([&] { return current(w) == now.at(1); }));
        w->resize(1920, 1080);
        QVERIFY(waitFor([&] { return !shown(w, u"tabMore"_s); }));
        for (const QString &id : ids(w))
            QVERIFY(tab(w, id));
    }

    void the_phone_has_a_pill_row_under_the_project_name()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY(w);
        QVERIFY(useTabs(w, kAll));
        QQuickItem *pills = nullptr;
        QVERIFY(waitFor([&] { pills = shown(w, u"tabPills"_s); return pills != nullptr; }));
        QVERIFY(pills->width() <= w->width());
        QCOMPARE(current(w), u"overview"_s);
        for (const QString &id : ids(w)) {
            QQuickItem *p = byName(w, u"pill-"_s + id);
            QVERIFY2(p, qPrintable(u"no pill "_s + id));
            QVERIFY(p->height() >= 44);
        }
        QQuickItem *title = shown(w, u"projectTitle"_s);
        QVERIFY(title && pills->mapToScene(QPointF()).y() >= title->mapToScene(QPointF(0, title->height())).y());
        QQuickItem *bar = shown(w, u"phoneTabs"_s);
        QVERIFY(bar);
        QCOMPARE(bar->property("model").toList().size(), 3);
        clickTab(w, u"files"_s);
        QQuickItem *page = nullptr;
        QVERIFY(waitFor([&] { page = byName(w, u"testPage-files"_s); return page && page->property("active").toBool(); }));
        QCOMPARE(page->property("narrow").toBool(), true);
        QVERIFY(!shown(w, u"phoneNewCard"_s) && !shown(w, u"phoneFilterButton"_s));
        QVERIFY(shown(w, u"phoneMembersButton"_s));
        clickTab(w, u"board"_s);
        QVERIFY(waitFor([&] { return shown(w, u"phoneNewCard"_s) != nullptr; }));
        // a pill further along is scrolled into view when it is picked by keyboard
        QTest::keyClick(w, Qt::Key_PageUp, Qt::ControlModifier);
        QTest::keyClick(w, Qt::Key_PageUp, Qt::ControlModifier);
        QCOMPARE(current(w), u"timeline"_s);
        QVERIFY(waitFor([&] {
            QQuickItem *p = byName(w, u"pill-timeline"_s);
            return p && p->mapToScene(QPointF(p->width(), 0)).x() <= w->width() + 1 && p->mapToScene(QPointF()).x() >= -1;
        }));
        // My work has no project, so no pills
        select(w, u"__mine__"_s);
        QVERIFY(waitFor([&] { return !shown(w, u"tabPills"_s) && current(w) == u"board"_s; }));
    }

    void each_project_remembers_its_tab()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s, u"lists"_s}));
        clickTab(w, u"files"_s);
        select(w, u"prj-site"_s);
        QVERIFY(waitFor([&] { return current(w) == u"board"_s; }));
        clickTab(w, u"lists"_s);
        select(w, u"prj-taos"_s);
        QVERIFY(waitFor([&] { return current(w) == u"files"_s; }));
        select(w, u"prj-site"_s);
        QVERIFY(waitFor([&] { return current(w) == u"lists"_s; }));
        // and over a restart
        w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s, u"lists"_s}));
        select(w, u"prj-empty"_s);
        select(w, u"prj-site"_s);
        QVERIFY(waitFor([&] { return current(w) == u"lists"_s; }));
    }

    void launch_flags_pick_the_tab()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s, u"lists"_s, u"overview"_s}, {u"notes"_s}));
        select(w, u"prj-site"_s);
        QVERIFY(waitFor([&] { return current(w) == u"overview"_s; })); // the default when it is ready
        launch({u"--tab"_s, u"lists"_s});
        QCOMPARE(current(w), u"lists"_s);
        QTest::ignoreMessage(QtWarningMsg, QRegularExpression(u"tab \"notes\" is not available"_s));
        launch({u"--tab=notes"_s});
        QCOMPARE(current(w), u"overview"_s);
        QTest::ignoreMessage(QtWarningMsg, QRegularExpression(u"tab \"nonsense\" is not available"_s));
        launch({u"--tab"_s, u"nonsense"_s});
        QCOMPARE(current(w), u"overview"_s);
        launch({u"--file"_s, u"docs/plan.md"_s});
        QCOMPARE(current(w), u"files"_s);
        QQuickItem *page = nullptr;
        QVERIFY(waitFor([&] { page = byName(w, u"testPage-files"_s); return page != nullptr; }));
        QVERIFY(page->property("startupArgs").toStringList().contains(u"docs/plan.md"_s));
        // the arguments are that project's: they do not follow to the next one
        select(w, u"prj-empty"_s);
        QVERIFY(context(w)->property("startupArgs").toStringList().isEmpty());
        select(w, u"prj-site"_s);
        launch({u"--view"_s, u"lanes"_s});
        QCOMPARE(current(w), u"board"_s);
        launch({u"--tab"_s, u"lists"_s});
        QTest::ignoreMessage(QtWarningMsg, QRegularExpression(u"tab \"nonsense\" is not available"_s));
        launch({u"--tab"_s, u"nonsense"_s, u"--view"_s, u"kanban"_s});
        QCOMPARE(current(w), u"board"_s); // with --view the default is Board
        launch({u"--tab"_s, u"lists"_s});
        QObject *e = engineOf(w);
        QString card;
        QMetaObject::invokeMethod(e->property("readyModel").value<QObject *>(), "idAt", Q_RETURN_ARG(QString, card), Q_ARG(int, 0));
        launch({u"--card"_s, card});
        QCOMPARE(current(w), u"board"_s);
        QVERIFY(waitFor([&] { return e->property("selectedCardId").toString() == card; }));
        // a flag for another project waits for that project
        launch({u"--project"_s, u"prj-taos"_s, u"--tab"_s, u"files"_s});
        QVERIFY(waitFor([&] { return e->property("selectedProjectId").toString() == u"prj-taos"_s && current(w) == u"files"_s; }));
        launch({u"--members"_s});
        QObject *panel = named(w, "membersPanel");
        QVERIFY(waitFor([&] { return panel->property("visible").toBool(); }));
    }

    void the_context_reads_the_project_and_drops_late_answers()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QObject *c = context(w);
        QVERIFY2(c, "no project context");
        QVERIFY(waitFor([&] { return c->property("state").toString() == u"ready"_s; }));
        QCOMPARE(c->property("projectId").toString(), u"prj-taos"_s);
        QCOMPARE(c->property("slug").toString(), u"taos"_s);
        QCOMPARE(c->property("name").toString(), u"taOS"_s);
        QCOMPARE(c->property("description").toString(), u"The OS itself"_s);
        QCOMPARE(c->property("status").toString(), u"active"_s);
        QCOMPARE(c->property("leadMemberId").toString(), u"taos-dev"_s);
        QVERIFY(c->property("createdAt").toDouble() > 0);
        QCOMPARE(c->property("elementId").toString(), QString());
        QVERIFY2(c->property("elementSlug").isValid(), "no elementSlug beside elementId");
        QCOMPARE(c->property("elementSlug").toString(), QString());

        control({{u"delay_ms"_s, 600}});
        select(w, u"prj-site"_s);
        QCOMPARE(c->property("name").toString(), QString()); // cleared at once
        QCOMPARE(c->property("slug").toString(), QString());
        QCOMPARE(c->property("state").toString(), u"loading"_s);
        QStringList seen;
        QTest::qWait(150);
        select(w, u"prj-empty"_s);
        QElapsedTimer t;
        t.start();
        while (t.elapsed() < 4000) {
            seen << c->property("name").toString();
            QTest::qWait(20);
        }
        QVERIFY2(!seen.contains(u"Website"_s), "a late answer for the old project got through");
        QCOMPARE(c->property("name").toString(), u"Scratch"_s);
        control({{u"delay_ms"_s, 0}});
        select(w, u"prj-locked"_s);
        QVERIFY(waitFor([&] { return c->property("state").toString() == u"refused"_s; }));
        QVERIFY(!c->property("errorText").toString().isEmpty());
    }

    void the_fake_runs_tab_plugins_before_the_project_lookup()
    {
        // files routes carry the slug, not the id, and other tabs use routes outside /api/projects
        control({{u"probe"_s, 7}});
        const QByteArray raw = httpRaw(m_port, "GET", "/__fake/projects", {});
        const QJsonObject probe = jsonOf(raw).value(u"probe"_s).toObject();
        QCOMPARE(probe.value(u"knob"_s).toInt(), 7);
        QVERIFY(probe.value(u"seeds"_s).toInt() > 0);
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVariantMap got;
        bool done = false;
        for (const QString &path : {u"/api/projects/scratch/probe"_s, u"/api/probe"_s}) {
            done = false;
            m_host->session().client()->http(u"GET"_s, path)->then(this, [&](const Taos::Result &r) {
                got = r.value.toObject().toVariantMap();
                done = true;
            });
            QVERIFY(waitFor([&] { return done; }));
            QCOMPARE(got.value(u"path"_s).toString(), path);
        }
    }

    void sign_out_forgets_the_project_and_unloads_pages()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s}));
        QObject *e = engineOf(w);
        QString card;
        QMetaObject::invokeMethod(e->property("readyModel").value<QObject *>(), "idAt", Q_RETURN_ARG(QString, card), Q_ARG(int, 0));
        QMetaObject::invokeMethod(e, "selectCard", Q_ARG(QString, card));
        QMetaObject::invokeMethod(e, "setSearch", Q_ARG(QString, u"e"_s));
        launch({u"--file"_s, u"docs/plan.md"_s});
        QPointer<QQuickItem> page;
        QVERIFY(waitFor([&] { page = byName(w, u"testPage-files"_s); return page != nullptr; }));
        QObject *panel = named(w, "membersPanel");
        QMetaObject::invokeMethod(panel, "open");
        QVERIFY(waitFor([&] { return !named(w, "membersEngine")->property("members").toList().isEmpty(); }));
        shot(w, u"signout-before-1280x820"_s);

        m_host->session().signOut();
        verifyForgotten(w);
        QVERIFY2(waitFor([&] { return page.isNull(); }), "the tab page is still loaded");
        shot(w, u"signout-after-1280x820"_s);

        // an answer still on its way when the person leaves brings nothing back
        control({{u"delay_ms"_s, 700}});
        QVERIFY(signIn());
        QTest::qWait(150);
        m_host->session().signOut();
        QTest::qWait(2000);
        verifyForgotten(w);
    }

    void an_expired_session_forgets_the_project()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s}));
        clickTab(w, u"files"_s);
        QPointer<QQuickItem> page;
        QVERIFY(waitFor([&] { page = byName(w, u"testPage-files"_s); return page != nullptr; }));
        control({{u"fail_next"_s, QJsonObject{{u"path"_s, u"/api/projects"_s}, {u"status"_s, 401}, {u"times"_s, 1}}}});
        QMetaObject::invokeMethod(engineOf(w), "refresh");
        QVERIFY(waitFor([&] { return m_host->session().state() == Taos::Session::SignedOut; }));
        verifyForgotten(w);
        QVERIFY2(waitFor([&] { return page.isNull(); }), "the tab page is still loaded");
        QCOMPARE(engineOf(w)->property("state").toString(), u"signedout"_s);
    }

    void the_next_person_never_requests_the_old_project()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QObject *e = engineOf(w);
        QCOMPARE(e->property("selectedProjectId").toString(), u"prj-taos"_s);
        m_host->session().signOut();
        QTest::qWait(400); // the old person's requests are done
        control({{u"mine"_s, QJsonArray{QJsonObject{{u"id"_s, u"prj-site"_s}, {u"name"_s, u"Website"_s}, {u"slug"_s, u"site"_s},
                                                     {u"status"_s, u"active"_s}}}}});
        const int mark = reqs().size();
        QVERIFY(signIn());
        QVERIFY(waitFor([&] { return e->property("selectedProjectId").toString() == u"prj-site"_s
                                  && context(w)->property("name").toString() == u"Website"_s; }));
        QTest::qWait(500);
        const QJsonArray all = reqs();
        QVERIFY(all.size() > mark);
        for (int i = mark; i < all.size(); ++i) {
            const QString path = all.at(i).toObject().value(u"path"_s).toString();
            QVERIFY2(!path.contains(u"prj-taos"_s), qPrintable(u"the next person asked for "_s + path));
        }
        QCOMPARE(projectRows(w), 1);
        shot(w, u"signout-second-person-1280x820"_s);
    }

    void a_launch_made_while_signed_out_is_kept()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s}));
        m_host->session().signOut();
        QTest::qWait(400); // the sign-out is answered: a sign-in that overtook it would be forgotten with it
        launch({u"--project"_s, u"prj-site"_s, u"--tab"_s, u"files"_s});
        QVERIFY(signIn());
        QVERIFY(waitFor([&] { return engineOf(w)->property("selectedProjectId").toString() == u"prj-site"_s && current(w) == u"files"_s; }));
    }

    void a_tab_behind_phone_search_is_not_active()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY(w);
        QVERIFY(useTabs(w, {u"files"_s, u"lists"_s}));
        clickTab(w, u"files"_s);
        QPointer<QQuickItem> page;
        QVERIFY(waitFor([&] { page = byName(w, u"testPage-files"_s); return page && page->property("active").toBool(); }));
        shot(w, u"phone-files-390x844"_s);

        QQuickItem *search = section(w, u"Search"_s);
        QVERIFY(search);
        clickItem(w, search);
        QVERIFY(waitFor([&] { return shown(w, u"phoneSearch"_s) != nullptr; }));
        QVERIFY(waitFor([&] { return !page->property("active").toBool(); }));
        shot(w, u"phone-files-behind-search-390x844"_s);
        // a tab chosen from the keyboard while Search covers it is loaded, but not active
        QTest::keyClick(w, Qt::Key_PageDown, Qt::ControlModifier);
        QCOMPARE(current(w), u"lists"_s);
        QQuickItem *other = nullptr;
        QVERIFY(waitFor([&] { other = byName(w, u"testPage-lists"_s); return other != nullptr; }));
        QCOMPARE(other->property("active").toBool(), false);
        QTest::keyClick(w, Qt::Key_PageUp, Qt::ControlModifier);
        QCOMPARE(current(w), u"files"_s);
        QCOMPARE(page->property("active").toBool(), false);

        // back from Search is back to the tab that was left, with the same page
        QQuickItem *board = section(w, u"Board"_s);
        QVERIFY(board);
        clickItem(w, board);
        QVERIFY(waitFor([&] { return page->property("active").toBool(); }));
        QCOMPARE(current(w), u"files"_s);
        QCOMPARE(byName(w, u"testPage-files"_s), page.data());
        shot(w, u"phone-files-back-390x844"_s);
        // Board again, already on the project, goes to the board
        board = section(w, u"Board"_s);
        QVERIFY(board);
        clickItem(w, board);
        QVERIFY(waitFor([&] { return current(w) == u"board"_s; }));
        QCOMPARE(page->property("active").toBool(), false);

        // My work is no project either
        clickTab(w, u"files"_s);
        QQuickItem *mine = section(w, u"My work"_s);
        QVERIFY(mine);
        clickItem(w, mine);
        QVERIFY(waitFor([&] { return !page->property("active").toBool(); }));
        // and a wide window has no Search to hide behind
        board = section(w, u"Board"_s);
        QVERIFY(board);
        clickItem(w, board);
        QVERIFY(waitFor([&] { return current(w) == u"files"_s && page->property("active").toBool(); }));
        search = section(w, u"Search"_s);
        QVERIFY(search);
        clickItem(w, search);
        QVERIFY(waitFor([&] { return !page->property("active").toBool(); }));
        w->resize(1280, 820);
        QVERIFY(waitFor([&] { return page->property("active").toBool(); }));
    }

    // wide, My work, narrowed, Board: back to the project that was left, and never a request for no project
    void board_after_my_work_in_a_narrowed_window_goes_back_to_the_project()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QObject *e = engineOf(w);
        QVERIFY(QMetaObject::invokeMethod(e, "selectProject", Q_ARG(QString, u"prj-site"_s))); // the sidebar's call
        QVERIFY(waitFor([&] { return e->property("state").toString() == u"ready"_s; }));
        QVERIFY(QMetaObject::invokeMethod(e, "selectProject", Q_ARG(QString, u"__mine__"_s)));
        QVERIFY(waitFor([&] { return e->property("myWork").toBool() && e->property("state").toString() == u"ready"_s; }));
        w->resize(390, 844);
        QQuickItem *board = nullptr;
        QVERIFY(waitFor([&] { return shown(w, u"phoneTabs"_s) && (board = section(w, u"Board"_s)); }));
        clickItem(w, board);
        QVERIFY(waitFor([&] { return !e->property("myWork").toBool(); }));
        QCOMPARE(e->property("selectedProjectId").toString(), u"prj-site"_s);
        QTest::qWait(300);
        for (const QJsonValue &v : reqs())
            QVERIFY(!v.toObject().value(u"path"_s).toString().contains(u"/api/projects//"_s));
    }

    void tab_labels_are_measured_again_on_a_font_change()
    {
        QQuickWindow *w = open(800, 900);
        QVERIFY(w);
        QVERIFY(useTabs(w, kAll));
        QVERIFY(waitFor([&] { return shown(w, u"tabMore"_s) != nullptr; }));
        QQuickItem *strip = shown(w, u"tabStrip"_s);
        QObject *metrics = nullptr;
        for (QObject *o : strip->findChildren<QObject *>())
            if (QByteArray(o->metaObject()->className()).contains("FontMetrics"))
                metrics = o;
        QVERIFY2(metrics, "no font metrics in the strip");
        const qreal width = steady(w, {u"tab-board"_s})->width();
        const int over = strip->property("overflowIds").toStringList().size();
        QFont font = metrics->property("font").value<QFont>();
        font.setPixelSize(font.pixelSize() * 2);
        QVERIFY(metrics->setProperty("font", font));
        QVERIFY(waitFor([&] { return tab(w, u"board"_s) && tab(w, u"board"_s)->width() > width; }));
        QVERIFY(waitFor([&] { return strip->property("overflowIds").toStringList().size() > over; }));
    }

    void pictures_of_the_shell()
    {
        if (qEnvironmentVariableIsEmpty("TAOS_SHELL_SHOTS"))
            QSKIP("set TAOS_SHELL_SHOTS to save them");
        for (const auto &size : {QSize(1280, 820), QSize(1920, 1080), QSize(800, 900), QSize(390, 844)}) {
            QQuickWindow *w = open(size.width(), size.height());
            QVERIFY(w);
            const QString tag = u"-%1x%2"_s.arg(size.width()).arg(size.height());
            shot(w, u"shipped-board"_s + tag);
            QVERIFY(useTabs(w, {u"overview"_s, u"files"_s, u"messages"_s, u"lists"_s}));
            clickTab(w, u"board"_s);
            shot(w, u"tabs-board"_s + tag);
            clickTab(w, u"files"_s);
            shot(w, u"tabs-files"_s + tag);
            QVERIFY(useTabs(w, kAll));
            clickTab(w, u"board"_s);
            shot(w, u"many-board"_s + tag);
            for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files))
                QFile::remove(m_cache.path() + u'/' + f);
        }
    }
};

QTEST_MAIN(TstProjectsShell)
#include "tst_projects_shell.moc"
