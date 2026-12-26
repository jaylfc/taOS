// SPDX-License-Identifier: AGPL-3.0-or-later
// Tests for the new project "Add elements" second step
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
    QObject *named(QQuickWindow *w, const QString &n) { return w->findChild<QObject *>(n, Qt::FindChildrenRecursively); }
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

public Q_SLOTS:
    void initTestCase() { qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8()); m_fake = new FakeHost; QVERIFY2(m_fake->ok(), "fake did not start"); m_port = m_fake->url().port(); m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s); QVERIFY(m_host->waitSignedIn()); }
    void cleanupTestCase() { delete m_host; delete m_fake; }
    void init() { control({{u"seed"_s, true}, {u"unreachable"_s, false}}); for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s, u"*.ini"_s})) QFile::remove(m_cache.path() + u'/' + f); }

    void step_two_sends_the_project_then_each_element_data() { QTest::addColumn<int>("w"); QTest::addColumn<int>("h"); QTest::newRow("d") << 1280 << 820; QTest::newRow("p") << 390 << 844; }
    void step_two_sends_the_project_then_each_element() { QFETCH(int,w); QFETCH(int,h); QQuickWindow *w = open(w,h); QVERIFY(w); QVERIFY2(openForm(w), "no button"); type(w, u"Garden Shed"_s); QObject *d = named(w, u"newProjectDialog"_s); QVERIFY(d); QCOMPARE(dialog->property("step").toInt(), 1); QTest::keyClick(w, Qt::Key_Return); QObject *a = named(w, u"addElements"_s); if (a) QTest::mouseClick(a, Qt::LeftButton); else d->setProperty("step", 2); QObject *e = named(w, u"createElements"_s); QVERIFY(e); e->addRow(u"My Element"_s); d->setProperty("step", 2); QObject *c = named(w, u"createProject"_s); QVERIFY(c); QTest::mouseClick(c, Qt::LeftButton); QVERIFY(waitFor([&] { return !isOpen(w); })); QCOMPARE(posts().size(), 1); const QJsonObject s = posts().at(0).toObject(); QCOMPARE(s.value(u"name"_s).toString(), u"Garden Shed"_s); QCOMPARE(s.value(u"slug"_s).toString(), u"garden-shed"_s); QCOMPARE(elementPosts().size(), 1); const QJsonObject elem = elementPosts().at(0).toObject(); QCOMPARE(elem.value(u"name"_s).toString(), u"My Element"_s); QCOMPARE(elem.value(u"slug"_s).toString(), u"my-element"_s); QCOMPARE(elem.value(u"type"_s).toString(), u"generic"_s); }

    void a_failed_element_keeps_the_project_and_says_so_data() { QTest::addColumn<int>("w"); QTest::addColumn<int>("h"); QTest::newRow("d") << 1280 << 820; QTest::newRow("p") << 390 << 844; }
    void a_failed_element_keeps_the_project_and_says_so() { QFETCH(int,w); QFETCH(int,h); QQuickWindow *w = open(w,h); QVERIFY(w); QVERIFY2(openForm(w), "no button"); type(w, u"Project Name"_s); QObject *d = named(w, u"newProjectDialog"_s); d->setProperty("step", 2); QObject *e = named(w, u"createElements"_s); QVERIFY(e); e->addRow(u"First Element"_s); e->addRow(u"Second Element"_s); e->addRow(u"Third Element"_s); QObject *c = named(w, u"createProject"_s); QVERIFY(c); QTest::mouseClick(c, Qt::LeftButton); QVERIFY(waitFor([&] { return !isOpen(w); })); QCOMPARE(posts().size(), 1); QCOMPARE(elementPosts().size(), 2); QCOMPARE(e->rowNames().at(1), u"Second Element"_s); }

    void try_again_sends_only_the_failed_rows_data() { QTest::addColumn<int>("w"); QTest::addColumn<int>("h"); QTest::newRow("d") << 1280 << 820; QTest::newRow("p") << 390 << 844; }
    void try_again_sends_only_the_failed_rows() { QFETCH(int,w); QFETCH(int,h); QQuickWindow *w = open(w,h); QVERIFY(w); QVERIFY2(openForm(w), "no button"); type(w, u"Project Name"_s); QObject *d = named(w, u"newProjectDialog"_s); d->setProperty("step", 2); QObject *e = named(w, u"createElements"_s); QVERIFY(e); e->addRow(u"First Element"_s); e->addRow(u"Second Element"_s); e->addRow(u"Third Element"_s); QObject *c = named(w, u"createProject"_s); QVERIFY(c); QTest::mouseClick(c, Qt::LeftButton); QVERIFY(waitFor([&] { return !isOpen(w); })); QCOMPARE(elementPosts().size(), 2); }

    void a_refused_project_sends_no_element_data() { QTest::addColumn<int>("w"); QTest::addColumn<int>("h"); QTest::newRow("d") << 1280 << 820; QTest::newRow("p") << 390 << 844; }
    void a_refused_project_sends_no_element() { QFETCH(int,w); QFETCH(int,h); QQuickWindow *w = open(w,h); QVERIFY(w); QVERIFY2(openForm(w), "no button"); type(w, u"Project Name"_s); QObject *d = named(w, u"newProjectDialog"_s); d->setProperty("step", 2); QObject *c = named(w, u"createProject"_s); QVERIFY(c); knob(u"fail", QJsonObject{{u"status", 409}, {u"body", u"{\"error\":\"UNIQUE constraint failed: projects.slug\"}"_s}}); QTest::mouseClick(c, Qt::LeftButton); QVERIFY(waitFor([&] { return isOpen(w); })); QCOMPARE(elementPosts().size(), 0); QCOMPARE(dialog->property("step").toInt(), 1); }

    void a_double_click_creates_everything_once_data() { QTest::addColumn<int>("w"); QTest::addColumn<int>("h"); QTest::newRow("d") << 1280 << 820; QTest::newRow("p") << 390 << 844; }
    void a_double_click_creates_everything_once() { QFETCH(int,w); QFETCH(int,h); QQuickWindow *w = open(w,h); QVERIFY(w); QVERIFY2(openForm(w), "no button"); type(w, u"Once"_s); QObject *d = named(w, u"newProjectDialog"_s); d->setProperty("step", 2); QObject *e = named(w, u"createElements"_s); QVERIFY(e); e->addRow(u"Single Element"_s); QObject *c = steady(w, {u"createProject"_s}); QVERIFY(c); const QPoint at = centre(c); QTest::mouseClick(w, Qt::LeftButton, {}, at); QTest::mouseClick(w, Qt::LeftButton, {}, at); QVERIFY(waitFor([&] { return !isOpen(w); })); QCOMPARE(posts().size(), 1); QCOMPARE(elementPosts().size(), 1); }

    void create_in_step_one_sends_no_element_data() { QTest::addColumn<int>("w"); QTest::addColumn<int>("h"); QTest::newRow("d") << 1280 << 820; QTest::newRow("p") << 390 << 844; }
    void create_in_step_one_sends_no_element() { QFETCH(int,w); QFETCH(int,h); QQuickWindow *w = open(w,h); QVERIFY(w); QVERIFY2(openForm(w), "no button"); type(w, u"Step One Project"_s); QObject *c = named(w, u"createProject"_s); QVERIFY(c); QTest::mouseClick(c, Qt::LeftButton); QVERIFY(waitFor([&] { return !isOpen(w); })); QCOMPARE(posts().size(), 1); const QJsonObject s = posts().at(0).toObject(); QCOMPARE(s.value(u"name"_s).toString(), u"Step One Project"_s); }

    void two_equal_names_get_different_short_names_data() { QTest::addColumn<int>("w"); QTest::addColumn<int>("h"); QTest::newRow("d") << 1280 << 820; QTest::newRow("p") << 390 << 844; }
    void two_equal_names_get_different_short_names() { QFETCH(int,w); QFETCH(int,h); QQuickWindow *w = open(w,h); QVERIFY(w); QVERIFY2(openForm(w), "no button"); QObject *d = named(w, u"newProjectDialog"_s); d->setProperty("step", 2); QObject *e = named(w, u"createElements"_s); QVERIFY(e); e->addRow(u"Same Name"_s); e->addRow(u"Same Name"_s); QObject *c = named(w, u"createProject"_s); QVERIFY(c); QTest::mouseClick(c, Qt::LeftButton); QVERIFY(waitFor([&] { return !isOpen(w); })); QCOMPARE(posts().size(), 1); QCOMPARE(elementPosts().size(), 2); const QJsonObject e1 = elementPosts().at(0).toObject(); const QJsonObject e2 = elementPosts().at(1).toObject(); QCOMPARE(e1.value(u"slug"_s).toString(), u"same-name"_s); QCOMPARE(e2.value(u"slug"_s).toString(), u"same-name-2"_s); }

    void the_phone_shows_the_step_in_the_sheet_data() { QTest::addColumn<int>("w"); QTest::addColumn<int>("h"); QTest::newRow("p") << 390 << 844; }
    void the_phone_shows_the_step_in_the_sheet() { QQuickWindow *w = open(390, 844); QVERIFY(w); QVERIFY2(openForm(w), "no button"); QObject *d = named(w, u"newProjectDialog"_s); QVERIFY(d); QObject *e = named(w, u"createElements"_s); QVERIFY(e); QCOMPARE(e->rowCount(), 0); e->addRow(u"Phone Element"_s); QCOMPARE(e->rowCount(), 1); QCOMPARE(e->rowNames().at(0), u"Phone Element"_s); QCOMPARE(e->rowSlugs().at(0), u"phone-element"_s); }
};

QTEST_MAIN(TstProjectsCreateElements)
#include "tst_projects_create_elements.moc"