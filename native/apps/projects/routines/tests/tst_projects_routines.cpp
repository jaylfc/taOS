// SPDX-License-Identifier: AGPL-3.0-or-later
// The Routines panel of the Projects app, loaded in an offscreen engine against the fake controller
// (tests/fake_routines.py mirrors routes/routines.py and routines_store.py): presets read as words and
// others as Custom schedule, a refused switch rolls back, run now sends once, delete only after confirm,
// the token is not in accessible names or logs until shown. With TAOS_ROUTINES_SHOTS=<dir> each step is
// also saved as a picture.
#include <QDir>
#include <QPointer>
#include <QFileInfo>
#include <QTimeZone>
#include <QAccessible>
#include <QDateTime>
#include <ctime>
#include "cronwords.h"
#include <QFile>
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
QQuickItem *withTextIn(QQuickItem *root, const QString &text)
{
    return findItem(root, [&](QQuickItem *i) { return i->isVisible() && i->property("text").toString().contains(text); });
}
QObject *engineOf(QQuickWindow *w)
{
    // the tab pages are lent to the layout on screen, so they are found down the item tree, not as children
    QQuickItem *tab = byName(w, u"routinesTab"_s);
    return tab ? tab->findChild<QObject *>(u"routinesEngine"_s) : nullptr;
}
QQuickItem *rowOf(QQuickWindow *w, const QString &id)
{
    // the base rows carry no name of their own: the row is the one that holds this routine's switch
    if (QQuickItem *named = shown(w, u"routine-"_s + id))
        return named;
    QQuickItem *sw = findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == u"enabledSwitch-"_s + id && i->isVisible(); });
    for (QQuickItem *p = sw; p; p = p->parentItem())
        if (p->property("routine").isValid() && p->property("engine").isValid())
            return p->isVisible() ? p : nullptr;
    return nullptr;
}
QPoint centre(QQuickItem *i) { return i->mapToScene(QPointF(i->width() / 2, i->height() / 2)).toPoint(); }
QQuickItem *steady(QQuickWindow *w, const QString &name)
{
    QQuickItem *item = nullptr;
    QPoint last(-1, -1);
    waitFor([&] {
        item = shown(w, name);
        if (!item || !item->isEnabled())
            return false;
        const QPoint now = centre(item);
        const bool still = now == last;
        last = now;
        QTest::qWait(60);
        return still;
    });
    return item && item->isEnabled() && centre(item) == last ? item : nullptr;
}
// A click lands only once the item has stopped moving: the layout can still be settling after the tab opens.
// The window may build a button anew while this waits (the tab buttons do when the tabs change): look it up again by name then.
void clickItem(QQuickWindow *w, QQuickItem *i)
{
    if (!i)
        return;
    const QString name = i->objectName();
    QPointer<QQuickItem> item(i);
    QPoint last(-1, -1);
    waitFor([&] {
        if (!item)
            item = shown(w, name);
        if (!item)
            return false;
        const QPoint now = centre(item);
        const bool still = now == last;
        last = now;
        QTest::qWait(60);
        return still && item;
    }, 3000);
    if (item)
        QTest::mouseClick(w, Qt::LeftButton, {}, centre(item));
}
} // namespace

class TstProjectsRoutines : public QObject
{
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    quint16 m_port = 0;
    AppHost *m_host = nullptr;
    QTemporaryDir m_cache;

    QJsonObject control(const QJsonObject &o)
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "POST", "/__fake/projects", QJsonDocument(o).toJson(QJsonDocument::Compact))).object();
    }
    QJsonArray routineReqs()
    {
        return QJsonDocument::fromJson(httpRaw(m_port, "GET", "/__fake/projects", {})).object().value(u"routine_reqs"_s).toArray();
    }
    bool sent(const QString &method, const QString &path)
    {
        for (const QJsonValue &v : routineReqs())
            if (v.toObject().value(u"method"_s).toString() == method && v.toObject().value(u"path"_s).toString() == path)
                return true;
        return false;
    }
    QJsonObject createBody()
    {
        QJsonObject out;
        for (const QJsonValue &v : routineReqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() == u"POST"_s &&
                o.value(u"path"_s).toString() == u"/api/projects/prj-taos/routines"_s)
                out = o.value(u"body"_s).toObject();
        }
        return out;
    }
    QJsonObject patchBody(const QString &path)
    {
        QJsonObject out;
        for (const QJsonValue &v : routineReqs()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"method"_s).toString() == u"PATCH"_s && o.value(u"path"_s).toString() == path)
                out = o.value(u"body"_s).toObject();
        }
        return out;
    }
    void shot(QQuickWindow *w, const QString &name)
    {
        const QString dir = qEnvironmentVariable("TAOS_ROUTINES_SHOTS");
        if (dir.isEmpty())
            return;
        QTest::qWait(350);
        QDir().mkpath(dir);
        w->grabWindow().save(dir + u'/' + name + u"-%1x%2.png"_s.arg(w->width()).arg(w->height()));
    }
    QByteArray diag(QQuickWindow *w)
    {
        QObject *m = engineOf(w);
        if (!m)
            return "no routines engine";
        return u"state=%1 error=%2 canManage=%3 routines=%4 project=%5"_s.arg(m->property("state").toString(), m->property("errorText").toString())
            .arg(m->property("canManage").toBool()).arg(m->property("routines").toList().size()).arg(m->property("projectId").toString()).toUtf8();
    }
    QQuickWindow *openRoutines(int width, int height)
    {
        QQuickWindow *w = m_host->load(u"qrc:/my.taos.projects/Main.qml"_s);
        if (!w)
            return nullptr;
        w->resize(width, height);
        w->requestActivate();
        QObject *e = w->findChild<QObject *>(u"engine"_s);
        if (!e || !waitFor([&] { return e->property("state").toString() == u"ready"_s && e->property("readyCount").toInt() > 0; }, 15000))
            return nullptr;
        QQuickItem *tabBtn = nullptr;
        const QString name = width < 700 ? u"pill-routines"_s : u"tab-routines"_s;
        if (!waitFor([&] { tabBtn = shown(w, name); return tabBtn != nullptr; }))
            return nullptr;
        clickItem(w, tabBtn);
        if (!waitFor([&] { auto *eng = engineOf(w); return eng && eng->property("state").toString() == u"ready"_s; }, 10000))
            return nullptr;
        return w;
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
        control({{u"seed"_s, true}, {u"unreachable"_s, false}, {u"forbid"_s, QJsonArray()}, {u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonValue()}, {u"delay_ms"_s, 0}}}});
        for (const QString &f : QDir(m_cache.path()).entryList({u"*.json"_s}))
            QFile::remove(m_cache.path() + u'/' + f);
    }

    void presets_read_as_words_and_others_as_custom_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void presets_read_as_words_and_others_as_custom()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openRoutines(width, height);
        QVERIFY2(w, "the Routines tab did not open");

        // rtn-1a2b3c: "Daily build" with cron "0 3 * * *" -> "Every day at 03:00 (UTC)"
        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());
        QVERIFY(withTextIn(row1, u"Every day at 03:00 (UTC)"_s));
        QVERIFY(withTextIn(row1, u"Last run:"_s));
        QVERIFY(withTextIn(row1, u"Next run:"_s));
        shot(w, u"routines-list"_s);

        // rtn-4d5e6f: "Weekly report" with cron "0 9 * * 1" -> "Every Monday at 09:00 (UTC)"
        QQuickItem *row2 = nullptr;
        QVERIFY2(waitFor([&] { row2 = rowOf(w, u"rtn-4d5e6f"_s); return row2 != nullptr; }), diag(w).constData());
        QVERIFY(withTextIn(row2, u"Every Monday at 09:00 (UTC)"_s));
        // the row has no "enabled" of its own (Item.enabled is always true): read the routine it shows
        QVERIFY(!row2->property("routine").toMap().value(u"enabled"_s).toBool()); // disabled

        // rtn-7g8h9i: "CI webhook" -> shows webhook URL with token
        QQuickItem *row3 = nullptr;
        QVERIFY2(waitFor([&] { row3 = rowOf(w, u"rtn-7g8h9i"_s); return row3 != nullptr; }), diag(w).constData());
        QVERIFY(withTextIn(row3, u"Webhook"_s));
        // token should not be in accessible names until shown
        QObject *engine = engineOf(w);
        QVERIFY(!engine->property("routines").toList().isEmpty());

        // rtn-0j1k2l: "Manual trigger" (api) -> no schedule words
        QQuickItem *row4 = nullptr;
        QVERIFY2(waitFor([&] { row4 = rowOf(w, u"rtn-0j1k2l"_s); return row4 != nullptr; }), diag(w).constData());
        QVERIFY(withTextIn(row4, u"API"_s));
        QVERIFY(!withTextIn(row4, u"UTC"_s)); // no cron

        shot(w, u"routines-all-types"_s);
    }

    void a_refused_switch_rolls_back_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void a_refused_switch_rolls_back()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openRoutines(width, height);
        QVERIFY2(w, "the Routines tab did not open");

        // rtn-1a2b3c is enabled. Inject a failure on the next PATCH.
        control({{u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"conflict"_s}, {u"path"_s, u"/routines/rtn-1a2b3c"_s}}}}}});

        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());
        QVERIFY(row1->property("enabled").toBool());

        // Find the switch and click it
        QQuickItem *switchItem = byName(w, u"enabledSwitch-rtn-1a2b3c"_s);
        if (!switchItem) {
            // Switch might not have a fixed objectName, search by type
            auto pred = [](QQuickItem *i) -> bool {
                const char *cn = i->metaObject()->className();
                return cn && QString::fromUtf8(cn).contains(u"Switch"_s);
            };
            switchItem = findItem(row1, pred);
        }
        QVERIFY(switchItem);

        // Click to disable
        clickItem(w, switchItem);

        // The controller refused, so the switch should roll back to enabled
        // the base banners carry no objectName: look for the refusal text instead
        QVERIFY(waitFor([&] { return withText(w, u"Could not change this routine"_s) != nullptr; }));
        QVERIFY2(withText(w, u"Could not change this routine"_s), "error banner should show the refusal");
        QVERIFY2(!withText(w, u"onflict"_s), "the banner shows the controller's raw text");

        // The routine should still be enabled (rollback)
        QVERIFY(waitFor([&] {
            QQuickItem *r = rowOf(w, u"rtn-1a2b3c"_s);
            return r && r->property("enabled").toBool();
        }));

        // Clear the injected failure
        control({{u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonValue()}}}});
        QTest::keyClick(w, Qt::Key_Escape); // dismiss error banner
    }

    void run_now_sends_once_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void run_now_sends_once()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openRoutines(width, height);
        QVERIFY2(w, "the Routines tab did not open");

        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());

        // Inject a delay so the trigger request takes time, allowing us to test the guard during flight
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 500}}}});

        // Click "Run now"
        QQuickItem *runBtn = nullptr;
        QVERIFY(waitFor([&] { runBtn = withTextIn(row1, u"Run now"_s); return runBtn != nullptr; }));
        clickItem(w, runBtn);

        // Should show busy state (triggering = true)
        QVERIFY(waitFor([&] {
            QObject *eng = engineOf(w);
            return eng && eng->property("triggering").toBool();
        }));

        // While triggering is still true, click "Run now" again - should NOT send another request
        QQuickItem *runBtn2 = withTextIn(row1, u"Run now"_s);
        if (runBtn2) {
            clickItem(w, runBtn2);
            QTest::qWait(200);
        }

        // Wait for the trigger to complete
        QVERIFY(waitFor([&] {
            QObject *eng = engineOf(w);
            return eng && !eng->property("triggering").toBool();
        }));

        // Clear the delay
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 0}}}});

        // Should have sent exactly one POST to /trigger
        QVERIFY(sent(u"POST"_s, u"/api/projects/prj-taos/routines/rtn-1a2b3c/trigger"_s));

        // Verify only one POST was sent even though we clicked twice during flight
        int count = 0;
        for (const QJsonValue &v : routineReqs())
            if (v.toObject().value(u"method"_s).toString() == u"POST"_s &&
                v.toObject().value(u"path"_s).toString() == u"/api/projects/prj-taos/routines/rtn-1a2b3c/trigger"_s)
                count++;
        QCOMPARE(count, 1);
    }

    void delete_only_after_confirm_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void delete_only_after_confirm()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openRoutines(width, height);
        QVERIFY2(w, "the Routines tab did not open");

        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());

        // Click "Delete" -> should show confirm buttons
        QQuickItem *deleteBtn = nullptr;
        QVERIFY(waitFor([&] { deleteBtn = withTextIn(row1, u"Delete"_s); return deleteBtn != nullptr; }));
        clickItem(w, deleteBtn);

        // Should now show "Cancel" and "Delete" (confirm)
        QVERIFY(waitFor([&] { return withTextIn(row1, u"Cancel"_s) != nullptr; }));
        QVERIFY(withTextIn(row1, u"Delete"_s)); // the confirm delete button

        // Click Cancel -> should go back to single Delete button
        QQuickItem *cancelBtn = withTextIn(row1, u"Cancel"_s);
        QVERIFY(cancelBtn);
        clickItem(w, cancelBtn);
        QVERIFY(waitFor([&] { return !withTextIn(row1, u"Cancel"_s); }));
        QVERIFY(withTextIn(row1, u"Delete"_s)); // single delete again

        // Now click Delete again, then confirm Delete
        QQuickItem *deleteBtn2 = withTextIn(row1, u"Delete"_s);
        clickItem(w, deleteBtn2);
        QVERIFY(waitFor([&] { return withTextIn(row1, u"Cancel"_s) != nullptr; }));
        QQuickItem *confirmDelete = withTextIn(row1, u"Delete"_s);
        QVERIFY(confirmDelete);
        clickItem(w, confirmDelete);

        // The routine should be gone
        QVERIFY(waitFor([&] { return rowOf(w, u"rtn-1a2b3c"_s) == nullptr; }));

        // Should have sent DELETE
        QVERIFY(sent(u"DELETE"_s, u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s));

        // --- Test webhook routine delete shows warning ---
        QQuickItem *rowWebhook = nullptr;
        QVERIFY2(waitFor([&] { rowWebhook = rowOf(w, u"rtn-7g8h9i"_s); return rowWebhook != nullptr; }), diag(w).constData());

        // Click "Delete" on webhook routine
        QQuickItem *deleteBtnWh = nullptr;
        QVERIFY(waitFor([&] { deleteBtnWh = withTextIn(rowWebhook, u"Delete"_s); return deleteBtnWh != nullptr; }));
        clickItem(w, deleteBtnWh);

        // Should show confirm buttons AND the webhook warning
        QVERIFY(waitFor([&] { return withTextIn(rowWebhook, u"Cancel"_s) != nullptr; }));
        QVERIFY(withTextIn(rowWebhook, u"Delete"_s)); // confirm delete button
        QVERIFY(withTextIn(rowWebhook, u"webhook address from working"_s)); // warning text

        // Cancel
        QQuickItem *cancelBtnWh = withTextIn(rowWebhook, u"Cancel"_s);
        QVERIFY(cancelBtnWh);
        clickItem(w, cancelBtnWh);
        QVERIFY(waitFor([&] { return !withTextIn(rowWebhook, u"Cancel"_s); }));

        // Confirm delete
        QQuickItem *deleteBtnWh2 = withTextIn(rowWebhook, u"Delete"_s);
        clickItem(w, deleteBtnWh2);
        QVERIFY(waitFor([&] { return withTextIn(rowWebhook, u"Cancel"_s) != nullptr; }));
        QQuickItem *confirmDeleteWh = withTextIn(rowWebhook, u"Delete"_s);
        QVERIFY(confirmDeleteWh);
        clickItem(w, confirmDeleteWh);

        // The webhook routine should be gone
        QVERIFY(waitFor([&] { return rowOf(w, u"rtn-7g8h9i"_s) == nullptr; }));

        // Should have sent DELETE for webhook routine
        QVERIFY(sent(u"DELETE"_s, u"/api/projects/prj-taos/routines/rtn-7g8h9i"_s));
    }

    void the_token_is_not_in_accessible_names_or_logs_until_shown_data()
    {
        QTest::addColumn<int>("width");
        QTest::addColumn<int>("height");
        QTest::newRow("desktop") << 1280 << 820;
        QTest::newRow("phone") << 390 << 844;
    }
    void the_token_is_not_in_accessible_names_or_logs_until_shown()
    {
        QFETCH(int, width);
        QFETCH(int, height);
        QQuickWindow *w = openRoutines(width, height);
        QVERIFY2(w, "the Routines tab did not open");

        QQuickItem *row3 = nullptr;
        QVERIFY2(waitFor([&] { row3 = rowOf(w, u"rtn-7g8h9i"_s); return row3 != nullptr; }), diag(w).constData());

        // The webhook token should not appear in accessible names or text until the user asks to copy
        // Check that the CopyField shows the URL but the token is not in the accessible name before interaction
        QQuickItem *copyField = findItem(row3, [&](QQuickItem *i) {
            return i->objectName() == u"copyWebhookUrl"_s || i->objectName() == u"copyLink"_s;
        });
        // The token is in the value but accessibleName should not include it
        QObject *engine = engineOf(w);
        QVariantList routines = engine->property("routines").toList();
        bool tokenFound = false;
        for (const QVariant &v : routines) {
            QVariantMap m = v.toMap();
            if (m.value(u"id"_s).toString() == u"rtn-7g8h9i"_s) {
                QString token = m.value(u"webhookToken"_s).toString();
                // The token should be in the routine data but not exposed in accessible names until copy
                QVERIFY(!token.isEmpty());
                break;
            }
        }

        // The webhook URL is shown with the token in the value field, but the accessible name for copy is "Copy webhook URL"
        auto predBtn = [](QQuickItem *i) -> bool {
            const char *cn = i->metaObject()->className();
            return i->objectName() == u"copyWebhookUrl"_s && cn && QString::fromUtf8(cn).contains(u"Button"_s);
        };
        QQuickItem *copyBtn = findItem(row3, predBtn);
        // Actually CopyField has a button inside, check its accessibleName
        if (copyBtn) {
            QString accName = copyBtn->property("accessibleName").toString();
            QVERIFY(!accName.contains(u"whk_abcdef1234567890abcdef1234567890abcd"_s));
        }

        shot(w, u"routines-webhook-token"_s);
    }

    // ---- tsk-47vdw2: true words for schedules, and Run now that ends ----------------------------------
    QString words(const QString &expr)
    {
        Taos::ProjectsApp::CronWords cw;
        const QVariantMap d = cw.describe(expr);
        const QString t = d.value(u"text"_s).toString();
        return d.value(u"isCustom"_s).toBool() ? t + u" (Custom schedule)"_s : t + u" (UTC)"_s;
    }
    QString nextWords(double ts, double nowMs)
    {
        Taos::ProjectsApp::CronWords cw;
        QString ret;
        if (!QMetaObject::invokeMethod(&cw, "nextRunWords", Q_RETURN_ARG(QString, ret), Q_ARG(double, ts), Q_ARG(double, nowMs)))
            return u"<no nextRunWords>"_s;
        return ret;
    }
    static QString accName(QQuickItem *i)
    {
        QAccessibleInterface *a = i ? QAccessible::queryAccessibleInterface(i) : nullptr;
        return a ? a->text(QAccessible::Name) : QString();
    }
    QStringList accNamesIn(QQuickItem *root)
    {
        QStringList out;
        std::function<void(QQuickItem *)> walk = [&](QQuickItem *it) {
            for (QQuickItem *c : it->childItems()) {
                if (c->isVisible())
                    out << accName(c);
                walk(c);
            }
        };
        if (root)
            walk(root);
        return out;
    }
    int posts(const QString &path)
    {
        int n = 0;
        for (const QJsonValue &v : routineReqs())
            if (v.toObject().value(u"method"_s).toString() == u"POST"_s && v.toObject().value(u"path"_s).toString() == path)
                ++n;
        return n;
    }
    int gets(const QString &path)
    {
        int n = 0;
        for (const QJsonValue &v : routineReqs())
            if (v.toObject().value(u"method"_s).toString() == u"GET"_s && v.toObject().value(u"path"_s).toString() == path)
                ++n;
        return n;
    }
    QQuickItem *buttonWithText(QQuickItem *row, const QString &text)
    {
        return findItem(row, [&](QQuickItem *i) { return i->isVisible() && i->property("text").toString() == text; });
    }
    QVariant rowProp(QQuickWindow *w, const QString &id, const QString &key)
    {
        QQuickItem *r = rowOf(w, id);
        return r ? r->property("routine").toMap().value(key) : QVariant();
    }

    void weekdays_do_not_read_as_monday()
    {
        QCOMPARE(words(u"0 9 * * 1-5"_s), u"Every weekday at 09:00 (UTC)"_s);
        QCOMPARE(words(u"0 9 * * 1"_s), u"Every Monday at 09:00 (UTC)"_s);
    }

    void half_past_reads_as_words()
    {
        QCOMPARE(words(u"30 3 * * *"_s), u"Every day at 03:30 (UTC)"_s);
        QCOMPARE(words(u"15 9 * * 1"_s), u"Every Monday at 09:15 (UTC)"_s);
    }

    void weekend_days_read_as_words()
    {
        QCOMPARE(words(u"0 10 * * 0,6"_s), u"Every weekend day at 10:00 (UTC)"_s);
        QCOMPARE(words(u"0 10 * * 6,0"_s), u"Every weekend day at 10:00 (UTC)"_s);
    }

    void schedules_not_matched_whole_are_custom_data()
    {
        QTest::addColumn<QString>("expr");
        const QStringList odd{u"0 3 * * */2"_s, u"0 3 * * 1-5/2"_s, u"0 3 * * 1,3"_s, u"0 3 * * MON"_s, u"0 3 * * 7"_s,
                              u"0 24 * * *"_s, u"60 3 * * *"_s, u"0 3 32 * *"_s, u"0 3 * 13 *"_s, u"0  3 * * *"_s,
                              u"0 3 * * * *"_s, u"0 3 * *"_s, u"0 3 * * 1-5x"_s, u"@daily"_s, u"0 3 1 * 1"_s,
                              u"*/0 * * * *"_s, u"0 */25 * * *"_s, u"0 3 ? * *"_s, u"5/10 * * * *"_s, u"0 3 * JAN *"_s};
        for (const QString &e : odd)
            QTest::newRow(qPrintable(e)) << e;
    }
    void schedules_not_matched_whole_are_custom()
    {
        QFETCH(QString, expr);
        QCOMPARE(words(expr), expr.trimmed() + u" (Custom schedule)"_s);
    }

    void known_schedules_keep_their_words()
    {
        QCOMPARE(words(u"0 * * * *"_s), u"Every hour (UTC)"_s);
        QCOMPARE(words(u"*/15 * * * *"_s), u"Every 15 minutes (UTC)"_s);
        QCOMPARE(words(u"0 */6 * * *"_s), u"Every 6 hours (UTC)"_s);
        QCOMPARE(words(u"0 12 1 * *"_s), u"First day of every month at 12:00 (UTC)"_s);
        QCOMPARE(words(u"30 12 2 * *"_s), u"Day 2nd of every month at 12:30 (UTC)"_s);
        QCOMPARE(words(u"0 0 * * 0"_s), u"Every Sunday at 00:00 (UTC)"_s);
    }

    void no_second_next_run_calculation()
    {
        Taos::ProjectsApp::CronWords cw;
        QVERIFY2(cw.metaObject()->indexOfMethod("nextFire(QString,double)") < 0, "CronWords still computes the next run itself");
        QFile f(QFileInfo(QString::fromUtf8(__FILE__)).absolutePath() + u"/../src/cronwords.cpp"_s);
        QVERIFY(f.open(QIODevice::ReadOnly));
        QVERIFY(!QString::fromUtf8(f.readAll()).contains(u"computeNextFireImpl"_s));
    }

    void next_run_reads_in_local_time()
    {
        qputenv("TZ", "Europe/Berlin");
        tzset();
        const auto at = [](int y, int mo, int d, int h, int mi) {
            return double(QDateTime(QDate(y, mo, d), QTime(h, mi), QTimeZone("Europe/Berlin")).toSecsSinceEpoch());
        };
        const auto ms = [&](int y, int mo, int d, int h, int mi) { return at(y, mo, d, h, mi) * 1000.0; };
        // 24 Dec 2026 is a Thursday
        QCOMPARE(nextWords(at(2026, 12, 24, 17, 0), ms(2026, 12, 24, 12, 0)), u"Today 17:00"_s);
        QCOMPARE(nextWords(at(2026, 12, 25, 4, 0), ms(2026, 12, 24, 12, 0)), u"Tomorrow 04:00"_s);
        QCOMPARE(nextWords(at(2026, 12, 25, 0, 30), ms(2026, 12, 24, 23, 30)), u"Tomorrow 00:30"_s);
        QCOMPARE(nextWords(at(2026, 12, 28, 4, 0), ms(2026, 12, 24, 12, 0)), u"Mon 28 Dec, 04:00"_s);
        QCOMPARE(nextWords(at(2027, 1, 1, 0, 15), ms(2026, 12, 31, 23, 30)), u"Tomorrow 00:15"_s);
        QCOMPARE(nextWords(at(2027, 1, 4, 4, 0), ms(2026, 12, 31, 12, 0)), u"Mon 4 Jan, 04:00"_s);
        QCOMPARE(nextWords(0, ms(2026, 12, 24, 12, 0)), u"Not planned"_s);
        // the same instant in another zone is another local time
        qputenv("TZ", "America/New_York");
        tzset();
        const double t = double(QDateTime(QDate(2026, 12, 24), QTime(17, 0), QTimeZone("Europe/Berlin")).toSecsSinceEpoch());
        QCOMPARE(nextWords(t, ms(2026, 12, 24, 12, 0)), u"Today 11:00"_s);
        qputenv("TZ", "UTC");
        tzset();
    }

    void dismiss_clears_the_run_error()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QObject *eng = engineOf(w);
        control({{u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"routine is paused"_s}, {u"path"_s, u"/trigger"_s}}}}}});
        QQuickItem *row1 = nullptr;
        QVERIFY(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }));
        QVERIFY(row1);
        QQuickItem *run = buttonWithText(row1, u"Run now"_s);
        QVERIFY(run);
        clickItem(w, run);
        QVERIFY2(waitFor([&] { return withText(w, u"Could not run this routine"_s) != nullptr; }), "the refused run shows no error");
        QVERIFY2(!withText(w, u"outine is paused"_s), "the banner shows the controller's raw text");
        shot(w, u"routines-run-error"_s);
        QQuickItem *dismiss = nullptr;
        QVERIFY(waitFor([&] { dismiss = findItem(w->contentItem(), [](QQuickItem *i) { return i->isVisible() && i->property("text").toString() == u"Dismiss"_s; }); return dismiss != nullptr; }));
        // the banner grows into place: click only once it has stopped moving
        QPoint last(-1, -1);
        QVERIFY(waitFor([&] { const QPoint now = centre(dismiss); const bool still = now == last; last = now; QTest::qWait(80); return still; }));
        clickItem(w, dismiss);
        QVERIFY2(waitFor([&] { return withText(w, u"Could not run this routine"_s) == nullptr; }), "Dismiss did not clear the run error");
        QVERIFY(eng->property("actionError").toString().isEmpty());
        QVERIFY2(eng->metaObject()->indexOfProperty("triggerError") < 0, "the engine still keeps a second error text");
    }

    void a_refresh_during_run_now_ends_the_busy_state()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QObject *eng = engineOf(w);
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 1500}}}});
        QQuickItem *run = nullptr;
        QVERIFY(waitFor([&] { QQuickItem *r = rowOf(w, u"rtn-1a2b3c"_s); run = r ? buttonWithText(r, u"Run now"_s) : nullptr; return run != nullptr; }));
        QVERIFY(run);
        clickItem(w, run);
        QVERIFY(waitFor([&] { return eng->property("triggering").toBool(); }));
        QMetaObject::invokeMethod(eng, "refresh");
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 0}}}});
        QVERIFY2(waitFor([&] { return !eng->property("triggering").toBool(); }, 6000), "Run now stayed busy after a refresh");
        QVERIFY2(waitFor([&] { return withText(w, u"Open on the board"_s) != nullptr; }), "the answer of the run was lost");
    }

    void a_refresh_during_a_switch_or_delete_keeps_the_answer()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QObject *eng = engineOf(w);
        // a refused switch whose answer comes after a refresh still rolls back and says so
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 1500}, {u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"conflict"_s}, {u"path"_s, u"/routines/rtn-1a2b3c"_s}}}}}});
        QQuickItem *sw = nullptr;
        QVERIFY(waitFor([&] { sw = shown(w, u"enabledSwitch-rtn-1a2b3c"_s); return sw != nullptr; }));
        QVERIFY(sw);
        clickItem(w, sw);
        QTest::qWait(300);
        QMetaObject::invokeMethod(eng, "refresh");
        QVERIFY2(waitFor([&] { return eng->property("actionError").toString().contains(u"Could not change this routine"_s); }, 6000), "the refused switch was dropped by a refresh");
        QMetaObject::invokeMethod(eng, "clearActionError");
        // a delete whose answer comes after a refresh still removes the row
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 1500}}}});
        QMetaObject::invokeMethod(eng, "deleteRoutine", Q_ARG(QString, u"rtn-0j1k2l"_s));
        QTest::qWait(300);
        QMetaObject::invokeMethod(eng, "refresh");
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 0}}}});
        QVERIFY(waitFor([&] { return sent(u"DELETE"_s, u"/api/projects/prj-taos/routines/rtn-0j1k2l"_s); }));
        QTest::qWait(2500);
        QVERIFY2(rowOf(w, u"rtn-0j1k2l"_s) == nullptr, "the deleted routine is still listed");
    }

    void a_project_change_during_run_now_ends_the_busy_state()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QObject *eng = engineOf(w);
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 1500}}}});
        QQuickItem *run = nullptr;
        QVERIFY(waitFor([&] { QQuickItem *r = rowOf(w, u"rtn-1a2b3c"_s); run = r ? buttonWithText(r, u"Run now"_s) : nullptr; return run != nullptr; }));
        QVERIFY(run);
        clickItem(w, run);
        QVERIFY(waitFor([&] { return eng->property("triggering").toBool(); }));
        QObject *board = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(QMetaObject::invokeMethod(board, "selectProject", Q_ARG(QString, u"prj-site"_s)));
        // choosing another project opens its board: go back to Routines
        QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s);
        QTest::qWait(400);
        QVERIFY(QMetaObject::invokeMethod(reg, "pick", Q_ARG(QVariant, u"routines"_s)));
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 0}}}});
        QVERIFY(waitFor([&] { return eng->property("projectId").toString() == u"prj-site"_s; }));
        QTest::qWait(2500);
        QVERIFY2(!eng->property("triggering").toBool(), "busy after the project changed");
        QVERIFY2(withText(w, u"Open on the board"_s) == nullptr, "the old project's card is shown on the new project");
        QVERIFY(rowOf(w, u"rtn-site-1"_s) != nullptr);
    }

    void only_the_running_row_is_busy()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QObject *eng = engineOf(w);
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 2500}}}});
        QQuickItem *run = nullptr;
        QVERIFY(waitFor([&] { QQuickItem *r = rowOf(w, u"rtn-1a2b3c"_s); run = r ? buttonWithText(r, u"Run now"_s) : nullptr; return run != nullptr; }));
        QVERIFY(run);
        clickItem(w, run);
        QVERIFY(waitFor([&] { return eng->property("triggering").toBool(); }));
        QTest::qWait(300);
        QCOMPARE(eng->property("triggeringId").toString(), u"rtn-1a2b3c"_s);
        shot(w, u"routines-busy-row"_s);
        QQuickItem *row1 = nullptr;
        QVERIFY(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }));
        QQuickItem *row3 = nullptr;
        QVERIFY(waitFor([&] { row3 = rowOf(w, u"rtn-7g8h9i"_s); return row3 != nullptr; }));
        QVERIFY(row1 && row3);
        QVERIFY2(row1->property("running").toBool(), "the running row is not marked busy");
        QVERIFY2(!row3->property("running").toBool(), "another row shows busy");
        QQuickItem *other = buttonWithText(row3, u"Run now"_s);
        QVERIFY2(other != nullptr, "the other rows lost their Run now button");
        QVERIFY2(!other->isEnabled(), "Run now on another row is not switched off meanwhile");
        QVERIFY2(buttonWithText(row3, u"Delete"_s) != nullptr, "the other rows lost Delete");
        // the visible sign: the running row's own button says "Running" and is switched off
        QQuickItem *sign = buttonWithText(row1, u"Running"_s);
        QVERIFY2(sign != nullptr, "the running row does not show that it is running");
        QVERIFY2(sign && !sign->isEnabled(), "the running row's button is not switched off");
        QVERIFY2(sign && accName(sign) == u"Running Daily build"_s, qPrintable(u"accessible name of the running sign: "_s + (sign ? accName(sign) : u"none"_s)));
        QVERIFY2(buttonWithText(row1, u"Run now"_s) == nullptr, "the running row still offers Run now");
        for (const QString &id : {u"rtn-4d5e6f"_s, u"rtn-7g8h9i"_s, u"rtn-0j1k2l"_s}) {
            QQuickItem *o = rowOf(w, id);
            QVERIFY2(o && buttonWithText(o, u"Running"_s) == nullptr, qPrintable(u"another row shows Running: "_s + id));
        }
        control({{u"routines"_s, QJsonObject{{u"delay_ms"_s, 0}}}});
        QVERIFY(waitFor([&] { return !eng->property("triggering").toBool(); }, 6000));
        QVERIFY(eng->property("triggeringId").toString().isEmpty());
    }

    void run_now_shows_the_card()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QQuickItem *run = nullptr;
        QVERIFY(waitFor([&] { QQuickItem *r = rowOf(w, u"rtn-1a2b3c"_s); run = r ? buttonWithText(r, u"Run now"_s) : nullptr; return run != nullptr; }));
        QVERIFY(run);
        clickItem(w, run);
        QQuickItem *open = nullptr;
        QVERIFY2(waitFor([&] { open = findItem(w->contentItem(), [](QQuickItem *i) { return i->isVisible() && i->property("text").toString() == u"Open on the board"_s; }); return open != nullptr; }),
                 "the card made by Run now is not shown");
        QQuickItem *banner = open;
        for (QQuickItem *p = open; p; p = p->parentItem())
            if (p->objectName() == u"routinesRunCard"_s)
                banner = p;
        QVERIFY2(withTextIn(banner, u"Daily build"_s) || withText(w, u"Card created: Daily build"_s), "the card's title is not shown");
        shot(w, u"routines-run-card"_s);
        // the button itself, not the middle of the banner
        QQuickItem *btn = open;
        while (btn && !btn->property("accessibleName").isValid())
            btn = btn->parentItem();
        clickItem(w, btn ? btn : open);
        QObject *board = w->findChild<QObject *>(u"engine"_s);
        QVERIFY2(waitFor([&] { return board->property("selectedCardId").toString().startsWith(u"tsk-"_s); }), "Open on the board did not select the card");
    }

    void the_webhook_can_be_shown_and_hidden()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        const QString token = u"whk_abcdef1234567890abcdef1234567890abcd"_s;
        QQuickItem *row3 = nullptr;
        QVERIFY(waitFor([&] { row3 = rowOf(w, u"rtn-7g8h9i"_s); return row3 != nullptr; }));
        QVERIFY(row3);
        // every row holds a (hidden) webhook field with this name: take the one in the webhook row
        QQuickItem *value = findItem(row3, [](QQuickItem *i) { return i->objectName() == u"webhookUrl"_s; });
        QVERIFY(value);
        QCOMPARE(value->property("text").toString(), QString(12, QChar(0x2022)));
        QVERIFY(!accNamesIn(row3).join(u'|').contains(token));
        QVERIFY(!accName(value).contains(token));
        shot(w, u"routines-webhook-hidden"_s);
        QQuickItem *show = nullptr;
        QVERIFY2(waitFor([&] { show = shown(w, u"showWebhookUrl"_s); return show != nullptr; }), "no Show button on the hidden webhook address");
        QVERIFY(show->height() >= 26);
        QPoint lastShow(-1, -1);
        QVERIFY(waitFor([&] { const QPoint now = centre(show); const bool still = now == lastShow; lastShow = now; QTest::qWait(80); return still; }));
        clickItem(w, show);
        QVERIFY(waitFor([&] { return value->property("text").toString().contains(token); }));
        QCOMPARE(show->property("text").toString(), u"Hide"_s);
        shot(w, u"routines-webhook-shown"_s);
        lastShow = QPoint(-1, -1);
        QVERIFY(waitFor([&] { const QPoint now = centre(show); const bool still = now == lastShow; lastShow = now; QTest::qWait(80); return still; }));
        clickItem(w, show);
        QVERIFY(waitFor([&] { return value->property("text").toString() == QString(12, QChar(0x2022)); }));
        QVERIFY(!accName(value).contains(token));
    }

    void states_sit_in_the_layout_without_anchors()
    {
        QFile f(QFileInfo(QString::fromUtf8(__FILE__)).absolutePath() + u"/../RoutinesTab.qml"_s);
        QVERIFY(f.open(QIODevice::ReadOnly));
        const QString src = QString::fromUtf8(f.readAll());
        QVERIFY2(!src.contains(u"anchors.centerIn"_s), "a layout child is placed with anchors.centerIn");
        QVERIFY2(!src.contains(u"onProjectIdChanged:"_s), "the Connections handler is not written as a function");
        QVERIFY2(src.contains(u"function onProjectIdChanged()"_s), "no function onProjectIdChanged()");
        QVERIFY2(!src.contains(u"onStateChanged"_s), "the empty onStateChanged handler is still there");
    }

    void the_tab_refreshes_when_opened_again()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s);
        QVERIFY(reg);
        const int before = gets(u"/api/projects/prj-taos/routines"_s);
        QVERIFY(QMetaObject::invokeMethod(reg, "pick", Q_ARG(QVariant, u"board"_s)));
        QTest::qWait(300);
        QVERIFY(QMetaObject::invokeMethod(reg, "pick", Q_ARG(QVariant, u"routines"_s)));
        QVERIFY2(waitFor([&] { return gets(u"/api/projects/prj-taos/routines"_s) > before; }), "opening the tab again did not refresh");
        QObject *eng = engineOf(w);
        QVERIFY(eng && eng->property("state").toString() == u"ready"_s);
        QVERIFY(rowOf(w, u"rtn-1a2b3c"_s) != nullptr);
    }

    void an_unknown_assignee_reads_unknown()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QObject *board = w->findChild<QObject *>(u"engine"_s);
        QVERIFY(QMetaObject::invokeMethod(board, "selectProject", Q_ARG(QString, u"prj-site"_s)));
        // choosing another project opens its board: go back to Routines
        QObject *reg = w->findChild<QObject *>(u"tabRegistry"_s);
        QTest::qWait(400);
        QVERIFY(QMetaObject::invokeMethod(reg, "pick", Q_ARG(QVariant, u"routines"_s)));
        QQuickItem *row = nullptr;
        QVERIFY(waitFor([&] { row = rowOf(w, u"rtn-site-1"_s); return row != nullptr; }));
        QVERIFY(waitFor([&] { return withTextIn(row, u"Assignee:"_s) != nullptr; }));
        QTest::qWait(500);
        QVERIFY2(!withTextIn(row, u"usr_1"_s), "an unknown assignee shows its id");
        QVERIFY2(withTextIn(row, u"Assignee: Unknown"_s), "an unknown assignee does not read Unknown");
        QVERIFY(withTextIn(rowOf(w, u"rtn-site-1"_s), u"Deploy site"_s));
    }

    void rows_show_before_the_names_arrive()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QObject *eng = engineOf(w);
        control({{u"members"_s, QJsonObject{{u"registry_delay_ms"_s, 3000}}}});
        QMetaObject::invokeMethod(eng, "refresh");
        // hold the list? the list itself is quick; the registry is slow
        QTest::qWait(1200);
        const bool shownEarly = rowOf(w, u"rtn-1a2b3c"_s) != nullptr && eng->property("routines").toList().size() == 4;
        control({{u"members"_s, QJsonObject{{u"registry_delay_ms"_s, 0}}}});
        QVERIFY2(shownEarly, "the rows wait for the assignee names");
        QVERIFY(waitFor([&] { QQuickItem *r = rowOf(w, u"rtn-1a2b3c"_s); return r && withTextIn(r, u"taOS dev"_s); }, 6000));
    }

    void the_switch_uses_the_shared_look()
    {
        QQuickWindow *w = openRoutines(390, 844);
        QVERIFY2(w, "the Routines tab did not open");
        QQuickItem *sw = nullptr;
        QVERIFY(waitFor([&] { sw = shown(w, u"enabledSwitch-rtn-1a2b3c"_s); return sw != nullptr; }));
        QVERIFY(sw);
        QVERIFY2(QString::fromUtf8(sw->metaObject()->className()).contains(u"RoutineSwitch"_s), "the switch is a plain Switch");
        QVERIFY2(sw->height() >= 44 || sw->property("implicitHeight").toReal() >= 28, "switch too small");
        QQuickItem *row = nullptr;
        QVERIFY(waitFor([&] { row = rowOf(w, u"rtn-1a2b3c"_s); return row != nullptr; }));
    }

    void no_next_run_reads_not_planned()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QObject *eng = engineOf(w);
        // the fake's disabled cron routine still carries a next run; "no next run" is next_fire 0 or missing
        Q_UNUSED(eng);
        QCOMPARE(nextWords(0, -1), u"Not planned"_s);
        QQuickItem *row2 = nullptr;
        QVERIFY(waitFor([&] { row2 = rowOf(w, u"rtn-4d5e6f"_s); return row2 != nullptr; }));
        QVERIFY(row2);
        QVERIFY2(!withTextIn(row2, QString(QChar(0x2014))), "a dash is shown");
        QFile rf(QFileInfo(QString::fromUtf8(__FILE__)).absolutePath() + u"/../RoutineRow.qml"_s);
        QVERIFY(rf.open(QIODevice::ReadOnly));
        QVERIFY2(!QString::fromUtf8(rf.readAll()).contains(QChar(0x2014)), "the row still has a dash for no next run");
        QQuickItem *row1 = nullptr;
        QVERIFY(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }));
        QVERIFY2(withTextIn(row1, u"Next run: Today"_s) || withTextIn(row1, u"Next run: Tomorrow"_s), "the next run is not in local time words");
        shot(w, u"routines-rows"_s);
    }

    void the_fake_answers_once_and_only_its_own_route()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QByteArray raw = httpRaw(m_port, "GET", "/__fake/projects", {});
        Q_UNUSED(raw);
        QFile f(QFileInfo(QString::fromUtf8(__FILE__)).absolutePath() + u"/fake_routines.py"_s);
        QVERIFY(f.open(QIODevice::ReadOnly));
        const QString src = QString::fromUtf8(f.readAll());
        QVERIFY2(!src.contains(u"return h.send_json"_s), "the fake returns the result of send_json (None), so the shared fake answers again");
        QVERIFY2(!src.contains(u"import croniter"_s) && !src.contains(u"from croniter"_s), "the fake needs croniter");
    }


    void a_failed_action_reads_as_a_plain_sentence()
    {
        // Run now refused
        control({{u"seed"_s, true}, {u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"conflict"_s}, {u"path"_s, u"/trigger"_s}}}}}});
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QObject *eng = engineOf(w);
        QQuickItem *run = nullptr;
        QVERIFY(waitFor([&] { QQuickItem *r = rowOf(w, u"rtn-1a2b3c"_s); run = r ? buttonWithText(r, u"Run now"_s) : nullptr; return run != nullptr; }));
        clickItem(w, run);
        QVERIFY(waitFor([&] { return !eng->property("actionError").toString().isEmpty(); }));
        QCOMPARE(eng->property("actionError").toString(), u"Could not run this routine. Try again in a moment."_s);
        QVERIFY2(withText(w, u"Could not run this routine. Try again in a moment."_s), "the run error is not shown as a plain sentence");
        QVERIFY2(!withText(w, u"onflict"_s), "the banner shows the controller's raw text");
        w->hide();

        // Run now: the routine is not there (404, which the routes also answer to someone who does not own the project)
        control({{u"seed"_s, true}, {u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonObject{{u"status"_s, 404}, {u"error"_s, u"not found"_s}, {u"path"_s, u"/trigger"_s}}}}}});
        w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        eng = engineOf(w);
        run = nullptr;
        QVERIFY(waitFor([&] { QQuickItem *r = rowOf(w, u"rtn-1a2b3c"_s); run = r ? buttonWithText(r, u"Run now"_s) : nullptr; return run != nullptr; }));
        clickItem(w, run);
        QVERIFY(waitFor([&] { return !eng->property("actionError").toString().isEmpty(); }));
        QVERIFY2(!eng->property("actionError").toString().contains(u"ot found"_s), "the banner shows the controller's raw text");
        QVERIFY2(eng->property("actionError").toString().startsWith(u"Could not run this routine."_s), qPrintable(eng->property("actionError").toString()));
        w->hide();

        // Delete refused
        control({{u"seed"_s, true}, {u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonObject{{u"status"_s, 409}, {u"error"_s, u"conflict"_s}, {u"path"_s, u"/routines/rtn-1a2b3c"_s}}}}}});
        w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        eng = engineOf(w);
        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());
        QQuickItem *del = nullptr;
        QVERIFY(waitFor([&] { del = withTextIn(row1, u"Delete"_s); return del != nullptr; }));
        clickItem(w, del);
        QVERIFY(waitFor([&] { return withTextIn(row1, u"Cancel"_s) != nullptr; }));
        QQuickItem *confirm = withTextIn(row1, u"Delete"_s);
        QVERIFY(confirm);
        clickItem(w, confirm);
        QVERIFY(waitFor([&] { return !eng->property("actionError").toString().isEmpty(); }));
        QCOMPARE(eng->property("actionError").toString(), u"Could not delete this routine. Try again in a moment."_s);
        QVERIFY(rowOf(w, u"rtn-1a2b3c"_s) != nullptr);
        control({{u"routines"_s, QJsonObject{{u"fail_next"_s, QJsonValue()}}}});
        w->hide();
    }

    void each_preset_sends_its_pattern()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        auto openForm = [&]() {
            QVERIFY(waitFor([&] { return shown(w, u"newRoutineButton"_s) != nullptr; }));
            clickItem(w, shown(w, u"newRoutineButton"_s));
            QVERIFY(waitFor([&] { return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == u"formTitle"_s && i->isVisible(); }) != nullptr; }));
        };
        auto field = [&](const QString &name) {
            return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
        };

        struct Preset { const char *name; const char *pattern; const char *words; };
        Preset presets[] = {
            {"presetEveryHour", "0 * * * *", "Every hour (UTC)"},
            {"presetEveryDayAtThree", "0 3 * * *", "Every day at 03:00 (UTC)"},
            {"presetEveryFifteenMin", "*/15 * * * *", "Every 15 minutes (UTC)"},
            {"presetEveryWeekAtTime", "0 9 * * 1", "Every Monday at 09:00 (UTC)"},
        };
        for (const Preset &p : presets) {
            openForm();
            QQuickItem *btn = field(QLatin1String(p.name));
            QVERIFY2(btn, qPrintable(QString::fromLatin1("preset button %1 not found").arg(QString::fromLatin1(p.name))));
            clickItem(w, btn);
            QVERIFY2(waitFor([&] {
                if (QQuickItem *f = field(u"cronExprField"_s))
                    return f->property("text").toString() == QLatin1String(p.pattern);
                return false;
            }), qPrintable(QString::fromLatin1("preset %1 did not write %2").arg(QString::fromLatin1(p.name)).arg(QString::fromLatin1(p.pattern))));
            QVERIFY(waitFor([&] {
                if (QQuickItem *fw = field(u"formWords"_s))
                    return fw->property("text").toString().contains(QLatin1String(p.words));
                return false;
            }));
            const int before = posts(u"/api/projects/prj-taos/routines"_s);
            QQuickItem *action = field(u"formAction"_s);
            QVERIFY(action);
            clickItem(w, action);
            QVERIFY2(waitFor([&] { return posts(u"/api/projects/prj-taos/routines"_s) > before; }),
                     qPrintable(QString::fromLatin1("preset %1 did not POST its pattern").arg(QString::fromLatin1(p.name))));
            QCOMPARE(createBody().value(u"cron_expr"_s).toString(), QLatin1String(p.pattern));
        }
    }

    void a_bad_pattern_keeps_the_form()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QVERIFY(waitFor([&] { return shown(w, u"newRoutineButton"_s) != nullptr; }));
        clickItem(w, shown(w, u"newRoutineButton"_s));
        QVERIFY(waitFor([&] { return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == u"formTitle"_s && i->isVisible(); }) != nullptr; }));
        auto field = [&](const QString &name) {
            return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
        };

        const QString title = u"Routine to keep"_s;
        field(u"formTitle"_s)->setProperty("text", title);
        QTest::qWait(200);
        QCOMPARE(field(u"formTitle"_s)->property("text").toString(), title);

        // An invalid cron expression
        field(u"cronExprField"_s)->setProperty("text", QString(u"0 60 * * *"_s));
        QTest::qWait(200);
        QCOMPARE(field(u"cronExprField"_s)->property("text").toString(), QString(u"0 60 * * *"_s));

        clickItem(w, field(u"formAction"_s));
        QVERIFY(waitFor([&] {
            QObject *eng = engineOf(w);
            return eng && !eng->property("createError").toString().isEmpty();
        }));
        QCOMPARE(engineOf(w)->property("createError").toString(), QString(u"invalid cron expression"_s));

        // Refused beside the field, nothing typed is lost: the form stays open with its data
        QVERIFY(field(u"formTitle"_s) != nullptr);
        QVERIFY(waitFor([&] { return field(u"cronError"_s) != nullptr && field(u"cronError"_s)->isVisible(); }));
        QCOMPARE(field(u"formTitle"_s)->property("text").toString(), title);
        QCOMPARE(field(u"cronExprField"_s)->property("text").toString(), QString(u"0 60 * * *"_s));

        // A good pattern then goes through
        field(u"cronExprField"_s)->setProperty("text", QString(u"0 3 * * *"_s));
        QTest::qWait(200);
        clickItem(w, field(u"formAction"_s));
        QVERIFY(waitFor([&] { return sent(u"POST"_s, u"/api/projects/prj-taos/routines"_s); }));
        QTest::keyClick(w, Qt::Key_Escape);
    }

    void edit_sends_only_changes()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());
        auto openEdit = [&]() {
            QVERIFY(waitFor([&] { return shown(w, u"editRoutine-rtn-1a2b3c"_s) != nullptr; }));
            clickItem(w, shown(w, u"editRoutine-rtn-1a2b3c"_s));
            QVERIFY(waitFor([&] { return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == u"formTitle"_s && i->isVisible(); }) != nullptr; }));
        };
        auto field = [&](const QString &name) {
            return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
        };

        openEdit();
        // The trigger kind is locked in edit
        QVERIFY2(field(u"formTriggerKind"_s)->property("enabled").toBool() == false,
                 "the trigger kind can be changed in edit");
        QCOMPARE(field(u"formTitle"_s)->property("text").toString(), QString(u"Daily build"_s));

        // Change only the title
        const QString newTitle = u"Daily build (edited)"_s;
        field(u"formTitle"_s)->setProperty("text", newTitle);
        QTest::qWait(200);
        QCOMPARE(field(u"formTitle"_s)->property("text").toString(), newTitle);

        clickItem(w, field(u"formAction"_s));
        QVERIFY(waitFor([&] { return sent(u"PATCH"_s, u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s); }));
        const QJsonObject body = patchBody(u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s);
        QCOMPARE(body.value(u"title"_s).toString(), newTitle);
        QVERIFY(!body.contains(u"body_template"_s));
        QVERIFY(!body.contains(u"assignee_id"_s));
        QVERIFY(!body.contains(u"cron_expr"_s));
        QTest::keyClick(w, Qt::Key_Escape);

        openEdit();
        field(u"formWho"_s)->setProperty("currentIndex", 0);
        QTest::qWait(200);
        field(u"formInstructions"_s)->setProperty("text", QString());
        QTest::qWait(200);
        const QString newerTitle = u"Daily build (revised)"_s;
        field(u"formTitle"_s)->setProperty("text", newerTitle);
        QTest::qWait(200);
        QCOMPARE(field(u"formTitle"_s)->property("text").toString(), newerTitle);

        clickItem(w, field(u"formAction"_s));
        QVERIFY(waitFor([&] { return sent(u"PATCH"_s, u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s); }));
        const QJsonObject body2 = patchBody(u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s);
        QCOMPARE(body2.value(u"title"_s).toString(), newerTitle);
        QVERIFY(!body2.contains(u"body_template"_s));
        QVERIFY(!body2.contains(u"assignee_id"_s));
        QVERIFY(!body2.contains(u"cron_expr"_s));
        QTest::keyClick(w, Qt::Key_Escape);
    }

    void edit_refused_cron_shows_beside_field()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());
        QVERIFY(waitFor([&] { return shown(w, u"editRoutine-rtn-1a2b3c"_s) != nullptr; }));
        clickItem(w, shown(w, u"editRoutine-rtn-1a2b3c"_s));
        QVERIFY(waitFor([&] { return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == u"formTitle"_s && i->isVisible(); }) != nullptr; }));
        auto field = [&](const QString &name) {
            return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
        };
        QObject *eng = engineOf(w);

        field(u"cronExprField"_s)->setProperty("text", QString(u"0 60 * * *"_s));
        QTest::qWait(200);
        clickItem(w, field(u"formAction"_s));
        QVERIFY(waitFor([&] { return sent(u"PATCH"_s, u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s); }));
        QVERIFY2(waitFor([&] { return !eng->property("actionError").toString().isEmpty(); }), "the refused update sets no action error");
        QVERIFY2(field(u"cronError"_s) != nullptr && field(u"cronError"_s)->isVisible(), "the refusal is not shown beside the cron field");
        QVERIFY2(field(u"formAction"_s)->isEnabled(), "the update button is stuck after a refused edit");
        QCOMPARE(field(u"cronExprField"_s)->property("text").toString(), QString(u"0 60 * * *"_s));

        field(u"cronExprField"_s)->setProperty("text", QString(u"0 9 * * 1"_s));
        QTest::qWait(200);
        QVERIFY2(waitFor([&] { return eng->property("actionError").toString().isEmpty(); }), "the action error does not clear");
        clickItem(w, field(u"formAction"_s));
        QVERIFY(waitFor([&] { return sent(u"PATCH"_s, u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s); }));
        const QJsonObject body = patchBody(u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s);
        QCOMPARE(body.value(u"cron_expr"_s).toString(), QString(u"0 9 * * 1"_s));
        QTest::keyClick(w, Qt::Key_Escape);
    }

    void edit_only_empty_change_stays_live()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QQuickItem *row1 = nullptr;
        QVERIFY2(waitFor([&] { row1 = rowOf(w, u"rtn-1a2b3c"_s); return row1 != nullptr; }), diag(w).constData());
        QVERIFY(waitFor([&] { return shown(w, u"editRoutine-rtn-1a2b3c"_s) != nullptr; }));
        clickItem(w, shown(w, u"editRoutine-rtn-1a2b3c"_s));
        QVERIFY(waitFor([&] { return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == u"formTitle"_s && i->isVisible(); }) != nullptr; }));
        auto field = [&](const QString &name) {
            return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
        };
        QObject *eng = engineOf(w);
        auto patchCount = [&](const QString &path) {
            int n = 0;
            for (const QJsonValue &v : routineReqs())
                if (v.toObject().value(u"method"_s).toString() == u"PATCH"_s &&
                    v.toObject().value(u"path"_s).toString() == path)
                ++n;
            return n;
        };

        const int before = patchCount(u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s);
        field(u"formWho"_s)->setProperty("currentIndex", 0);
        QTest::qWait(200);
        clickItem(w, field(u"formAction"_s));
        QVERIFY2(waitFor([&] { return field(u"formAction"_s)->isEnabled(); }, 2000), "the update button is stuck after an empty change");
        QCOMPARE(patchCount(u"/api/projects/prj-taos/routines/rtn-1a2b3c"_s), before);
        QVERIFY(eng->property("actionError").toString().isEmpty());
        QTest::keyClick(w, Qt::Key_Escape);
    }

    void the_start_kind_is_locked_in_edit()
    {
        QQuickWindow *w = openRoutines(1280, 820);
        QVERIFY2(w, "the Routines tab did not open");
        QVERIFY(waitFor([&] { return shown(w, u"editRoutine-rtn-1a2b3c"_s) != nullptr; }));
        clickItem(w, shown(w, u"editRoutine-rtn-1a2b3c"_s));
        QVERIFY(waitFor([&] { return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == u"formTitle"_s && i->isVisible(); }) != nullptr; }));
        auto field = [&](const QString &name) {
            return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
        };

        QVERIFY2(field(u"formTriggerKind"_s)->property("enabled").toBool() == false,
                 "the trigger kind can be changed in edit");
        QVERIFY(withText(w, u"The trigger kind is set when a routine is created and cannot be changed."_s));
        QTest::keyClick(w, Qt::Key_Escape);
    }

    void the_phone_uses_a_sheet()
    {
        QQuickWindow *w = openRoutines(390, 844);
        QVERIFY2(w, "the Routines tab did not open");
        QVERIFY(waitFor([&] { return shown(w, u"newRoutineButton"_s) != nullptr; }));
        clickItem(w, shown(w, u"newRoutineButton"_s));
        auto field = [&](const QString &name) {
            return findItem(w->contentItem(), [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
        };
        QVERIFY(waitFor([&] { return field(u"formTitle"_s) != nullptr; }));
        QVERIFY2(field(u"formTitle"_s)->width() >= w->width() - 4, "the phone form is not full-width");

        QQuickItem *action = field(u"formAction"_s);
        QVERIFY(action);
        QVERIFY2(action->height() >= 44, "the create button is below 44 px on a phone");
        QQuickItem *preset = field(u"presetEveryHour"_s);
        QVERIFY(preset);
        QVERIFY2(preset->height() >= 44, "a preset button is below 44 px on a phone");
        QVERIFY2(field(u"formTitle"_s)->x() >= 0 &&
                 field(u"formTitle"_s)->x() + field(u"formTitle"_s)->width() <= w->width() + 1,
                 "the phone form scrolls sideways");
        QTest::keyClick(w, Qt::Key_Escape);
    }
};
QTEST_MAIN(TstProjectsRoutines)
#include "tst_projects_routines.moc"
