// SPDX-License-Identifier: AGPL-3.0-or-later
// Settings > Graphics cards & memory: the rules (fixtures for no card, one NVIDIA, one AMD, two mixed, an unreadable
// probe), the bindings (a choice becomes the controller's PUT body; an app in an app group becomes taos-appgroups
// arguments)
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
#include "gpugroupapp.h"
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

    QString lastCall() const { return appGroupCalls().value(appGroupCalls().size() - 1); }
    bool applyAndWait(TaosSettings::GpuPage *p, bool any, const QStringList &gpus, int mib)
    {
        QSignalSpy done(p, &TaosSettings::GpuPage::applied);
        p->apply(any, gpus, mib);
        if (!done.wait(5000)) return false;
        return done.first().first().toBool();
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
        qunsetenv("FAKE_APPGROUPS_RESTART");
        qunsetenv("FAKE_APPGROUPS_INCUS_DOWN");
        qunsetenv("FAKE_APPGROUPS_REFUSE");
        qunsetenv("FAKE_APPGROUPS_NO_CARDS");
        qunsetenv("FAKE_APPGROUPS_BUSY");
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

    // ---- bindings: an app in an app group goes through taos-appgroups, in the form the real CLI takes -------------
    // native/shell/appgroups/src/main.cpp: placement set <app-id> [--gpu <pci> ...|auto] [--memory <n>MiB|none|default] --json.
    // The fake answers only those forms; anything else fails as the real CLI does (exit 2, no JSON line).
    void groupAppChoiceRunsTheRealPlacementForm()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kGroupApp, u"comfy"_s);
        QCOMPARE(p->subject().value(u"name"_s).toString(), u"Comfy Studio"_s);
        // the controller names the card by uuid; taos-appgroups takes the PCI address this computer's driver gives it
        QVERIFY2(applyAndWait(p.get(), false, {kMixedNvidia}, 4096), qPrintable(p->applyError()));
        QCOMPARE(lastCall(), u"placement set comfy --gpu 0000:01:00.0 --memory 4096MiB --json"_s);
        QVERIFY(writes().isEmpty());   // nothing went to the controller
        // any card is the CLI's automatic card; no limit is this group's default, so the app has no setting of its own
        QVERIFY(applyAndWait(p.get(), true, {}, -1));
        QCOMPARE(lastCall(), u"placement set comfy --gpu auto --memory default --json"_s);
        // several cards: --gpu once per card
        QStringList missing;
        const QHash<QString, QString> pci{{kMixedNvidia, u"0000:01:00.0"_s}, {kNvidia, u"0000:02:00.0"_s}};
        QCOMPARE(GP::groupAppArgs(u"comfy"_s, GP::Choice{false, {kMixedNvidia, kNvidia}, 8192}, true, pci, &missing),
                 (QStringList{u"placement"_s, u"set"_s, u"comfy"_s, u"--gpu"_s, u"0000:01:00.0"_s, u"--gpu"_s, u"0000:02:00.0"_s,
                              u"--memory"_s, u"8192MiB"_s, u"--json"_s}));
        QVERIFY(missing.isEmpty());
    }
    void aCardThisComputerCannotHandToAnAppIsNotAvailable()
    {
        // the Intel card is on the controller's list but this computer's NVIDIA driver does not name it
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kGroupApp, u"comfy"_s);
        QCOMPARE(p->subject().value(u"unavailableCards"_s).toStringList(), QStringList{kMixedIntel});
        QVERIFY(!applyAndWait(p.get(), false, {kMixedIntel}, -1));
        QVERIFY2(p->applyError().contains(u"not available"_s), qPrintable(p->applyError()));
        QVERIFY2(!lastCall().startsWith(u"placement set"_s), qPrintable(lastCall()));   // never guessed
    }
    void anAppWithoutTheComputeGrantSetsMemoryOnly()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kGroupApp, u"firefox"_s);
        QCOMPARE(p->subject().value(u"cardsChoosable"_s).toBool(), false);
        QVERIFY2(applyAndWait(p.get(), true, {}, 2048), qPrintable(p->applyError()));
        QCOMPARE(lastCall(), u"placement set firefox --memory 2048MiB --json"_s);
    }
    // firefox's group has a default limit of 8GiB, comfy's has none (the fake's `groups --json`)
    void theGroupsDefaultLimitIsShownAndKept()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kGroupApp, u"firefox"_s);
        QCOMPARE(p->subject().value(u"ramLimitMib"_s).toInt(), 8192);
        QCOMPARE(p->subject().value(u"ramDefaultMib"_s).toInt(), 8192);
        QCOMPARE(p->subject().value(u"ramIsSet"_s).toBool(), false);
        QVERIFY2(p->resetEffect().contains(u"8 GB"_s) && !p->resetEffect().contains(u"no memory limit"_s), qPrintable(p->resetEffect()));
        // applying with the limit as it was shown must not take it off
        QVERIFY2(applyAndWait(p.get(), true, {}, 8192), qPrintable(p->applyError()));
        QCOMPARE(lastCall(), u"placement set firefox --memory default --json"_s);
        // switching it off is a setting of its own, and says so first
        QVERIFY2(p->effect(true, {}, -1).contains(u"no memory limit"_s), qPrintable(p->effect(true, {}, -1)));
        QVERIFY2(applyAndWait(p.get(), true, {}, -1), qPrintable(p->applyError()));
        QCOMPARE(lastCall(), u"placement set firefox --memory none --json"_s);
        QCOMPARE(p->subject().value(u"ramLimitMib"_s).toInt(), -1);
        QCOMPARE(p->subject().value(u"ramIsSet"_s).toBool(), true);
        // unchanged, it stays off; back at the default, it is no setting any more
        QVERIFY(applyAndWait(p.get(), true, {}, -1));
        QCOMPARE(lastCall(), u"placement set firefox --memory none --json"_s);
        QVERIFY(applyAndWait(p.get(), true, {}, 8192));
        QCOMPARE(lastCall(), u"placement set firefox --memory default --json"_s);
        QCOMPARE(p->subject().value(u"ramIsSet"_s).toBool(), false);
    }
    void whatAnAppGetsWithoutASetting()
    {
        QCOMPARE(GP::defaultRamMib(u"none"_s, u"8GiB"_s), -1);      // its manifest asks for no limit
        QCOMPARE(GP::defaultRamMib(u"12GiB"_s, u"8GiB"_s), 12288);  // its manifest asks for a limit
        QCOMPARE(GP::defaultRamMib(QString(), u"8GiB"_s), 8192);
        QCOMPARE(GP::defaultRamMib(QString(), QString()), -1);
    }
    void resetClearsTheAppsPlacement()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kGroupApp, u"comfy"_s);
        QSignalSpy done(p.get(), &TaosSettings::GpuPage::applied);
        p->resetToDefault();
        QVERIFY(done.wait(5000));
        QCOMPARE(done.first().first().toBool(), true);
        QCOMPARE(lastCall(), u"placement clear comfy --json"_s);
        QCOMPARE(p->subject().value(u"anyCard"_s).toBool(), true);
        QCOMPARE(p->subject().value(u"ramLimitMib"_s).toInt(), -1);
    }
    void theStoredPlacementOpensAsTheControllersCard()
    {
        // placement get --json: comfy holds 0000:01:00.0 and 8GiB; the page shows the controller's uuid for it
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kGroupApp, u"comfy"_s);
        QCOMPARE(p->subject().value(u"anyCard"_s).toBool(), false);
        QCOMPARE(p->subject().value(u"gpus"_s).toStringList(), QStringList{kMixedNvidia});
        QCOMPARE(p->subject().value(u"ramLimitMib"_s).toInt(), 8192);
        QCOMPARE(GP::memoryLimitMib(u"4096MiB"_s), 4096);
        QCOMPARE(GP::memoryLimitMib(u"none"_s), -1);
    }
    void aGroupAppWithoutTheVerbSaysNotAvailableYet()
    {
        qputenv("FAKE_APPGROUPS_NO_PLACEMENT", "1");
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kGroupApp, u"comfy"_s);
        QVERIFY(!applyAndWait(p.get(), false, {kMixedNvidia}, -1));
        QVERIFY2(p->applyError().contains(u"not available yet"_s), qPrintable(p->applyError()));
    }
    void aRefusalIsReportedInTheToolsWords()
    {
        // exit 2 with a JSON answer is a real refusal, not a missing verb
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        qputenv("FAKE_APPGROUPS_REFUSE", "--memory takes a whole number of MiB or GiB such as 12GiB, or none");
        p->select(GP::kGroupApp, u"notes"_s);
        const bool refused = !applyAndWait(p.get(), true, {}, -1);
        qunsetenv("FAKE_APPGROUPS_REFUSE");
        QVERIFY(refused);
        QVERIFY2(p->applyError().contains(u"whole number of MiB"_s) && !p->applyError().contains(u"not available yet"_s), qPrintable(p->applyError()));
        qputenv("FAKE_APPGROUPS_INCUS_DOWN", "1");
        p->select(GP::kGroupApp, u"comfy"_s);
        QVERIFY(!applyAndWait(p.get(), true, {}, 4096));
        qunsetenv("FAKE_APPGROUPS_INCUS_DOWN");
        // saved but not applied: never "not saved"
        QVERIFY2(p->applyError().contains(u"saved"_s) && !p->applyError().contains(u"not saved"_s), qPrintable(p->applyError()));
        QCOMPARE(p->subject().value(u"ramLimitMib"_s).toInt(), 4096);
    }
    void aNeededRestartIsSaid()
    {
        qputenv("FAKE_APPGROUPS_RESTART", "1");
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kGroupApp, u"comfy"_s);
        const bool ok = applyAndWait(p.get(), false, {kMixedNvidia}, -1);
        qunsetenv("FAKE_APPGROUPS_RESTART");
        QVERIFY(ok);
        QVERIFY2(p->applyNotice().contains(u"restart"_s, Qt::CaseInsensitive), qPrintable(p->applyNotice()));
    }
    void groupAppSentencesNeverGuessACard()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        {
            // an app without the CUDA grant: reset speaks of its memory only, never of a card
            auto p = page(&client);
            p->select(GP::kGroupApp, u"firefox"_s);
            QVERIFY2(!p->resetEffect().contains(u"graphics memory"_s) && p->resetEffect().contains(u"does not use a graphics card"_s),
                     qPrintable(p->resetEffect()));
        }
        // this computer's driver names no card: the page cannot say which card the app gets
        qputenv("FAKE_APPGROUPS_NO_CARDS", "1");
        auto p = page(&client);
        qunsetenv("FAKE_APPGROUPS_NO_CARDS");
        p->select(GP::kGroupApp, u"comfy"_s);
        QVERIFY2(p->effect(true, {}, -1).contains(u"cannot tell"_s), qPrintable(p->effect(true, {}, -1)));
        QVERIFY2(p->resetEffect().contains(u"cannot tell"_s), qPrintable(p->resetEffect()));
        QVERIFY2(!p->subject().value(u"cardsNote"_s).toString().contains(u"most graphics memory"_s),
                 qPrintable(p->subject().value(u"cardsNote"_s).toString()));
    }
    void aBusyGroupHasTheSettingSavedNotLost()
    {
        // exit 7 from placement set is the group's device lock, after the setting was written
        qputenv("FAKE_APPGROUPS_BUSY", "1");
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        auto p = page(&client);
        p->select(GP::kGroupApp, u"comfy"_s);
        const bool ok = applyAndWait(p.get(), true, {}, 2048);
        qunsetenv("FAKE_APPGROUPS_BUSY");
        QVERIFY(!ok);
        QVERIFY2(p->applyError().contains(u"saved"_s) && !p->applyError().contains(u"not saved"_s), qPrintable(p->applyError()));
        QCOMPARE(p->subject().value(u"ramLimitMib"_s).toInt(), 2048);
    }
    void groupAppSentencesSayWhatTheCliDoes()
    {
        const GP::Devices d = devicesOf(u"two_mixed"_s);
        // "auto" is the one card with the most memory, not "any card with room"
        QVERIFY2(GP::effectSentence(u"Comfy"_s, GP::kGroupApp, GP::Choice{}, d).contains(u"most graphics memory"_s),
                 qPrintable(GP::effectSentence(u"Comfy"_s, GP::kGroupApp, GP::Choice{}, d)));
        // the memory limit is the app group's (a group holds the largest limit of its apps)
        QVERIFY(GP::effectSentence(u"Comfy"_s, GP::kGroupApp, GP::Choice{true, {}, 8192}, d).contains(u"app group"_s));
        QVERIFY(GP::ramCapApplies(GP::kGroupApp));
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
        for (const QString &k : {u"engine:image-maker"_s, u"engine:speech"_s, u"model:notes-writer"_s, u"groupapp:comfy"_s, u"groupapp:firefox"_s})
            QVERIFY2(keys.contains(k), qPrintable(keys.join(u", "_s)));
        QCOMPARE(keys.count(u"engine:image-maker"_s), 1);   // stored and resident: one row
        for (const QVariant &v : p->subjects())
            if (v.toMap().value(u"id"_s).toString() == u"comfy"_s)
                QCOMPARE(v.toMap().value(u"kindLabel"_s).toString(), u"In Studio"_s);
    }
    void deepLinkOpensTheGroup()
    {
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        TaosSettings::GpuPage p;
        p.setClient(&client);
        p.setAppGroupsProgram(QStringLiteral(FAKE_APPGROUPS));
        // a group with one app opens that app (the window button links to the group)
        QVERIFY(p.selectToken(u"appgroup:studio"_s));   // before the load: kept and opened once it is known
        p.refresh();
        QTRY_COMPARE_WITH_TIMEOUT(p.subject().value(u"id"_s).toString(), u"comfy"_s, 8000);
        QCOMPARE(p.subject().value(u"name"_s).toString(), u"Comfy Studio"_s);
        // a group with several apps lists them
        p.closeSubject();
        QVERIFY(p.selectToken(u"appgroup:user-apps"_s));
        QVERIFY(p.subject().isEmpty());
        QCOMPARE(p.groupFilterName(), u"My apps"_s);
        QStringList ids;
        for (const QVariant &v : p.subjects()) ids << v.toMap().value(u"id"_s).toString();
        ids.sort();
        QCOMPARE(ids, (QStringList{u"firefox"_s, u"notes"_s}));
        p.clearGroupFilter();
        QVERIFY(p.subjects().size() > 2);
        QVERIFY(p.selectToken(u"groupapp:firefox"_s));
        QCOMPARE(p.subject().value(u"id"_s).toString(), u"firefox"_s);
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
    // The field shows 12345 MiB as 12.1 GB. Leaving it alone while changing the card must keep 12345.
    void aRoundedLimitIsNotChangedByAnotherChange()
    {
        qputenv("FAKE_APPGROUPS_COMFY_MEMORY", "12345MiB");
        const auto unset = qScopeGuard([] { qunsetenv("FAKE_APPGROUPS_COMFY_MEMORY"); });
        Rig rig;
        Taos::Client client(hostOptions(m_fake->url()));
        client.setBearerToken(u"test-token"_s);
        TaosSettings::GpuPage *gpu = rig.ctx->gpu();
        gpu->setClient(&client);
        gpu->setAppGroupsProgram(QStringLiteral(FAKE_APPGROUPS));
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
        QTRY_COMPARE_WITH_TIMEOUT(gpu->phase(), u"ready"_s, 8000);
        gpu->select(GP::kGroupApp, u"comfy"_s);
        QTRY_COMPARE_WITH_TIMEOUT(gpu->subject().value(u"ramLimitMib"_s).toInt(), 12345, 8000);
        QTRY_VERIFY_WITH_TIMEOUT(findItem(w->contentItem(), u"gpuApply"_s), 4000);
        QQuickItem *apply = findItem(w->contentItem(), u"gpuApply"_s);
        QQuickItem *ed = apply;
        while (ed && !ed->property("draftAny").isValid()) ed = ed->parentItem();
        QVERIFY(ed);
        QCOMPARE(ed->property("ramGb").toString(), u"12.1"_s);
        QCOMPARE(ed->property("ramMib").toInt(), 12345);
        QCOMPARE(apply->isEnabled(), false);   // nothing was changed yet

        ed->setProperty("draftAny", true);
        QCOMPARE(apply->isEnabled(), true);
        QVERIFY2(applyAndWait(gpu, true, {}, ed->property("ramMib").toInt()), qPrintable(gpu->applyError()));
        QCOMPARE(lastCall(), u"placement set comfy --gpu auto --memory 12345MiB --json"_s);

        // another number is the number typed
        ed->setProperty("ramGb", u"12"_s);
        QCOMPARE(ed->property("ramMib").toInt(), 12288);
    }
};

QTEST_MAIN(TstGpuPlacementPage)
#include "tst_gpuplacementpage.moc"
