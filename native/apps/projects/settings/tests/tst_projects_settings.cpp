// SPDX-License-Identifier: AGPL-3.0-or-later
// The Settings tab of the Projects app, loaded in an offscreen engine against the fake controller
// (projects/tests/fake_projects_controller.py mirrors routes/projects.py): rename/describe with
// Save and Undo, taken-name suggestions, archive/delete flows, archived list with Bring back, and
// keeping typed text on failures.
#include <QDir>
#include <QFile>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTemporaryDir>

#include "../../tests/shellhelpers.h"

using namespace Qt::StringLiterals;

namespace {
QObject *tabRoot(QQuickWindow *w)
{
    return findItem(w->contentItem(), [](QQuickItem *i) { return i->objectName() == u"settingsTab"_s; });
}
QObject *objNamed(QQuickWindow *w, const QString &name)
{
    QQuickItem *t = qobject_cast<QQuickItem *>(tabRoot(w));
    if (!t)
        return nullptr;
    return t->objectName() == name ? static_cast<QObject *>(t) : t->findChild<QObject *>(name, Qt::FindChildrenRecursively);
}
QQuickItem *itemNamed(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *shownItem(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible() && i->width() > 0; });
}
QQuickItem *withText(QQuickWindow *w, const QString &text)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) {
        return i->isVisible() && i->property("text").toString().contains(text);
    });
}
QString fieldText(QQuickWindow *w, const QString &name)
{
    QQuickItem *i = shownItem(w, name);
    return i ? i->property("text").toString() : QString();
}
void setField(QQuickWindow *w, const QString &name, const QString &value)
{
    QQuickItem *i = shownItem(w, name);
    QVERIFY(i);
    i->setProperty("text", value);
}
bool clickName(QQuickWindow *w, const QString &name)
{
    QQuickItem *i = steady(w, {name});
    if (!i || !i->isEnabled())
        return false;
    clickItem(w, i);
    return true;
}
// A raw request to the fake controller that carries the bearer token the fake accepts.
QByteArray rawAuthed(quint16 port, const char *method, const QByteArray &path, const QByteArray &body)
{
    QTcpSocket s;
    s.connectToHost(u"127.0.0.1"_s, port);
    if (!s.waitForConnected(3000))
        return {};
    s.write(QByteArray(method) + " " + path + " HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer local-token-123\r\nConnection: close\r\nContent-Length: "
            + QByteArray::number(body.size()) + "\r\n\r\n" + body);
    s.waitForBytesWritten(3000);
    QByteArray all;
    while (s.waitForReadyRead(3000))
        all += s.readAll();
    all += s.readAll();
    return all.mid(all.indexOf("\r\n\r\n") + 4);
}
// Scroll the settings page until `name` lies inside the window and stays at one place. The page
// can still grow after it has opened, so one scroll and a fixed wait are not enough: the item is
// looked up and brought into view again in every round.
bool scrollTo(QQuickWindow *w, const QString &name)
{
    QPointF last(-1, -1);
    int still = 0;
    const bool rested = waitFor([&] {
        QObject *root = tabRoot(w);
        if (!root)
            return false;
        QMetaObject::invokeMethod(root, "revealItem", Q_ARG(QVariant, name));
        QQuickItem *item = shownItem(w, name);
        if (!item) {
            still = 0;
            return false;
        }
        const QRectF box = item->mapRectToScene(QRectF(0, 0, item->width(), item->height()));
        still = QRectF(0, 0, w->width(), w->height()).contains(box) && box.center() == last ? still + 1 : 0;
        last = box.center();
        return still >= 5;
    }, 8000);
    if (!rested) {
        QQuickItem *page = findItem(w->contentItem(), [](QQuickItem *i) {
            return i->isVisible() && i->parentItem() && i->parentItem()->objectName() == u"settingsScroll"_s && i->property("contentY").isValid();
        });
        qWarning() << name << "last centre" << last << "contentY" << (page ? page->property("contentY") : QVariant())
                   << "contentHeight" << (page ? page->property("contentHeight") : QVariant()) << "height" << (page ? page->height() : -1);
    }
    return rested;
}
} // namespace

class TstProjectsSettings : public QObject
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
    QJsonArray reqs()
    {
        return jsonOf(httpRaw(m_port, "GET", "/__fake/projects", {})).value(u"reqs"_s).toArray();
    }
    QJsonArray reqsOf(const QString &method, const QString &pathPart)
    {
        QJsonArray out;
        for (const QJsonValue &v : reqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() == method && o.value(u"path"_s).toString().contains(pathPart))
                out << o;
        }
        return out;
    }
    int countMethod(const QString &method, const QString &pathPart) { return reqsOf(method, pathPart).size(); }

    QQuickWindow *openTab(int width = 1280, int height = 820, const QString &project = u"prj-taos"_s)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = w->findChild<QObject *>(u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        if (project != u"prj-taos"_s)
            QMetaObject::invokeMethod(e, "selectProject", Q_ARG(QString, project));
        if (!waitFor([&] { QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s); return reg && reg->property("ids").toStringList().contains(u"settings"_s); }, 8000))
            return nullptr;
        QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s);
        QMetaObject::invokeMethod(reg, "pick", Q_ARG(QVariant, u"settings"_s));
        if (!waitFor([&] { auto *p = qobject_cast<QQuickItem *>(tabRoot(w)); return p && p->isVisible() && objNamed(w, u"settingsEngine"_s); }, 8000))
            return nullptr;
        QObject *se = objNamed(w, u"settingsEngine"_s);
        if (!waitFor([&] { return se->property("state").toString() == u"ready"_s; }, 8000))
            return nullptr;
        return w;
    }

    void failNext(int status, const QString &error, const QString &path, const QString &method = QString())
    {
        QJsonObject f{{u"status"_s, status}, {u"error"_s, error}, {u"path"_s, path}};
        if (!method.isEmpty())
            f.insert(u"method"_s, method);
        control({{u"settings"_s, QJsonObject{{u"fail_next"_s, f}}}});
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
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"fail_next"_s, QJsonValue()}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s, u"*.ini"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
    }
    void cleanup() { m_host->unload(); }

    void a_taken_name_offers_suggestions()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "settings tab did not open");
        QObject *se = objNamed(w, u"settingsEngine"_s);
        QVERIFY(se);
        QVERIFY2(waitFor([&] { return se->property("name").toString() == u"taOS"_s; }, 4000),
                 qPrintable(u"state="_s + se->property("state").toString() + u" name="_s + se->property("name").toString()
                            + u" err="_s + se->property("errorText").toString() + u" pid="_s + se->property("projectId").toString()));
        QVERIFY(waitFor([&] { return fieldText(w, u"projectNameField"_s) == u"taOS"_s; }, 4000));
        QCOMPARE(fieldText(w, u"projectDescriptionField"_s), u"The OS itself"_s);

        setField(w, u"projectNameField"_s, u"Website"_s);
        QVERIFY(clickName(w, u"saveProjectButton"_s));
        QVERIFY(waitFor([&] { return countMethod(u"PATCH"_s, u"/api/projects/prj-taos"_s) >= 1; }, 8000));
        QTest::qWait(400);

        QVERIFY2(shownItem(w, u"projectNameField"_s), "name field missing after refusal");
        QCOMPARE(fieldText(w, u"projectNameField"_s), u"Website"_s); // typed name kept
        QQuickItem *err = shownItem(w, u"settingsNameError"_s);
        QVERIFY2(err, "no name error shown");
        QVERIFY(err->property("text").toString().contains(u"already"_s, Qt::CaseInsensitive));

        // suggestions are buttons; clicking one applies it
        QQuickItem *sug = nullptr;
        QVERIFY2(waitFor([&] {
            sug = findItem(w->contentItem(), [](QQuickItem *i) {
                return i->objectName().startsWith(u"suggestion-"_s) && i->isVisible() && i->isEnabled();
            });
            return sug != nullptr;
        }, 4000), "no name suggestion button");
        const QString suggested = sug->property("text").toString();
        QVERIFY(!suggested.isEmpty());
        clickItem(w, sug);
        QVERIFY(waitFor([&] { return fieldText(w, u"projectNameField"_s) == suggested; }, 4000));
    }

    void delete_needs_the_name_typed()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "settings tab did not open");

        QVERIFY2(scrollTo(w, u"deleteProjectButton"_s), "the button did not come to rest inside the window");
        QVERIFY(clickName(w, u"deleteProjectButton"_s));
        QVERIFY2(waitFor([&] { return shownItem(w, u"deleteConfirmField"_s) != nullptr; }, 4000),
                 "delete confirmation field did not appear");
        QQuickItem *confirm = shownItem(w, u"confirmDeleteProjectButton"_s);
        QVERIFY(confirm);
        QVERIFY2(!confirm->isEnabled(), "delete confirm should be disabled until name matches");

        setField(w, u"deleteConfirmField"_s, u"taos"_s);
        QVERIFY2(!confirm->isEnabled(), "wrong case/name should not enable delete");

        setField(w, u"deleteConfirmField"_s, u"taOS"_s);
        QVERIFY(waitFor([&] { return confirm->isEnabled(); }, 4000));
        QVERIFY2(scrollTo(w, u"confirmDeleteProjectButton"_s), "the button did not come to rest inside the window");
        clickItem(w, steady(w, {u"confirmDeleteProjectButton"_s}));
        QVERIFY(waitFor([&] { return countMethod(u"DELETE"_s, u"/api/projects/prj-taos"_s) >= 1; }, 8000));
    }

    void archive_moves_to_the_next_project()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "settings tab did not open");
        QObject *engine = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(engine);
        QCOMPARE(engine->property("selectedProjectId").toString(), u"prj-taos"_s);

        QVERIFY2(scrollTo(w, u"archiveProjectButton"_s), "the button did not come to rest inside the window");
        QVERIFY(clickName(w, u"archiveProjectButton"_s));
        QVERIFY(waitFor([&] { return shownItem(w, u"confirmArchiveProjectButton"_s) != nullptr; }, 4000));
        QVERIFY2(scrollTo(w, u"confirmArchiveProjectButton"_s), "the button did not come to rest inside the window");
        clickItem(w, steady(w, {u"confirmArchiveProjectButton"_s}));

        QVERIFY(waitFor([&] { return countMethod(u"POST"_s, u"/api/projects/prj-taos/archive"_s) >= 1; }, 8000));
        QVERIFY(waitFor([&] {
            const QString sel = engine->property("selectedProjectId").toString();
            return !sel.isEmpty() && sel != u"prj-taos"_s;
        }, 8000));
        QVERIFY2(waitFor([&] { return !shownItem(w, u"project-prj-taos"_s); }, 4000), "the archived project is still in the sidebar");
    }

    void bring_back_returns_the_project()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "settings tab did not open");
        // Archive prj-site via the fake controller (authenticated), then reload the archived list.
        rawAuthed(m_port, "POST", "/api/projects/prj-site/archive", QByteArray());
        QMetaObject::invokeMethod(w->findChild<QObject *>(u"engine"_s), "reloadProjects");
        QVERIFY(waitFor([&] { return shownItem(w, u"project-prj-site"_s) == nullptr; }, 8000));
        // reload archived list
        QObject *se = objNamed(w, u"settingsEngine"_s);
        QVERIFY(se);
        QMetaObject::invokeMethod(se, "loadArchived");
        QVERIFY(waitFor([&] {
            QQuickItem *row = shownItem(w, u"archived-prj-site"_s);
            return row != nullptr;
        }, 8000));

        QVERIFY2(scrollTo(w, u"unarchive-prj-site"_s), "the button did not come to rest inside the window");
        QQuickItem *bring = steady(w, {u"unarchive-prj-site"_s});
        QVERIFY2(bring, "bring back button missing");
        clickItem(w, bring);
        QVERIFY(waitFor([&] { return countMethod(u"POST"_s, u"/api/projects/prj-site/unarchive"_s) >= 1; }, 8000));
        QVERIFY(waitFor([&] { return shownItem(w, u"archived-prj-site"_s) == nullptr; }, 8000));
        QVERIFY2(waitFor([&] { return shownItem(w, u"project-prj-site"_s) != nullptr; }, 8000), "it is not back in the sidebar");
    }

    void a_failure_keeps_the_text()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "settings tab did not open");

        setField(w, u"projectNameField"_s, u"Renamed"_s);
        setField(w, u"projectDescriptionField"_s, u"new description"_s);

        failNext(500, u"boom"_s, u"/api/projects/prj-taos"_s, u"PATCH"_s);
        QVERIFY(clickName(w, u"saveProjectButton"_s));
        QVERIFY(waitFor([&] { return countMethod(u"PATCH"_s, u"/api/projects/prj-taos"_s) >= 1; }, 8000));
        QTest::qWait(400);

        QCOMPARE(fieldText(w, u"projectNameField"_s), u"Renamed"_s);
        QCOMPARE(fieldText(w, u"projectDescriptionField"_s), u"new description"_s);
        QVERIFY2(shownItem(w, u"settingsActionError"_s) != nullptr, "action error not shown");
        QVERIFY(shownItem(w, u"saveProjectButton"_s)->isEnabled());
    }

    void a_new_name_shows_in_the_header_and_the_sidebar()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "settings tab did not open");
        setField(w, u"projectNameField"_s, u"Garden "_s);
        QVERIFY(clickName(w, u"saveProjectButton"_s));
        QObject *engine = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(waitFor([&] { return engine->property("selectedProjectName").toString() == u"Garden"_s; }, 8000));
        QCOMPARE(engine->property("selectedProjectId").toString(), u"prj-taos"_s);
        // the space at the end is no change that waits to be saved
        QVERIFY(waitFor([&] { return !objNamed(w, u"settingsEngine"_s)->property("dirty").toBool(); }, 4000));
    }

    void an_empty_name_is_not_sent()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "settings tab did not open");
        const int before = countMethod(u"PATCH"_s, u"/api/projects/prj-taos"_s);
        setField(w, u"projectNameField"_s, u"  "_s);
        QVERIFY(clickName(w, u"saveProjectButton"_s));
        QVERIFY(waitFor([&] { return shownItem(w, u"settingsNameError"_s) != nullptr; }, 4000));
        QCOMPARE(countMethod(u"PATCH"_s, u"/api/projects/prj-taos"_s), before);
    }

    void a_question_does_not_follow_to_the_next_project()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "settings tab did not open");
        QVERIFY2(scrollTo(w, u"archiveProjectButton"_s), "the button did not come to rest inside the window");
        QVERIFY(clickName(w, u"archiveProjectButton"_s));
        QVERIFY(waitFor([&] { return shownItem(w, u"confirmArchiveProjectButton"_s) != nullptr; }, 4000));
        QMetaObject::invokeMethod(w->findChild<QObject *>(u"engine"_s), "selectProject", Q_ARG(QString, u"prj-site"_s));
        // another project opens on its own tab, so Settings is picked again there
        QObject *board = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(waitFor([&] { return board->property("selectedProjectId").toString() == u"prj-site"_s && board->property("state").toString() == u"ready"_s; }, 8000));
        QMetaObject::invokeMethod(w->findChild<QObject *>(u"tabRegistry"_s), "pick", Q_ARG(QVariant, u"settings"_s));
        QVERIFY(waitFor([&] { return objNamed(w, u"settingsEngine"_s) != nullptr; }, 8000));
        QObject *se = objNamed(w, u"settingsEngine"_s);
        QVERIFY(waitFor([&] { return se->property("projectId").toString() == u"prj-site"_s && se->property("state").toString() == u"ready"_s; }, 8000));
        QVERIFY2(!shownItem(w, u"confirmArchiveProjectButton"_s), "the archive question now stands for another project");
    }

    void delete_asks_for_the_saved_name()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "settings tab did not open");
        setField(w, u"projectNameField"_s, u"Not saved"_s);
        QVERIFY2(scrollTo(w, u"deleteProjectButton"_s), "the button did not come to rest inside the window");
        QVERIFY(clickName(w, u"deleteProjectButton"_s));
        QVERIFY(waitFor([&] { return shownItem(w, u"deleteConfirmField"_s) != nullptr; }, 4000));
        setField(w, u"deleteConfirmField"_s, u"Not saved"_s);
        QVERIFY(!shownItem(w, u"confirmDeleteProjectButton"_s)->isEnabled());
        setField(w, u"deleteConfirmField"_s, u"taOS"_s);
        QVERIFY(waitFor([&] { return shownItem(w, u"confirmDeleteProjectButton"_s)->isEnabled(); }, 4000));
    }

    void the_last_project_leaves_the_empty_screen()
    {
        QQuickWindow *w = openTab();
        QVERIFY2(w, "settings tab did not open");
        QObject *engine = w->findChild<QObject *>(u"engine"_s);
        for (const char *id : {"prj-taos", "prj-site", "prj-empty", "prj-locked"})
            rawAuthed(m_port, "POST", QByteArray("/api/projects/") + id + "/archive", QByteArray());
        for (const char *id : {"prj-site", "prj-empty", "prj-locked", "prj-taos"})
            QMetaObject::invokeMethod(engine, "leaveProject", Q_ARG(QString, QString::fromLatin1(id)));
        QVERIFY(waitFor([&] { return engine->property("state").toString() == u"noprojects"_s; }, 8000));
        QCOMPARE(engine->property("selectedProjectId").toString(), QString());
    }
};

QTEST_MAIN(TstProjectsSettings)
#include "tst_projects_settings.moc"
