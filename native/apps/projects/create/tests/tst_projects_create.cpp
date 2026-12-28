// SPDX-License-Identifier: AGPL-3.0-or-later
// The new project form of the Projects app, loaded in an offscreen engine against the fake controller
// (create/tests/fake_create.py mirrors create_project in routes/projects.py). Everything goes through the
// window: the buttons, the fields and the keys. With TAOS_CREATE_SHOTS=<dir> the steps are saved as pictures
// (TAOS_CREATE_VARIANT names them when the run uses another colour variant).
#include <QDir>
#include <QTemporaryDir>

#include "../../tests/shellhelpers.h"

class TstProjectsCreate : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    void control(const QJsonObject &o)
    {
        httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact));
    }
    void knob(const QString &key, const QJsonValue &v) { control({{u"create"_s, QJsonObject{{key, v}}}}); }
    QJsonArray posts() { return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"create_posts"_s).toArray(); }

    static QObject *named(QQuickWindow *w, const QString &n) { return w->findChild<QObject *>(n, Qt::FindChildrenRecursively); }
    static QObject *engineOf(QQuickWindow *w) { return named(w, u"engine"_s); }
    static QObject *dialog(QQuickWindow *w) { return named(w, u"newProjectDialog"_s); }
    static bool isOpen(QQuickWindow *w) { return dialog(w) && dialog(w)->property("visible").toBool(); }
    static QString textOf(QQuickWindow *w, const QString &n)
    {
        QQuickItem *i = shown(w, n);
        return i ? i->property("text").toString() : QString();
    }
    void type(QQuickWindow *w, const QString &text)
    {
        for (const QChar c : text)
            QTest::keyClick(w, c.toLatin1());
    }
    bool clickOn(QQuickWindow *w, const QString &name)
    {
        QQuickItem *i = steady(w, {name});
        if (!i || !i->isEnabled())
            return false;
        clickItem(w, i);
        return true;
    }
    void shot(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_CREATE_SHOTS");
        if (dir.isEmpty())
            return;
        QTest::qWait(400);
        QDir().mkpath(dir);
        w->grabWindow().save(dir + u'/' + name + u"-%1x%2-%3.png"_s.arg(w->width()).arg(w->height())
                                 .arg(qEnvironmentVariable("TAOS_CREATE_VARIANT", u"dark"_s)));
    }
    QQuickWindow *open(int width, int height, bool waitForBoard = true)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        const QString want = waitForBoard ? u"ready"_s : u"noprojects"_s;
        if (!waitFor([&] { return engineOf(w)->property("state").toString() == want; }, 15000))
            return nullptr;
        return w;
    }
    // The button a person would use: in the sidebar, or in the phone's project sheet.
    bool openForm(QQuickWindow *w)
    {
        if (w->width() < 700) {
            if (!clickOn(w, u"projectTitle"_s) || !clickOn(w, u"phoneNewProject"_s))
                return false;
        } else if (!clickOn(w, u"newProjectButton"_s)) {
            return false;
        }
        return waitFor([&] { QQuickItem *f = shown(w, u"projectName"_s); return isOpen(w) && f && f->hasActiveFocus(); });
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
        control({{u"seed"_s, true}, {u"unreachable"_s, false}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s, u"*.ini"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
    }

    void creates_and_selects_the_project_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("mid") << 800 << 900;
        QTest::newRow("phone") << 390 << 844;
    }
    void creates_and_selects_the_project()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = open(width, height);
        QVERIFY(w);
        QVERIFY2(openForm(w), "no New project button, or the form did not take the name field");
        QVERIFY(!shown(w, u"createProject"_s)->isEnabled());
        type(w, u"Garden Shed"_s);
        QCOMPARE(textOf(w, u"projectSlug"_s), u"garden-shed"_s);
        QTest::keyClick(w, Qt::Key_Tab);   // to the short name
        QTest::keyClick(w, Qt::Key_Tab);   // to the description
        type(w, u"Plans and jobs"_s);
        shot(w, u"create-form"_s);
        QVERIFY(clickOn(w, u"createProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(w); }));
        QCOMPARE(posts().size(), 1);
        const QJsonObject sent = posts().at(0).toObject();
        QCOMPARE(sent.value(u"name"_s).toString(), u"Garden Shed"_s);
        QCOMPARE(sent.value(u"slug"_s).toString(), u"garden-shed"_s);
        QCOMPARE(sent.value(u"description"_s).toString(), u"Plans and jobs"_s);
        QObject *e = engineOf(w);
        QVERIFY(waitFor([&] { return e->property("selectedProjectId").toString() == u"prj-new1"_s
                                  && e->property("state").toString() == u"empty"_s; }));
        QCOMPARE(e->property("selectedProjectName").toString(), u"Garden Shed"_s);
        QObject *context = named(w, u"projectContext"_s);
        QVERIFY(waitFor([&] { return context->property("slug").toString() == u"garden-shed"_s; }));
        if (width >= 700) {
            QQuickItem *row = steady(w, {u"project-prj-new1"_s});
            QVERIFY2(row, "the new project is not in the sidebar");
        }
        shot(w, u"create-done"_s);
    }

    // From My work, and on a phone from Search, the new project is what is on screen afterwards.
    void the_new_project_comes_to_the_front()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY(w);
        QVERIFY(clickOn(w, u"phoneTabs"_s));   // middle of the bar: My work
        QVERIFY(waitFor([&] { return engineOf(w)->property("myWork").toBool(); }));
        QVERIFY(openForm(w));
        type(w, u"Boat"_s);
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY(waitFor([&] { return !isOpen(w) && engineOf(w)->property("selectedProjectId").toString() == u"prj-new1"_s; }));
        QVERIFY(!engineOf(w)->property("myWork").toBool());
        QVERIFY(steady(w, {u"overviewName"_s}));     // the new project opens on its Overview
        QVERIFY(waitFor([&] { return textOf(w, u"overviewName"_s) == u"Boat"_s; }));
    }

    void the_short_name_follows_the_name_until_edited()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w && openForm(w));
        type(w, u"  Alex's  2nd: Plan! "_s);
        QCOMPARE(textOf(w, u"projectSlug"_s), u"alexs-2nd-plan"_s);
        QObject *form = named(w, u"createEngine"_s);
        form->setProperty("name", QString::fromUtf8("Caf\xc3\xa9 \xc3\x9c""ber"));
        QCOMPARE(textOf(w, u"projectSlug"_s), u"cafe-uber"_s);
        form->setProperty("name", QString(62, u'a') + u" bcd"_s);
        QCOMPARE(textOf(w, u"projectSlug"_s), QString(62, u'a'));   // cut at 63, never ending in a dash
        QVERIFY(clickOn(w, u"projectSlug"_s));
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        type(w, u"My Shed"_s);
        QCOMPARE(textOf(w, u"projectSlug"_s), u"my-shed"_s);
        form->setProperty("name", u"Something else"_s);
        QCOMPARE(textOf(w, u"projectSlug"_s), u"my-shed"_s);
        QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
        QTest::keyClick(w, Qt::Key_Backspace);   // emptied: it follows the name again
        form->setProperty("name", u"Third"_s);
        QCOMPARE(textOf(w, u"projectSlug"_s), u"third"_s);
    }

    void a_bad_short_name_is_explained_without_a_request()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w && openForm(w));
        QObject *form = named(w, u"createEngine"_s);
        form->setProperty("name", QString::fromUtf8("\xe6\x97\xa5\xe6\x9c\xac"));   // no Latin letters
        QVERIFY(clickOn(w, u"createProject"_s));
        QVERIFY(waitFor([&] { return textOf(w, u"projectSlugError"_s).contains(u"Type a short name"_s); }));
        QVERIFY(clickOn(w, u"projectSlug"_s));
        type(w, u"-bad!"_s);
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY(waitFor([&] { return textOf(w, u"projectSlugError"_s).contains(u"lowercase letters"_s); }));
        shot(w, u"create-bad-short-name"_s);
        QCOMPARE(posts().size(), 0);
        QVERIFY(isOpen(w));
    }

    void a_taken_name_offers_suggestions_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::addColumn<QString>("field");
        QTest::newRow("name desktop") << 1280 << 820 << u"Name"_s;
        QTest::newRow("name phone") << 390 << 844 << u"Name"_s;
        QTest::newRow("short name desktop") << 1280 << 820 << u"Slug"_s;
        QTest::newRow("short name phone") << 390 << 844 << u"Slug"_s;
    }
    void a_taken_name_offers_suggestions()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QFETCH(QString, field);
        QQuickWindow *w = open(width, height);
        QVERIFY(w && openForm(w));
        const bool byName = field == u"Name"_s;
        type(w, byName ? u"Website"_s : u"My site"_s);
        if (!byName) {
            QVERIFY(clickOn(w, u"projectSlug"_s));
            QTest::keyClick(w, Qt::Key_A, Qt::ControlModifier);
            type(w, u"site"_s);
        }
        QVERIFY(clickOn(w, u"createProject"_s));
        const QString errorAt = u"project"_s + field + u"Error"_s;
        QVERIFY(waitFor([&] { return textOf(w, errorAt).contains(u"already"_s); }));
        QVERIFY2(!shown(w, u"project"_s + (byName ? u"Slug"_s : u"Name"_s) + u"Error"_s), "the error is at the wrong field");
        const QString take = byName ? u"Website-2"_s : u"site-2"_s;
        shot(w, u"create-taken-"_s + field.toLower());
        QVERIFY2(clickOn(w, u"suggestion-"_s + take), "the suggestion is not a button");
        QCOMPARE(textOf(w, u"project"_s + field), take);
        QVERIFY(waitFor([&] { return !shown(w, errorAt); }));
        QVERIFY(clickOn(w, u"createProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(w); }));
        QCOMPARE(posts().size(), 2);
        QCOMPARE(posts().at(1).toObject().value(byName ? u"name"_s : u"slug"_s).toString(), take);
    }

    void a_double_click_creates_one()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w && openForm(w));
        type(w, u"Once"_s);
        knob(u"hold_ms"_s, 900);
        QQuickItem *go = steady(w, {u"createProject"_s});
        QVERIFY(go);
        const QPoint at = centre(go);
        QTest::mouseClick(w, Qt::LeftButton, {}, at);
        QTest::mouseClick(w, Qt::LeftButton, {}, at);
        QVERIFY(waitFor([&] { return !go->isEnabled(); }));
        QVERIFY(!shown(w, u"cancelProject"_s)->isEnabled());
        QTest::keyClick(w, Qt::Key_Return);
        QTest::keyClick(w, Qt::Key_Escape);   // the request is out: the form stays until it is answered
        QVERIFY(isOpen(w));
        shot(w, u"create-busy"_s);
        QVERIFY(waitFor([&] { return !isOpen(w); }));
        QTest::qWait(300);
        QCOMPARE(posts().size(), 1);
    }

    void refusals_are_in_plain_words_data()
    {
        QTest::addColumn<int>("status");
        QTest::addColumn<QString>("body");
        QTest::addColumn<QString>("words");
        QTest::newRow("not allowed") << 403 << u"{\"detail\":\"Forbidden\"}"_s << u"not allowed to create"_s;
        QTest::newRow("bare conflict") << 409 << u"{\"error\":\"UNIQUE constraint failed: projects.slug\"}"_s << u"already in use"_s;
        QTest::newRow("validation") << 422 << u"{\"detail\":[{\"loc\":[\"body\",\"name\"],\"msg\":\"Field required\"}]}"_s << u"did not accept"_s;
        QTest::newRow("server") << 500 << u"{\"detail\":\"Internal Server Error\"}"_s << u"had a problem"_s;
        QTest::newRow("no answer") << 0 << u"{}"_s << u"No answer from your home device"_s;
    }
    void refusals_are_in_plain_words()
    {
        QFETCH(int, status);
        QFETCH(QString, body);
        QFETCH(QString, words);
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w && openForm(w));
        type(w, u"Kite"_s);
        if (status)
            knob(u"fail"_s, QJsonObject{{u"status"_s, status}, {u"body"_s, QJsonDocument::fromJson(body.toUtf8()).object()}});
        else
            knob(u"cut"_s, true);
        QVERIFY(clickOn(w, u"createProject"_s));
        QVERIFY2(waitFor([&] { return textOf(w, u"projectFormError"_s).contains(words); }),
                 qPrintable(textOf(w, u"projectFormError"_s)));
        const QString said = textOf(w, u"projectFormError"_s);
        QVERIFY2(!said.contains(u'{') && !said.contains(u"UNIQUE"_s) && !said.contains(u"body"_s), qPrintable(said));
        QCOMPARE(textOf(w, u"projectName"_s), u"Kite"_s);   // nothing typed is lost
        QVERIFY(shown(w, u"createProject"_s)->isEnabled());
        shot(w, u"create-refused-%1"_s.arg(status));
    }

    // The lowest window the app allows, with a refusal whose suggestions take several rows.
    void a_low_window_keeps_the_buttons_in_sight()
    {
        QQuickWindow *w = open(800, 460);
        QVERIFY(w && openForm(w));
        type(w, u"Website"_s);
        const QString base = u"A rather long name for one more project, number "_s;
        knob(u"fail"_s, QJsonObject{{u"status"_s, 409}, {u"body"_s, QJsonObject{{u"error"_s, u"taken"_s}, {u"field"_s, u"name"_s},
            {u"suggestions"_s, QJsonArray{base + u'1', base + u'2', base + u'3'}}}}});
        QVERIFY(clickOn(w, u"createProject"_s));
        QVERIFY(waitFor([&] { return shown(w, u"projectNameError"_s) != nullptr; }));
        QTest::qWait(300);
        QQuickItem *go = shown(w, u"createProject"_s);
        const QRectF r = go->mapRectToScene(QRectF(0, 0, go->width(), go->height()));
        QVERIFY2(r.bottom() <= w->height(), qPrintable(u"Create ends at %1 of %2"_s.arg(r.bottom()).arg(w->height())));
        QVERIFY(dialog(w)->property("y").toReal() + dialog(w)->property("height").toReal() <= w->height());
        shot(w, u"create-low-window"_s);
    }

    void a_description_typed_during_the_request_is_sent_next()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w && openForm(w));
        type(w, u"Kite"_s);
        knob(u"hold_ms"_s, 1500);
        knob(u"fail"_s, QJsonObject{{u"status"_s, 500}, {u"body"_s, QJsonObject{{u"detail"_s, u"no"_s}}}});
        QVERIFY(clickOn(w, u"createProject"_s));
        QVERIFY(clickOn(w, u"projectDescription"_s));
        type(w, u"Tail"_s);
        QVERIFY2(!shown(w, u"cancelProject"_s)->isEnabled(), "the answer came before the typing: raise hold_ms");
        QVERIFY(waitFor([&] { return shown(w, u"projectFormError"_s) != nullptr; }));
        knob(u"hold_ms"_s, 0);
        knob(u"fail"_s, QJsonValue::Null);
        QVERIFY(clickOn(w, u"createProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(w); }));
        QCOMPARE(posts().size(), 2);
        QCOMPARE(posts().at(1).toObject().value(u"description"_s).toString(), u"Tail"_s);
    }

    void the_phone_uses_a_sheet()
    {
        QQuickWindow *w = open(390, 844);
        QVERIFY(w && openForm(w));
        QCOMPARE(dialog(w)->property("width").toInt(), 390);
        QCOMPARE(dialog(w)->property("height").toInt(), 844);
        for (const QString &n : {u"projectName"_s, u"projectSlug"_s, u"createProject"_s, u"cancelProject"_s}) {
            QQuickItem *i = steady(w, {n});
            QVERIFY2(i, qPrintable(n));
            QVERIFY2(i->height() >= 44, qPrintable(n + u" is %1 high"_s.arg(i->height())));
            const QRectF r = i->mapRectToScene(QRectF(0, 0, i->width(), i->height()));
            QVERIFY2(r.left() >= 0 && r.right() <= 390, qPrintable(n + u" leaves the screen"_s));
        }
        // the actions are at the top, where the on-screen keyboard cannot cover them
        QVERIFY(centre(shown(w, u"createProject"_s)).y() < 100);
        QVERIFY(clickOn(w, u"cancelProject"_s));
        QVERIFY(waitFor([&] { return !isOpen(w); }));
        QCOMPARE(posts().size(), 0);
    }

    void the_empty_state_has_the_button_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void the_empty_state_has_the_button()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        knob(u"none"_s, true);
        QQuickWindow *w = open(width, height, false);
        QVERIFY(w);
        QVERIFY2(steady(w, {u"stateNewProject"_s}), "no button in the empty state");
        QVERIFY(!shown(w, u"phoneNewCard"_s) && !shown(w, u"filterButton"_s) && !shown(w, u"phoneFilterButton"_s));
        shot(w, u"create-no-projects"_s);
        QVERIFY(clickOn(w, u"stateNewProject"_s));
        QVERIFY(waitFor([&] { return isOpen(w) && shown(w, u"projectName"_s) && shown(w, u"projectName"_s)->hasActiveFocus(); }));
        type(w, u"First"_s);
        QTest::keyClick(w, Qt::Key_Return);
        QVERIFY(waitFor([&] { return !isOpen(w) && engineOf(w)->property("selectedProjectId").toString() == u"prj-new1"_s; }));
        QVERIFY(waitFor([&] { return engineOf(w)->property("state").toString() == u"empty"_s; }));
    }

    void keys_and_the_launch_flag_open_the_form()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QTest::keyClick(w, Qt::Key_N, Qt::ControlModifier | Qt::ShiftModifier);
        QVERIFY(waitFor([&] { return isOpen(w); }));
        QVERIFY(waitFor([&] { QQuickItem *f = shown(w, u"projectName"_s); return f && f->hasActiveFocus(); }));
        type(w, u"Draft"_s);
        // Tab walks the form and never leaves it
        QStringList seen;
        for (int i = 0; i < 6; ++i) {
            QTest::keyClick(w, Qt::Key_Tab);
            QQuickItem *f = w->activeFocusItem();
            for (; f && f->objectName().isEmpty(); f = f->parentItem()) {}
            seen << (f ? f->objectName() : u"?"_s);
        }
        QVERIFY2(seen.contains(u"cancelProject"_s) && seen.contains(u"createProject"_s) && seen.contains(u"projectName"_s),
                 qPrintable(seen.join(u' ')));
        QTest::keyClick(w, Qt::Key_Escape);
        QVERIFY(waitFor([&] { return !isOpen(w); }));
        g_currentContext->announceActivation({u"--new-project"_s});
        QVERIFY(waitFor([&] { return isOpen(w); }));
        QCOMPARE(textOf(w, u"projectName"_s), QString());   // a cancelled draft is not kept
        QCOMPARE(posts().size(), 0);
    }

    // Kept last: it signs the person out.
    void sign_out_closes_the_form()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w && openForm(w));
        type(w, u"Private plan"_s);
        knob(u"hold_ms"_s, 600);
        QVERIFY(clickOn(w, u"createProject"_s));
        m_host->session().signOut();
        QVERIFY(waitFor([&] { return !isOpen(w); }));
        QTest::qWait(1200);   // the late answer opens nothing
        QCOMPARE(engineOf(w)->property("selectedProjectId").toString(), QString());
        QCOMPARE(named(w, u"createEngine"_s)->property("name").toString(), QString());
        m_host->session().signIn(u"alex"_s, u"hunter2-secret-pw"_s);
        QVERIFY(m_host->waitSignedIn());
    }
};

QTEST_MAIN(TstProjectsCreate)
#include "tst_projects_create.moc"
