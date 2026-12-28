// SPDX-License-Identifier: AGPL-3.0-or-later
// Step two of the new project form, "Add elements", through the window against the fake controller
// (create/tests/fake_create.py mirrors create_project and create_element in routes/projects.py). With
// TAOS_CREATE_SHOTS=<dir> the steps are saved as pictures.
#include <QDir>
#include <QTemporaryDir>

#include "../../tests/shellhelpers.h"

class TstProjectsCreateElements : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    void control(const QJsonObject &o) { httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact)); }
    void knob(const QString &key, const QJsonValue &v) { control({{u"create"_s, QJsonObject{{key, v}}}}); }
    QJsonArray posts() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"create_posts"_s).toArray(); }
    QJsonArray elementPosts() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"element_posts"_s).toArray(); }
    static QObject *named(QQuickWindow *w, const QString &n) { return w->findChild<QObject *>(n, Qt::FindChildrenRecursively); }
    static QObject *engineOf(QQuickWindow *w) { return named(w, u"engine"_s); }
    static QObject *dialog(QQuickWindow *w) { return named(w, u"newProjectDialog"_s); }
    static bool isOpen(QQuickWindow *w) { return dialog(w) && dialog(w)->property("visible").toBool(); }
    static QString textOf(QQuickWindow *w, const QString &n) { return shown(w, n) ? shown(w, n)->property("text").toString() : QString(); }
    void type(QQuickWindow *w, const QString &text) { for (const QChar c : text) QTest::keyClick(w, c.toLatin1()); }
    bool clickOn(QQuickWindow *w, const QString &name) { QQuickItem *i = steady(w, {name}); if (!i || !i->isEnabled()) return false; clickItem(w, i); return true; }
    void shot(QQuickWindow *w, const QString &name) {
        QString dir = qEnvironmentVariable("TAOS_CREATE_SHOTS");
        if (dir.isEmpty()) return;
        QTest::qWait(400); QDir().mkpath(dir); w->grabWindow().save(dir + u'/' + name + u"-%1x%2-%3.png"_s.arg(w->width()).arg(w->height()).arg(qEnvironmentVariable("TAOS_CREATE_VARIANT", u"dark"_s)));
    }
    QQuickWindow *open(int w, int h, bool b=true) {
        QQuickWindow *win = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!win) return nullptr; win->resize(w, h); win->requestActivate();
        QString want = b ? u"ready"_s : u"noprojects"_s;
        if (!waitFor([&] { return engineOf(win)->property("state").toString() == want; }, 15000)) return nullptr;
        return win;
    }
    bool openForm(QQuickWindow *w) {
        if (w->width() < 700) { if (!clickOn(w, u"projectTitle"_s) || !clickOn(w, u"phoneNewProject"_s)) return false; }
        else if (!clickOn(w, u"newProjectButton"_s)) return false;
        return waitFor([&] { QQuickItem *f = shown(w, u"projectName"_s); return isOpen(w) && f && f->hasActiveFocus(); });
    }

    bool isShown(QQuickWindow *w, const QString &n) { return shown(w, n) != nullptr; }
    QStringList sent(const QString &key)
    {
        QStringList out;
        for (const QJsonValue &v : elementPosts())
            out << v.toObject().value(key).toString();
        return out;
    }
    // The form at step two with these element names, typed as a person types them.
    QQuickWindow *stepTwo(int w, int h, const QString &project, const QStringList &elements)
    {
        QQuickWindow *win = open(w, h);
        if (!win || !openForm(win))
            return nullptr;
        type(win, project);
        if (!clickOn(win, u"addElements"_s))
            return nullptr;
        for (int i = 0; i < elements.size(); ++i) {
            if (i > 0 && !clickOn(win, u"addElementRow"_s))
                return nullptr;
            const QString field = u"elementName%1"_s.arg(i);
            if (!waitFor([&] { QQuickItem *f = shown(win, field); return f && f->hasActiveFocus(); })) {
                qWarning() << "no focus in" << field;
                return nullptr;
            }
            type(win, elements.at(i));
        }
        return win;
    }
    static void sizes()
    {
        QTest::addColumn<int>("w");
        QTest::addColumn<int>("h");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY2(m_cache.isValid(), "no temporary folder for the app's cache");
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake did not start");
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
        control({{u"seed"_s, true}, {u"unreachable"_s, false}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s, u"*.ini"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
    }
    void cleanup() { m_host->unload(); }

    void step_two_sends_the_project_then_each_element_data() { sizes(); }
    void step_two_sends_the_project_then_each_element()
    {
        QFETCH(int, w);
        QFETCH(int, h);
        QQuickWindow *win = stepTwo(w, h, u"Garden Shed"_s, {u"My Element"_s, u"Its Docs"_s});
        QVERIFY(win);
        QVERIFY(posts().isEmpty());
        shot(win, u"elements"_s);
        QVERIFY(clickOn(win, u"createProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(win); }));
        QCOMPARE(posts().size(), 1);
        QCOMPARE(posts().at(0).toObject().value(u"slug"_s).toString(), u"garden-shed"_s);
        QCOMPARE(sent(u"name"_s), QStringList({u"My Element"_s, u"Its Docs"_s}));
        QCOMPARE(sent(u"slug"_s), QStringList({u"my-element"_s, u"its-docs"_s}));
        QCOMPARE(sent(u"type"_s), QStringList({u"generic"_s, u"generic"_s}));
    }

    // On a phone step two is in the full-width sheet, and everything to press is at least Look.minHit (44) high.
    void the_phone_shows_the_step_in_the_sheet()
    {
        QQuickWindow *win = stepTwo(390, 844, u"Phone"_s, {u"Phone Element"_s});
        QVERIFY(win);
        QCOMPARE(dialog(win)->property("width").toInt(), 390);
        for (const QString &n : {u"elementName0"_s, u"elementKind0"_s, u"elementRemove0"_s, u"addElementRow"_s,
                                 u"createProject"_s, u"cancelProject"_s}) {
            QQuickItem *i = steady(win, {n});
            QVERIFY2(i, qPrintable(n));
            QVERIFY2(i->height() >= 44, qPrintable(n + u" is lower than a finger"_s));
            const QRectF r = i->mapRectToScene(i->boundingRect());
            QVERIFY2(r.left() >= 0 && r.right() <= 390, qPrintable(n + u" reaches past the phone's edge"_s));
        }
    }

    void a_chosen_kind_is_sent()
    {
        QQuickWindow *win = stepTwo(1280, 820, u"Kinds"_s, {u"Site"_s});
        QVERIFY(win);
        QQuickItem *combo = shown(win, u"elementKind0"_s);
        QVERIFY(combo);
        combo->forceActiveFocus(Qt::TabFocusReason);
        QTest::keyClick(win, Qt::Key_Down);
        QTest::keyClick(win, Qt::Key_Down);
        QVERIFY(clickOn(win, u"createProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(win); }));
        QCOMPARE(sent(u"type"_s), QStringList(u"website"_s));
    }

    void a_row_is_removed_and_an_empty_one_left_out()
    {
        QQuickWindow *win = stepTwo(1280, 820, u"Trim"_s, {u"Gone"_s, u"Kept"_s});
        QVERIFY(win);
        QVERIFY(clickOn(win, u"elementRemove0"_s));
        QVERIFY(clickOn(win, u"addElementRow"_s));
        QVERIFY(clickOn(win, u"createProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(win); }));
        QCOMPARE(sent(u"name"_s), QStringList(u"Kept"_s));
    }

    void a_name_with_no_short_name_says_so_and_nothing_is_sent()
    {
        QQuickWindow *win = stepTwo(1280, 820, u"Signs"_s, {u"!!!"_s});
        QVERIFY(win);
        QVERIFY(waitFor([&] { return textOf(win, u"elementProblem0"_s) == u"Use at least one Latin letter or number."_s; }));
        QQuickItem *create = shown(win, u"createProject"_s);
        QVERIFY(create);
        QVERIFY(!create->isEnabled());
        QVERIFY(posts().isEmpty());
    }

    void two_equal_names_get_different_short_names()
    {
        QQuickWindow *win = stepTwo(1280, 820, u"Twins"_s, {u"Same Name"_s, u"Same Name"_s});
        QVERIFY(win);
        QVERIFY(clickOn(win, u"createProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(win); }));
        QCOMPARE(sent(u"slug"_s), QStringList({u"same-name"_s, u"same-name-2"_s}));
    }

    void a_failed_element_keeps_the_form_and_try_again_sends_only_it_data() { sizes(); }
    void a_failed_element_keeps_the_form_and_try_again_sends_only_it()
    {
        QFETCH(int, w);
        QFETCH(int, h);
        knob(u"refuse_element"_s, u"Second"_s);
        QQuickWindow *win = stepTwo(w, h, u"Three Parts"_s, {u"First"_s, u"Second"_s, u"Third"_s});
        QVERIFY(win);
        QVERIFY(clickOn(win, u"createProject"_s));
        QVERIFY(waitFor([&] { return isShown(win, u"elementProblem1"_s); }));
        QVERIFY(waitFor([&] { QQuickItem *b = shown(win, u"createProject"_s); return b && b->isEnabled(); }));
        QVERIFY(isOpen(win));
        QCOMPARE(sent(u"name"_s), QStringList({u"First"_s, u"Second"_s, u"Third"_s}));
        QCOMPARE(textOf(win, u"createProject"_s), u"Try again"_s);
        QVERIFY(!isShown(win, u"elementProblem0"_s));
        QVERIFY(!isShown(win, u"elementRemove0"_s));
        shot(win, u"element-failed"_s);
        knob(u"refuse_element"_s, u""_s);
        QVERIFY(clickOn(win, u"createProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(win); }));
        QCOMPARE(posts().size(), 1);
        QCOMPARE(sent(u"name"_s), QStringList({u"First"_s, u"Second"_s, u"Third"_s, u"Second"_s}));
    }

    void leaving_after_a_failed_element_opens_the_project_data()
    {
        QTest::addColumn<bool>("escape");
        QTest::newRow("button") << false;
        QTest::newRow("escape") << true;
    }
    void leaving_after_a_failed_element_opens_the_project()
    {
        QFETCH(bool, escape);
        knob(u"refuse_element"_s, u"Broken"_s);
        QQuickWindow *win = stepTwo(1280, 820, u"Left Open"_s, {u"Broken"_s});
        QVERIFY(win);
        QVERIFY(clickOn(win, u"createProject"_s));
        QVERIFY(waitFor([&] { return isShown(win, u"elementProblem0"_s); }));
        if (escape)
            QTest::keyClick(win, Qt::Key_Escape);
        else
            QVERIFY(clickOn(win, u"cancelProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(win); }));
        QVERIFY(waitFor([&] { return engineOf(win)->property("selectedProjectId").toString().startsWith(u"prj-new"_s); }));
    }

    void a_refused_project_sends_no_element_and_goes_back_data() { sizes(); }
    void a_refused_project_sends_no_element_and_goes_back()
    {
        QFETCH(int, w);
        QFETCH(int, h);
        knob(u"fail"_s, QJsonObject{{u"status"_s, 409}, {u"body"_s, QJsonObject{{u"field"_s, u"slug"_s}}}});
        QQuickWindow *win = stepTwo(w, h, u"Taken"_s, {u"A Part"_s});
        QVERIFY(win);
        QVERIFY(clickOn(win, u"createProject"_s));
        QVERIFY(waitFor([&] { return isShown(win, u"projectSlugError"_s); }));
        QVERIFY(isOpen(win));
        QVERIFY(elementPosts().isEmpty());
        QCOMPARE(dialog(win)->property("step").toInt(), 1);
    }

    void a_double_click_creates_everything_once()
    {
        knob(u"hold_ms"_s, 300);
        QQuickWindow *win = stepTwo(1280, 820, u"Once"_s, {u"Single"_s});
        QVERIFY(win);
        QQuickItem *c = steady(win, {u"createProject"_s});
        QVERIFY(c);
        const QPoint at = centre(c);
        QTest::mouseClick(win, Qt::LeftButton, {}, at);
        QTest::mouseClick(win, Qt::LeftButton, {}, at);
        QVERIFY(waitFor([&] { return !isOpen(win); }));
        QCOMPARE(posts().size(), 1);
        QCOMPARE(elementPosts().size(), 1);
    }

    void create_in_step_one_sends_no_element_even_after_step_two()
    {
        QQuickWindow *win = stepTwo(1280, 820, u"Step One"_s, {u"Never Sent"_s});
        QVERIFY(win);
        QVERIFY(clickOn(win, u"cancelProject"_s)); // "Back" here
        QVERIFY(waitFor([&] { return isShown(win, u"projectName"_s); }));
        QVERIFY(isOpen(win));
        QVERIFY(clickOn(win, u"createProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(win); }));
        QCOMPARE(posts().size(), 1);
        QVERIFY(elementPosts().isEmpty());
    }
};

QTEST_MAIN(TstProjectsCreateElements)
#include "tst_projects_create_elements.moc"
