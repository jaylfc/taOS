// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Graphics cards & memory: the rules (fixtures for no card, one NVIDIA, one AMD, two mixed, an unreadable
// probe), the bindings (a choice becomes the controller's PUT body; an app group becomes taos-appgroups arguments)
// and the page itself (Combine memory and the VRAM budget are shown but cannot be switched on).
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QSignalSpy>
#include <QTemporaryDir>
#include <QtQml/qqml.h>
#include <QtTest>

#include "apphost.h"
#include "gpupage.h"
#include "gpuplacement.h"
#include "rig.h"
#include "taosqt/client.h"

using namespace Qt::StringLiterals;
namespace GP = TaosSettings::GpuPlacement;

namespace {
const QString kMixedNvidia = u"GPU-9f8e7d6c-0000-4000-8000-00000000b002"_s;
const QString kMixedIntel = u"GPU-intel-arc-0c0d"_s;
const QString kNvidia = u"GPU-1a2b3c4d-0000-4000-8000-00000000a001"_s;

QJsonObject fixture(const QString &name)
{
    QFile f(QStringLiteral(GPU_FIXTURES) + u'/' + name + u".json"_s);
    if (!f.open(QIODevice::ReadOnly))
        qFatal("fixture %s", qPrintable(name));
    return QJsonDocument::fromJson(f.readAll()).object();
}
GP::Devices devicesOf(const QString &name) { return GP::parseDevices(fixture(name).value(u"devices"_s).toObject()); }

QQuickItem *findItem(QQuickItem *root, const QString &name)
{
    if (!root) return nullptr;
    if (root->objectName() == name && root->isVisible()) return root;
    for (QQuickItem *c : root->childItems())
        if (QQuickItem *f = findItem(c, name)) return f;
    return nullptr;
}
} // namespace

class TstGpuPlacementPage : public QObject {
    Q_OBJECT
    FakeHost *m_fake = nullptr;
    QTemporaryDir m_tmp;

    void useFixture(const QString &name, const QJsonValue &failPut = QJsonValue())
    {
        m_fake->config({{u"fixture"_s, name}, {u"fail_put"_s, failPut}});
    }
    QJsonArray writes() { return m_fake->calls(); }
    QString logPath() const { return m_tmp.path() + u"/appgroups.log"_s; }
    QStringList appGroupCalls() const
    {
        QFile f(logPath());
        if (!f.open(QIODevice::ReadOnly)) return {};
        return QString::fromUtf8(f.readAll()).split(u'\n', Qt::SkipEmptyParts);
    }
    // A page on the fake controller and the fake taos-appgroups, loaded.
    std::unique_ptr<TaosSettings::GpuPage> page(Taos::Client *client)
    {
        auto p = std::make_unique<TaosSettings::GpuPage>();
        p->setClient(client);
        p->setAppGroupsProgram(QStringLiteral(FAKE_APPGROUPS));
        p->refresh();
        const bool loaded = QTest::qWaitFor([&] { return p->phase() != u"loading"_s; }, 8000);
        if (!loaded) qWarning("page did not finish loading");
        return p;
    }

private Q_SLOTS:
    void initTestCase()
    {
        QVERIFY(m_tmp.isValid());
        qputenv("FAKE_APPGROUPS_LOG", logPath().toUtf8());
        m_fake = new FakeHost;
        QVERIFY2(m_fake->ok(), "the fake controller did not start");
    }
    void cleanupTestCase() { delete m_fake; }
    void init()
    {
        QFile::remove(logPath());
        qunsetenv("FAKE_APPGROUPS_NO_PLACEMENT");
        useFixture(u"two_mixed"_s);
    }

    // ---- rules, on every fixture --------------------------------------------------------------------------
    void fixturesParse_data()
    {
        QTest::addColumn<QString>("name");
        QTest::addColumn<bool>("probe");
        QTest::addColumn<int>("cards");
        QTest::newRow("no card") << u"none"_s << true << 0;
        QTest::newRow("one nvidia") << u"one_nvidia"_s << true << 1;
        QTest::newRow("one amd") << u"one_amd"_s << true << 1;
        QTest::newRow("two mixed") << u"two_mixed"_s << true << 2;
        QTest::newRow("unreadable") << u"probe_unavailable"_s << false << 0;
    }
    void fixturesParse()
    {
        QFETCH(QString, name);
        QFETCH(bool, probe);
        QFETCH(int, cards);
        const GP::Devices d = devicesOf(name);
        QCOMPARE(d.probeAvailable, probe);
        QCOMPARE(d.cards.size(), cards);
        for (const GP::Card &c : d.cards) {
            QVERIFY(!c.uuid.isEmpty());
            QVERIFY(c.memoryKnown);
            QVERIFY(c.totalMb > 0);
        }
    }
    void effectSaysWhatHappensInPlainWords()
    {
        GP::Choice any;
        QCOMPARE(GP::effectSentence(u"Notes"_s, GP::kModel, any, devicesOf(u"none"_s)),
                 u"Notes runs on the processor: this computer has no graphics card taOS can use."_s);
        QVERIFY(GP::effectSentence(u"Notes"_s, GP::kModel, any, devicesOf(u"probe_unavailable"_s)).contains(u"could not read"_s));
        QCOMPARE(GP::effectSentence(u"Image maker"_s, GP::kEngine, any, devicesOf(u"two_mixed"_s)),
                 u"Image maker can use any graphics card. taOS picks one with room."_s);
        GP::Choice one{false, {kMixedNvidia}, -1};
        QCOMPARE(GP::effectSentence(u"Image maker"_s, GP::kEngine, one, devicesOf(u"two_mixed"_s)),
                 u"Image maker will use the NVIDIA RTX A4000 only. If it is busy, its work waits."_s);
        GP::Choice both{false, {kMixedIntel, kMixedNvidia}, 8192};
        QCOMPARE(GP::effectSentence(u"Notes writer"_s, GP::kModel, both, devicesOf(u"two_mixed"_s)),
                 u"Notes writer can use the Intel Arc A770 or the NVIDIA RTX A4000, whichever has room first. It may use up to 8 GB of memory."_s);
        GP::Choice gone{false, {u"GPU-not-here"_s}, 4096};
        QCOMPARE(GP::effectSentence(u"Speech"_s, GP::kModel, gone, devicesOf(u"one_amd"_s)),
                 u"Speech is set to a card that is not connected. Its work will not run until you choose another card. It may use up to 4 GB of memory."_s);
        // a reset says when it takes a memory limit away with it
        QCOMPARE(GP::resetSentence(u"Notes writer"_s, GP::kModel, both, devicesOf(u"two_mixed"_s)),
                 u"Notes writer can use any graphics card. taOS picks one with room. Its memory limit of 8 GB is removed."_s);
    }
    void missingCardsAreCountedInPlainWords()
    {
        GP::Choice oneGone{false, {kMixedIntel, u"GPU-not-here"_s}, -1};
        QCOMPARE(GP::effectSentence(u"Speech"_s, GP::kModel, oneGone, devicesOf(u"two_mixed"_s)),
                 u"Speech will use the Intel Arc A770 only. If it is busy, its work waits. One chosen card is not connected."_s);
        GP::Choice twoGone{false, {kMixedIntel, u"GPU-not-here"_s, u"GPU-also-gone"_s}, -1};
        QCOMPARE(GP::effectSentence(u"Speech"_s, GP::kModel, twoGone, devicesOf(u"two_mixed"_s)),
                 u"Speech will use the Intel Arc A770 only. If it is busy, its work waits. 2 chosen cards are not connected."_s);
    }
    void twoCardsWithOneNameAreToldApart()
    {
        GP::Card a{u"a"_s, 0, u"Same Card"_s, 8192, 0, true, true};
        GP::Card b{u"b"_s, 1, u"Same Card"_s, 8192, 0, true, true};
        QVERIFY(GP::cardLabel(a, {a, b}) != GP::cardLabel(b, {a, b}));
        QCOMPARE(GP::cardLabel(a, {a}), u"Same Card"_s);
    }

    // ---- bindings: model choices become the controller's payload --------------------------------------------
    void modelChoiceSendsPlacementPayload()
    {
        useFixture(u"one_nvidia"_s);
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        QCOMPARE(p->phase(), u"ready"_s);
        p->select(GP::kModel, u"family-photos-model"_s);
        QSignalSpy done(p.get(), &TaosSettings::GpuPage::applied);
        p->apply(false, {kNvidia}, 6144);
        QVERIFY(done.wait(5000));
        QCOMPARE(done.first().first().toBool(), true);
        const QJsonArray w = writes();
        QCOMPARE(w.size(), 1);
        const QJsonObject call = w.first().toObject();
        QCOMPARE(call.value(u"method"_s).toString(), u"PUT"_s);
        QCOMPARE(call.value(u"path"_s).toString(), u"/api/gpu/placement/model/family-photos-model"_s);
        QCOMPARE(call.value(u"body"_s).toObject(),
                 (QJsonObject{{u"gpus"_s, QJsonArray{kNvidia}}, {u"ram_limit_mib"_s, 6144}}));
        QVERIFY(!p->applyNotice().isEmpty());
        QCOMPARE(p->subject().value(u"anyCard"_s).toBool(), false);
    }
    void engineAnyCardSendsAnyAndNoCap()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kEngine, u"image-maker"_s);
        QCOMPARE(p->subject().value(u"anyCard"_s).toBool(), false);   // the stored row pins it
        QSignalSpy done(p.get(), &TaosSettings::GpuPage::applied);
        p->apply(true, {kMixedNvidia}, 4096);   // an engine's cap is not enforced: it is not sent
        QVERIFY(done.wait(5000));
        const QJsonObject call = writes().first().toObject();
        QCOMPARE(call.value(u"path"_s).toString(), u"/api/gpu/placement/engine/image-maker"_s);
        QCOMPARE(call.value(u"body"_s).toObject(), (QJsonObject{{u"gpus"_s, u"any"_s}, {u"ram_limit_mib"_s, QJsonValue::Null}}));
    }
    void resetDeletesTheStoredRow()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kModel, u"notes-writer"_s);
        QSignalSpy done(p.get(), &TaosSettings::GpuPage::applied);
        p->resetToDefault();
        QVERIFY(done.wait(5000));
        const QJsonObject call = writes().first().toObject();
        QCOMPARE(call.value(u"method"_s).toString(), u"DELETE"_s);
        QCOMPARE(call.value(u"path"_s).toString(), u"/api/gpu/placement/model/notes-writer"_s);
    }
    void refusedChangeIsAPlainErrorNotASuccess()
    {
        useFixture(u"two_mixed"_s, 403);
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kModel, u"notes-writer"_s);
        QSignalSpy done(p.get(), &TaosSettings::GpuPage::applied);
        p->apply(false, {kMixedIntel}, -1);
        QVERIFY(done.wait(5000));
        QCOMPARE(done.first().first().toBool(), false);
        QVERIFY(!p->applyError().isEmpty());
        QVERIFY(p->applyNotice().isEmpty());
        QCOMPARE(p->subject().value(u"anyCard"_s).toBool(), true);   // unchanged
    }

    // ---- bindings: an app group goes through taos-appgroups ---------------------------------------------------
    void appGroupSubjectRunsTaosAppgroups()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kAppGroup, u"studio"_s);
        QCOMPARE(p->subject().value(u"name"_s).toString(), u"Studio"_s);
        QSignalSpy done(p.get(), &TaosSettings::GpuPage::applied);
        p->apply(false, {kMixedNvidia}, 4096);
        QVERIFY(done.wait(5000));
        QCOMPARE(done.first().first().toBool(), true);
        QCOMPARE(appGroupCalls().value(appGroupCalls().size() - 1),
                 u"placement set --group studio --gpu "_s + kMixedNvidia + u" --memory 4096MiB --json"_s);
        QVERIFY(writes().isEmpty());   // nothing went to the controller
        QCOMPARE(GP::appGroupArgs(u"studio"_s, GP::Choice{}),
                 (QStringList{u"placement"_s, u"set"_s, u"--group"_s, u"studio"_s, u"--gpu"_s, u"any"_s, u"--memory"_s, u"none"_s, u"--json"_s}));
    }
    void appGroupWithoutTheVerbSaysNotAvailableYet()
    {
        qputenv("FAKE_APPGROUPS_NO_PLACEMENT", "1");
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kAppGroup, u"user-apps"_s);
        QSignalSpy done(p.get(), &TaosSettings::GpuPage::applied);
        p->apply(false, {kMixedIntel}, -1);
        QVERIFY(done.wait(5000));
        QCOMPARE(done.first().first().toBool(), false);
        QVERIFY2(p->applyError().contains(u"not available yet"_s), qPrintable(p->applyError()));
    }

    // ---- what the page lists ------------------------------------------------------------------------------------
    void subjectsComeFromTheControllerAndTheGroups()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        QStringList keys;
        for (const QVariant &v : p->subjects())
            keys << v.toMap().value(u"kind"_s).toString() + u':' + v.toMap().value(u"id"_s).toString();
        for (const QString &k : {u"engine:image-maker"_s, u"engine:speech"_s, u"model:notes-writer"_s, u"appgroup:user-apps"_s, u"appgroup:studio"_s})
            QVERIFY2(keys.contains(k), qPrintable(keys.join(u", "_s)));
        QCOMPARE(keys.count(u"engine:image-maker"_s), 1);   // stored and resident: one row
    }
    void deepLinkOpensTheGroup()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        TaosSettings::GpuPage p;
        p.setClient(&client);
        p.setAppGroupsProgram(QStringLiteral(FAKE_APPGROUPS));
        QVERIFY(p.selectToken(u"appgroup:studio"_s));   // before the load: kept and opened once it is known
        p.refresh();
        QTRY_COMPARE_WITH_TIMEOUT(p.subject().value(u"id"_s).toString(), u"studio"_s, 8000);
        QCOMPARE(p.subject().value(u"name"_s).toString(), u"Studio"_s);
        QVERIFY(!p.selectToken(u"nonsense"_s));
    }
    void indexTokensOpenAsTheirCard()
    {
        // taosctl and older rows store a card's index ("1"); the editor ticks tiles by uuid, so the open subject
        // must name the card by its uuid. A token no connected card answers to stays as it is (not connected).
        useFixture(u"index_tokens"_s);
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        QCOMPARE(p->phase(), u"ready"_s);
        p->select(GP::kModel, u"old-row"_s);
        QCOMPARE(p->subject().value(u"gpus"_s).toStringList(), QStringList{kMixedNvidia});
        QCOMPARE(p->subject().value(u"anyCard"_s).toBool(), false);
        p->select(GP::kModel, u"gone-row"_s);
        QCOMPARE(p->subject().value(u"gpus"_s).toStringList(), QStringList{u"7"_s});
    }
    void overlappingRefreshesFinishOnce()
    {
        // A second refresh before the first one's answers arrive: the stale answers must not count toward it.
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        TaosSettings::GpuPage p;
        p.setClient(&client);
        p.setAppGroupsProgram(QStringLiteral(FAKE_APPGROUPS));
        QSignalSpy finished(&p, &TaosSettings::GpuPage::subjectChanged);
        p.refresh();
        p.refresh();
        QTRY_VERIFY_WITH_TIMEOUT(finished.count() >= 1, 8000);
        QTest::qWait(1500);   // every answer of both refreshes is in by now
        QCOMPARE(finished.count(), 1);
        QCOMPARE(p.phase(), u"ready"_s);
    }
    void unreadableCardsAreNotNoCards()
    {
        useFixture(u"probe_unavailable"_s);
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        QCOMPARE(p->phase(), u"ready"_s);
        QCOMPARE(p->probeAvailable(), false);
        p->select(GP::kModel, u"x"_s, u"X"_s);
        QVERIFY(p->effect(true, {}, -1).contains(u"could not read"_s));
    }

    // ---- the page: Combine memory and the VRAM budget are shown, not switchable ------------------------------
    void pageShowsCombineMemoryDisabled()
    {
        Rig rig;
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        rig.ctx->gpu()->setClient(&client);
        rig.ctx->gpu()->setAppGroupsProgram(QStringLiteral(FAKE_APPGROUPS));
        QQmlApplicationEngine engine;
        qmlRegisterSingletonInstance("Taos.Settings", 1, 0, "Settings", rig.ctx);
        engine.addImportPath(u"qrc:/taos/qml"_s);
        Taos::Session session{Taos::ClientOptions()};
        Taos::registerQmlTypes();
        Taos::AppContext context(&session, u"my.taos.settings"_s);
        context.setStyle(rig.ctx->style());
        context.setEngine(&engine);
        qmlRegisterSingletonInstance("Taos", 1, 0, "Taos", &context);
        engine.load(QUrl(u"qrc:/my.taos.settings/Main.qml"_s));
        QVERIFY(!engine.rootObjects().isEmpty());
        auto *w = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
        w->show();
        QVERIFY(rig.ctx->nav()->navigate(u"gpu"_s));
        QTRY_COMPARE_WITH_TIMEOUT(rig.ctx->gpu()->phase(), u"ready"_s, 8000);
        rig.ctx->gpu()->select(GP::kEngine, u"image-maker"_s);
        QTRY_VERIFY_WITH_TIMEOUT(findItem(w->contentItem(), u"gpuEffect"_s), 4000);
        QVERIFY(findItem(w->contentItem(), u"gpuEffect"_s)->property("text").toString().contains(u"NVIDIA RTX A4000"_s));
        QQuickItem *adv = findItem(w->contentItem(), u"gpuAdvanced"_s);
        QVERIFY(adv);
        QMetaObject::invokeMethod(adv, "toggle");
        QTRY_VERIFY_WITH_TIMEOUT(findItem(w->contentItem(), u"combineMemory"_s), 4000);
        QCOMPARE(findItem(w->contentItem(), u"combineMemory"_s)->property("enabled").toBool(), false);
        QVERIFY(findItem(w->contentItem(), u"vramBudget"_s));
        QCOMPARE(findItem(w->contentItem(), u"vramBudget"_s)->property("enabled").toBool(), false);
    }
};

QTEST_MAIN(TstGpuPlacementPage)
#include "tst_gpuplacementpage.moc"
