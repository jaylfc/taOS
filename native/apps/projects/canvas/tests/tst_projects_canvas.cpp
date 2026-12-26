// SPDX-License-Identifier: AGPL-3.0-or-later
// The Canvas tab's live model and its readable outline, loaded in an offscreen
// engine against the fake controller (tests/fake_canvas.py mirrors
// tinyagentos/routes/project_canvas.py on origin/dev): elements come in z
// order, the stream adds, changes and deletes them live, a reconnect
// refetches the list, an unknown kind is kept and labelled, the outline shows
#include "canvasmodel.h"
#include "canvasengine.h"
// every element, and no write request is ever sent. With
// TAOS_CANVAS_SHOTS=<dir> each step is also saved as a picture.
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlComponent>
#include <QQmlContext>
#include <QQmlEngine>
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
QStringList rowLabels(QQuickWindow *w)
{
    QStringList out;
    for (QQuickItem *i : findItems(w->contentItem(), [&](QQuickItem *i) {
             return i->objectName() == u"canvasRowLabel"_s && i->isVisible();
         }))
        out << i->property("text").toString();
    return out;
}
void shot(QQuickWindow *w, const QString &name)
{
    const QString dir = qEnvironmentVariable("TAOS_CANVAS_SHOTS");
    if (dir.isEmpty())
        return;
    QTest::qWait(350);
    QDir().mkpath(dir);
    w->grabWindow().save(dir + u'/' + name + u"-%1x%2.png"_s.arg(w->width()).arg(w->height()));
}
} // namespace

class TstProjectsCanvas : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    QJsonObject control(const QJsonObject &canvas)
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "POST", "/__fake/projects",
                                               QJsonDocument(QJsonObject{{u"canvas"_s, canvas}}).toJson(QJsonDocument::Compact)))
            .object();
    }
    QJsonArray canvasReqs()
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object().value(u"canvas_reqs"_s).toArray();
    }
    // Load the app (for its signed-in session, its default client and its
    // project context) and place the Canvas tab page straight into that engine:
    // the tab stays hidden (TabInfo.ready: false) after this card, so nobody
    // reaches it through the registry yet. The page is given a real context and
    // board and `active: true`, exactly as the layouts would once the tab shows.
    QQuickWindow *openCanvas(int width, int height)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        qWarning() << "DBG: Main load" << (w ? "ok" : "FAILED");
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        qWarning() << "DBG: resized";
        QObject *context = objNamed(w, u"projectContext"_s);
        qWarning() << "DBG: projectContext" << (context ? "found" : "NOT found");
        QObject *board = objNamed(w, u"engine"_s);
        qWarning() << "DBG: board" << (board ? "found" : "NOT found");
        if (!context || !board) { qWarning() << "DBG: no context or board"; return nullptr; }
        context->setProperty("projectId", QStringLiteral("prj-taos"));
        qWarning() << "DBG: projectId set";
        QQmlEngine *engine = QQmlEngine::contextForObject(w)->engine();
        qWarning() << "DBG: engine created";
        engine->rootContext()->setContextProperty(QStringLiteral("canvasContext"), context);
        engine->rootContext()->setContextProperty(QStringLiteral("canvasBoard"), board);
        qWarning() << "DBG: context properties set";
        QQmlComponent comp(engine);
        qWarning() << "DBG: component created";
        comp.setData(
            "import QtQuick 2.0\nimport Taos.Projects 1.0\nimport Taos.Apps 1.0\n"
            "CanvasTab { context: canvasContext; board: canvasBoard; narrow: false; mid: false; "
            "active: true; startupArgs: [] }",
            QUrl(QStringLiteral("qrc:/my.taos.projects/canvas/CanvasTab.qml")));
        if (comp.isError())
            return nullptr;
        QObject *tab = comp.create();
        if (!tab || comp.isError())
            return nullptr;
        tab->setProperty("width", width);
        tab->setProperty("height", height);
        return w;
    }
    QObject *canvasEngine(QQuickWindow *w) { return objNamed(w, u"canvasEngine"_s); }

private Q_SLOTS:
    void initTestCase()
    {
        qputenv("TAOS_PROJECTS_CACHE", m_cache.path().toUtf8());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "fake projects controller did not start");
        m_port = m_fake->url().port();
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.projects"_s);
        QVERIFY(m_host->waitSignedIn());
        qmlRegisterType<Taos::ProjectsApp::CanvasEngine>("Taos.Projects", 1, 0, "CanvasEngine");
        qmlRegisterType<Taos::ProjectsApp::CanvasModel>("Taos.Projects", 1, 0, "CanvasModel");
        // Explicitly register CanvasEngine type for test context
    }
    void cleanupTestCase()
    {
        delete m_host;
        delete m_fake;
    }
    void init()
    {
        control({{u"seed"_s, true}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
    }

    void elements_come_in_z_order()
    {
        QQuickWindow *w = openCanvas(1280, 820);
        QVERIFY2(w, "the Canvas tab did not load");
        QObject *engine = canvasEngine(w);
        QVERIFY(engine);
        QVERIFY2(waitFor([&] { return engine->property("state").toString() == u"ready"_s; }, 15000),
                 qPrintable(engine->property("errorText").toString()));
        QVariantList els = engine->property("elements").toList();
        QCOMPARE(els.size(), 4);
        QStringList ids;
        for (const QVariant &v : els)
            ids << v.toMap().value(u"id"_s).toString();
        QCOMPARE(ids, (QStringList{u"el-ghost"_s, u"el-alpha"_s, u"el-beta"_s, u"el-zeta"_s}));
        QVERIFY2(waitFor([&] { return rowLabels(w).size() == 4; }, 15000), "the outline did not show four elements");
        QStringList labels = rowLabels(w);
        QCOMPARE(labels, (QStringList{u"Frobnicator"_s, u"Open the canvas"_s, u"The spec"_s, u"Review the spec"_s}));
        QVERIFY(withText(w, u"by taos-dev"_s) && withText(w, u"by hognek"_s) && withText(w, u"by agent-x"_s));
        shot(w, u"canvas-z-order"_s);
    }

    void an_unknown_kind_is_kept_and_labelled()
    {
        QQuickWindow *w = openCanvas(1280, 820);
        QVERIFY2(w, "the Canvas tab did not load");
        QObject *engine = canvasEngine(w);
        QVERIFY(waitFor([&] { return engine->property("state").toString() == u"ready"_s; }, 15000));
        QVariantList els = engine->property("elements").toList();
        bool ghost = false;
        for (const QVariant &v : els) {
            QVariantMap m = v.toMap();
            if (m.value(u"id"_s).toString() == u"el-ghost"_s) {
                ghost = true;
                QCOMPARE(m.value(u"kind"_s).toString(), u"frobnicator"_s);
                QCOMPARE(m.value(u"label"_s).toString(), u"Frobnicator"_s);
                QCOMPARE(m.value(u"author"_s).toString(), u"agent-x"_s);
            }
        }
        QVERIFY(ghost);
        QVERIFY(withText(w, u"Frobnicator"_s));
        QVERIFY(withText(w, u"by agent-x"_s));
    }

    void the_outline_has_every_element()
    {
        QQuickWindow *w = openCanvas(1280, 820);
        QVERIFY2(w, "the Canvas tab did not load");
        QObject *engine = canvasEngine(w);
        QVERIFY(waitFor([&] { return engine->property("state").toString() == u"ready"_s; }, 15000));
        QObject *outline = objNamed(w, u"canvasOutline"_s);
        QVERIFY(outline);
        QVERIFY2(waitFor([&] { return outline->property("count").toInt() == 4; }, 15000), "the outline did not fill");
        QCOMPARE(outline->property("count").toInt(), engine->property("elements").toList().size());
        shot(w, u"canvas-outline"_s);
    }

    void live_add_change_and_delete()
    {
        QQuickWindow *w = openCanvas(1280, 820);
        QVERIFY2(w, "the Canvas tab did not load");
        QObject *engine = canvasEngine(w);
        QVERIFY(waitFor([&] { return engine->property("state").toString() == u"ready"_s && engine->property("elements").toList().size() == 4; }, 15000));
        // a new element appears on the stream
        QJsonObject el;
        el.insert(u"id"_s, u"el-new"_s);
        el.insert(u"kind"_s, u"note"_s);
        el.insert(u"payload"_s, QJsonObject{{u"text"_s, u"A new note"_s}});
        el.insert(u"author"_s, u"alex"_s);
        el.insert(u"x"_s, 10); el.insert(u"y"_s, 10); el.insert(u"w"_s, 200); el.insert(u"h"_s, 120);
        el.insert(u"rotation"_s, 0); el.insert(u"z_index"_s, 5); el.insert(u"element_id"_s, QJsonValue::Null);
        control({{u"event"_s, QJsonObject{{u"kind"_s, u"canvas.element_added"_s}, {u"payload"_s, QJsonObject{{u"element"_s, el}}}}}});
        QVERIFY2(waitFor([&] { return withText(w, u"A new note"_s) != nullptr; }, 15000),
                 "the added element never appeared");
        // a change lands on the row in place
        QJsonObject changed = el;
        changed.insert(u"payload"_s, QJsonObject{{u"text"_s, u"A changed note"_s}});
        control({{u"event"_s, QJsonObject{{u"kind"_s, u"canvas.element_updated"_s}, {u"payload"_s, QJsonObject{{u"element"_s, changed}}}}}});
        QVERIFY2(waitFor([&] {
            QQuickItem *t = withText(w, u"A changed note"_s);
            return t && t->property("text").toString() == u"A changed note"_s;
        }, 15000), "the changed element never landed");
        QVERIFY(!withText(w, u"A new note"_s));
        // a deletion removes the row
        control({{u"event"_s, QJsonObject{{u"kind"_s, u"canvas.element_deleted"_s}, {u"payload"_s, QJsonObject{{u"element_id"_s, u"el-new"_s}}}}}});
        QVERIFY2(waitFor([&] { return withText(w, u"A changed note"_s) == nullptr; }, 15000), "the deleted element stayed");
        QCOMPARE(engine->property("elements").toList().size(), 4);
        shot(w, u"canvas-live"_s);
    }

    void a_reconnect_fetches_again()
    {
        QQuickWindow *w = openCanvas(1280, 820);
        QVERIFY2(w, "the Canvas tab did not load");
        QObject *engine = canvasEngine(w);
        QVERIFY(waitFor([&] { return engine->property("state").toString() == u"ready"_s && engine->property("elements").toList().size() == 4; }, 15000));
        QJsonObject fresh1;
        fresh1.insert(u"id"_s, u"el-one"_s);
        fresh1.insert(u"kind"_s, u"link"_s);
        fresh1.insert(u"payload"_s, QJsonObject{{u"url"_s, u"https://taos.my/one"_s}});
        fresh1.insert(u"author"_s, u"hognek"_s);
        fresh1.insert(u"x"_s, 0); fresh1.insert(u"y"_s, 0); fresh1.insert(u"w"_s, 100); fresh1.insert(u"h"_s, 100);
        fresh1.insert(u"rotation"_s, 0); fresh1.insert(u"z_index"_s, 1); fresh1.insert(u"element_id"_s, QJsonValue::Null);
        QJsonObject fresh2;
        fresh2.insert(u"id"_s, u"el-two"_s);
        fresh2.insert(u"kind"_s, u"note"_s);
        fresh2.insert(u"payload"_s, QJsonObject{{u"text"_s, u"After the reconnect"_s}});
        fresh2.insert(u"author"_s, u"taos-dev"_s);
        fresh2.insert(u"x"_s, 0); fresh2.insert(u"y"_s, 0); fresh2.insert(u"w"_s, 100); fresh2.insert(u"h"_s, 100);
        fresh2.insert(u"rotation"_s, 0); fresh2.insert(u"z_index"_s, 2); fresh2.insert(u"element_id"_s, QJsonValue::Null);
        // a new seed ends the open stream; the engine reconnects and fetches again
        control({{u"elements"_s, QJsonArray({fresh2, fresh1})}});
        QVERIFY2(waitFor([&] {
            QVariantList els = engine->property("elements").toList();
            return els.size() == 2 && els.at(0).toMap().value(u"id"_s).toString() == u"el-one"_s
                && els.at(1).toMap().value(u"id"_s).toString() == u"el-two"_s;
        }, 15000), "the reconnect did not refetch the list");
        QVERIFY(withText(w, u"After the reconnect"_s));
        QVERIFY(!withText(w, u"Review the spec"_s));
        shot(w, u"canvas-reconnect"_s);
    }

    void no_write_is_sent()
    {
        QQuickWindow *w = openCanvas(1280, 820);
        QVERIFY2(w, "the Canvas tab did not load");
        QObject *engine = canvasEngine(w);
        QVERIFY(waitFor([&] { return engine->property("state").toString() == u"ready"_s && engine->property("elements").toList().size() == 4; }, 15000));
        QJsonArray reqs = canvasReqs();
        QVERIFY(!reqs.isEmpty());
        for (const QJsonValue &v : reqs) {
            QJsonObject r = v.toObject();
            QCOMPARE(r.value(u"method"_s).toString(), u"GET"_s);
            QVERIFY(r.value(u"path"_s).toString().startsWith(u"/api/projects/prj-taos/canvas"_s));
        }
    }
};

QTEST_MAIN(TstProjectsCanvas)
#include "tst_projects_canvas.moc"
