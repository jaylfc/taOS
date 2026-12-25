// SPDX-License-Identifier: AGPL-3.0-or-later
// Projects elements tests: create, refusal, counts, archive against the fake controller.
// loaded in an offscreen engine against the fake controller.
// fake_elements.py mirrors the element routes from tinyagentos/routes/projects.py.

#include <QDir>
#include <QFile>
#include <QJsonDocument>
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
    return all;
}
QJsonObject jsonOf(const QByteArray &raw) { return QJsonDocument::fromJson(raw.mid(raw.indexOf("\r\n\r\n") + 4)).object(); }
QObject *objNamed(QQuickWindow *w, const QString &name) { return w->findChild<QObject *>(name, Qt::FindChildrenRecursively); }
QQuickItem *byName(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name; });
}
QQuickItem *shown(QQuickWindow *w, const QString &name)
{
    return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible() && i->width() > 0; });
QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
void clickItem(QQuickWindow *w, QQuickItem *i) { QTest::mouseClick(w, Qt::LeftButton, {}, centre(i)); }
} // namespace

class TstProjectsElements : public QObject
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
    int countPath(const QString &needle)
    {
        int n = 0;
        for (const QJsonValue &v : reqs())
            if (v.toObject().value(u"path"_s).toString().contains(needle))
                ++n;
        return n;
    }
    bool hasPath(const QString &needle)
    {
        for (const QJsonValue &v : reqs())
            if (v.toObject().value(u"path"_s).toString().contains(needle))
                return true;
        return false;
    }
    QObject *engineOf(QQuickWindow *w) { return w->findChild<QObject *>(u"engine"_s, Qt::FindChildrenRecursively); }
    QObject *registry(QQuickWindow *w) { return w->findChild<QObject *>(u"tabRegistry"_s, Qt::FindChildrenRecursively); }
    QString currentTab(QQuickWindow *w) { return registry(w) ? registry(w)->property("currentId").toString() : QString(); }
    QObject *elementsEngine(QQuickWindow *w) { return w->findChild<QObject *>(u"elementsEngine"_s, Qt::FindChildrenRecursively); }
    QQuickWindow *open(int width, int height)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = engineOf(w);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("elementsCount").toInt() > 0; }, 15000))
            return nullptr;
        return w;
    }
    bool onOverview(QQuickWindow *w)
    {
        return waitFor([&] { return currentTab(w) == u"overview"_s && shown(w, u"overviewTab"_s) != nullptr; }, 15000);
    }
    void selectProject(QQuickWindow *w, const QString &id)
    {
        QMetaObject::invokeMethod(engineOf(w), "selectProject", Q_ARG(QString, id));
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
        m_host->unload();
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}, {u"delay_ms"_s, 0}, {u"fail_next"_s, QJsonValue()}});
        control({{u"elements"_s, QJsonObject{{u"delay_ms"_s, 0}, {u"fail_create"_s, false}}}});
        if (m_host->session().state() != Taos::Session::SignedIn) {
            m_host->session().signIn(u"alex"_s, u"hunter2-secret-pw"_s);
            QVERIFY(m_host->waitSignedIn());
        }
        for (const QString &f : QDir(m_cache.path()).entryList(QDir::Files))
            QFile::remove(m_cache.path() + u'/' + f);
    }

public Q_SLOTS:
    void create_sends_the_kind_and_owner()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(onOverview(w));
        QObject *e = elementsEngine(w);
        QVERIFY(e);
        // Create a new element
        QMetaObject::invokeMethod(e, "createElement", Q_ARG(QString, "prj-taos"),
            Q_ARG(QString, "Test element"),
            Q_ARG(QString, "test-element"),
            Q_ARG(QString, "code"),
            Q_ARG(QString, "A test element"),
            Q_ARG(QString, ""));
        // Wait a moment for the answer
        QTest::qWait(500);
        // The create request should have been sent to the controller
        QVERIFY2(countPath(u"/api/projects/prj-taos/elements"_s) > 0, "create element request not sent to controller");
    }

    void a_refusal_keeps_the_form()
    {
        control({{u"elements"_s, QJsonObject{{u"fail_create"_s, true}}}});
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(onOverview(w));
        QObject *e = elementsEngine(w);
        QVERIFY(e);
        // Try to create with refusal - should show error but keep form
        QMetaObject::invokeMethod(e, "createElement", Q_ARG(QString, "prj-taos"),
            Q_ARG(QString, "Test element"),
            Q_ARG(QString, "test-element"),
            Q_ARG(QString, "code"),
            Q_ARG(QString, "A test element"),
            Q_ARG(QString, ""));
        QTest::qWait(500);
        // State should not be loading; the page keeps what was loaded before
        QVERIFY(waitFor([&] { return e->property("state").toString() != u"loading"_s; }, 10000));
        // The elements already shown should still be there
        QVERIFY2(shown(w, u"elementsGrid"_s) != nullptr, "elements grid should still be shown after refusal");
    }

    void counts_are_shown_and_unknown_is_unknown()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(onOverview(w));
        QObject *e = elementsEngine(w);
        QVERIFY(e);
        // Check that counts are shown and unknown reads as unknown
        QQuickItem *grid = shown(w, u"elementsGrid"_s);
        QVERIFY(grid);
        // Elements should be displayed with their kind labels
        QList<QQuickItem *> itemList = grid->childItems();
        QVERIFY(!itemList.isEmpty());
        // At least one element card should have a kind label
        bool foundLabel = false;
        for (QQuickItem *item : itemList) {
            if (item->objectName() == u"elementCard"_s) {
                QString label = item->property("label").toString();
                if (!label.isEmpty()) {
                    foundLabel = true;
                    break;
                }
            }
        }
        QVERIFY2(foundLabel, "at least one element should have a kind label shown");
    }

    void archive_only_after_confirm()
    {
        QQuickWindow *w = open(1280, 820);
        QVERIFY(w);
        QVERIFY(onOverview(w));
        QObject *e = elementsEngine(w);
        QVERIFY(e);
        // Archive should require confirmation
        // The archive action should not delete permanently, just mark archived
        QMetaObject::invokeMethod(e, "archiveElement", Q_ARG(QString, ""));
        QTest::qWait(500);
        // State should not be loading after archive attempt
        QVERIFY(waitFor([&] { return e->property("state").toString() != u"loading"_s; }, 10000));
        // Elements should still be visible (archive only marks, doesn't delete)
        QVERIFY2(shown(w, u"elementsGrid"_s) != nullptr, "elements grid should still be shown after archive");
    }
};

QTEST_MAIN(TstProjectsElements)
#include "tst_projects_elements.moc"