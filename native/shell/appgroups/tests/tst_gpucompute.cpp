// SPDX-License-Identifier: AGPL-3.0-or-later
// The gpu-compute grant (one CUDA card chosen by PCI address), the optional per-group memory cap, the
// ComfyUI Desktop manifest and the suggested group. Drives the real CLI against the fake incus; nothing real is touched.
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>
#include <QTemporaryDir>
#include <QtTest>

#include <unistd.h>

#include "appgroups.h"
#include "manifest.h"
#include "placement.h"
#include "owner.h"

#include <memory>

using namespace Qt::StringLiterals;
using namespace TaosAppGroups;

namespace {
QByteArray readAll(const QString &p)
{
    QFile f(p);
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
}
void writeFile(const QString &p, const QByteArray &d, bool exec = false)
{
    QDir().mkpath(QFileInfo(p).absolutePath());
    QFile f(p);
    QVERIFY(f.open(QIODevice::WriteOnly));
    f.write(d);
    f.close();
    if (exec)
        f.setPermissions(f.permissions() | QFile::ExeOwner);
}
const QString kComfySha = u"f67a148645e2ca9108ffd9a5888d00af99b82ec0ae8d22ebde11df8fc469336c"_s;
const QString kCard3090 = u"0000:01:00.0"_s;
const QString kCard3060 = u"0000:02:00.0"_s;
} // namespace


class TstGpuCompute : public QObject
{
    Q_OBJECT
    // The host fixture: a plain PCI directory (vendor, class) per address, as sysfs shows it.
    struct HostCards
    {
        QStringList nv, amd, intel, displayOnly;
        QString smiOut;
        bool smiFails = false;
        QString describe() const
        {
            return QStringLiteral("nv=%1 amd=%2 intel=%3 display=%4 smi=%5")
                .arg(nv.join(','), amd.join(','), intel.join(','), displayOnly.join(','),
                     smiFails ? "fail" : smiOut.isEmpty() ? "none" : smiOut);
        }
        void add(const QString &dir, const QString &pci, const QString &vendor, const QString &cls)
        {
            writeFile(dir + u"/"_s + pci + u"/vendor"_s, vendor.toUtf8() + "\n");
            writeFile(dir + u"/"_s + pci + u"/class"_s, cls.toUtf8() + "\n");
        }
        // 0000:01:00.0 NVIDIA 24576, 0000:02:00.0 AMD 16384, 0000:00:02.0 Intel iGPU (display)
        void setTwoCardFixture(const QString &dir)
        {
            nv = {kCard3090};
            amd = {kCard3060};
            intel = {u"0000:00:02.0"_s};
            displayOnly = {u"0000:00:02.0"_s};
            smiOut = u"00000000:01:00.0, 24576\n00000000:02:00.0, 16384\n"_s;
            add(dir, kCard3090, u"0x10de"_s, u"0x030000"_s);
            add(dir, kCard3060, u"0x1002"_s, u"0x030000"_s);
            add(dir, u"0000:00:02.0"_s, u"0x8086"_s, u"0x030000"_s);
        }
    };
    QTemporaryDir m_tmp;
    QString fakeDir, dataDir, xdgData, catDir, pciDir, smi;
    std::unique_ptr<OwnerGate> gate;
    QString runDir;
    QMap<QString, QString> always;   // what every call in a test gets (the fake's knobs); cleared before each test

    struct Run { int code; QJsonObject last; QString err; QString raw; };
    Run cli(QStringList args, QMap<QString, QString> env = {})
    {
        const int mk = int(args.indexOf(u"--test-owner-ok"_s));
        if (mk >= 0 && mk + 1 < args.size()) {
            env.insert(u"TAOS_OWNER_NONCE"_s, gate->mint(QLatin1String(kActionLicence), args[mk + 1]));
            args.remove(mk, 2);
        }
        QProcess p;
        QProcessEnvironment e = QProcessEnvironment::systemEnvironment();
        e.insert(u"TAOS_APPGROUPS_OWNER_DIR"_s, runDir);
        e.remove(u"TAOS_OWNER_NONCE"_s);
        e.insert(u"TAOS_APPGROUPS_INCUS"_s, QStringLiteral(FAKE_INCUS));
        e.insert(u"FAKE_DIR"_s, fakeDir);
        e.insert(u"FAKE_OWNER"_s, QString::number(::getuid()));
        e.insert(u"TAOS_APPGROUPS_DATA"_s, dataDir);
        e.insert(u"XDG_DATA_HOME"_s, xdgData);
        e.insert(u"HOME"_s, m_tmp.path() + u"/home"_s);
        e.insert(u"TAOS_APPGROUPS_EXEC"_s, u"/stable/bin/taos-appgroups"_s);
        e.insert(u"INCUS_SOCKET"_s, u"/nonexistent"_s);
        e.insert(u"TAOS_APPGROUPS_DRI_DIR"_s, m_tmp.path() + u"/dri"_s);
        e.insert(u"TAOS_APPGROUPS_PCI_DIR"_s, pciDir);
        e.insert(u"TAOS_APPGROUPS_NVIDIA_SMI"_s, smi);
        e.insert(u"FAKE_SMI_OUT"_s, u"00000000:01:00.0, 24576\n00000000:02:00.0, 12288\n"_s);
        e.insert(u"FAKE_SHA"_s, kComfySha);
        for (const auto &m : {always, env})
            for (auto it = m.begin(); it != m.end(); ++it)
                e.insert(it.key(), it.value());
        p.setProcessEnvironment(e);
        p.start(QStringLiteral(APPGROUPS_CLI), args);
        p.waitForFinished(30000);
        Run r;
        r.code = p.exitCode();
        r.raw = QString::fromUtf8(p.readAllStandardOutput());
        r.err = QString::fromUtf8(p.readAllStandardError());
        r.last = QJsonDocument::fromJson(r.raw.trimmed().split(u'\n').last().toUtf8()).object();
        return r;
    }
    QString calls() const { return QString::fromUtf8(readAll(fakeDir + u"/calls.log"_s)); }
    void setList(const QString &extra = {})
    {
        const QString o = QString::number(::getuid());
        const QString j = u"[{\"name\":\"user-apps\",\"status\":\"Running\",\"config\":{\"user.taos.kind\":\"app-group\",\"user.taos.group\":\"default\",\"user.taos.owner\":\"%1\"},\"devices\":{}}%2]"_s.arg(o, extra);
        writeFile(fakeDir + u"/list.json"_s, j.toUtf8());
    }
    QString imageGenWith(const QString &devices, const QString &cfg = {}) const
    {
        return u",{\"name\":\"appgroup-image-gen\",\"status\":\"Running\",\"config\":{\"user.taos.kind\":\"app-group\",\"user.taos.group\":\"image-gen\",\"user.taos.owner\":\"%1\"%3},\"devices\":{%2}}"_s
            .arg(QString::number(::getuid()), devices, cfg);
    }
    QString catalogCopy(const QString &id, const QString &from, const QString &to)
    {
        QString t = QString::fromUtf8(readAll(QStringLiteral(CATALOG_DIR) + u"/comfyui-desktop.json"_s));
        t.replace(u"\"id\": \"comfyui-desktop\""_s, u"\"id\": \"%1\""_s.arg(id));
        if (!from.isEmpty())
            t.replace(from, to);
        writeFile(catDir + u"/"_s + id + u".json"_s, t.toUtf8());
        return catDir;
    }
    Run installComfy(QMap<QString, QString> env = {}, QStringList extra = {})
    {
        return cli(QStringList{u"install"_s, u"comfyui-desktop"_s, u"--test-owner-ok"_s, u"comfyui-desktop"_s, u"--json"_s} + extra, env);
    }

private slots:
    void initTestCase()
    {
        fakeDir = m_tmp.path() + u"/fake"_s;
        dataDir = m_tmp.path() + u"/data"_s;
        xdgData = m_tmp.path() + u"/xdg"_s;
        catDir = m_tmp.path() + u"/cat"_s;
        pciDir = m_tmp.path() + u"/pci"_s;
        smi = m_tmp.path() + u"/bin/nvidia-smi"_s;
        QDir().mkpath(fakeDir);
        QDir().mkpath(m_tmp.path() + u"/home"_s);
        runDir = m_tmp.path() + u"/run"_s;
        qputenv("TAOS_APPGROUPS_OWNER_DIR", runDir.toUtf8());
        gate = std::make_unique<OwnerGate>();
        QString gerr;
        QVERIFY2(gate->start(&gerr), qPrintable(gerr));
        for (const char *n : {"card0", "renderD128"})
            writeFile(m_tmp.path() + u"/dri/"_s + QLatin1String(n), "x");
        // a stand-in for nvidia-smi: prints $FAKE_SMI_OUT, or fails when FAKE_SMI_FAIL is set
        writeFile(smi, "#!/bin/sh\n[ -n \"$FAKE_SMI_FAIL\" ] && exit 9\nprintf '%s' \"$FAKE_SMI_OUT\"\n", true);
        // two NVIDIA display-class cards and the Intel iGPU, as sysfs shows them
        for (const auto &c : {std::pair<QString, QString>{kCard3090, u"0x10de"_s}, {kCard3060, u"0x10de"_s}, {u"0000:00:02.0"_s, u"0x8086"_s}, {u"0000:08:00.0"_s, u"0x10de"_s}}) {
            writeFile(pciDir + u"/"_s + c.first + u"/vendor"_s, c.second.toUtf8() + "\n");
            writeFile(pciDir + u"/"_s + c.first + u"/class"_s, c.first == u"0000:08:00.0"_s ? "0x040300\n" : "0x030000\n");
        }
    }
    void cleanupTestCase() { gate.reset(); }
    // the default fixture: two NVIDIA cards and an Intel iGPU, as initTestCase builds them
    void resetDefaultFixture()
    {
        QDir(pciDir).removeRecursively();
        QDir().mkpath(pciDir);
        writeFile(pciDir + u"/"_s + kCard3090 + u"/vendor"_s, "0x10de\n");
        writeFile(pciDir + u"/"_s + kCard3090 + u"/class"_s, "0x030000\n");
        writeFile(pciDir + u"/"_s + kCard3060 + u"/vendor"_s, "0x10de\n");
        writeFile(pciDir + u"/"_s + kCard3060 + u"/class"_s, "0x030000\n");
        writeFile(pciDir + u"/"_s + u"0000:00:02.0"_s + u"/vendor"_s, "0x8086\n");
        writeFile(pciDir + u"/"_s + u"0000:00:02.0"_s + u"/class"_s, "0x030000\n");
        // an NVIDIA audio device: a PCI device, but not a graphics card
        writeFile(pciDir + u"/"_s + u"0000:08:00.0"_s + u"/vendor"_s, "0x10de\n");
        writeFile(pciDir + u"/"_s + u"0000:08:00.0"_s + u"/class"_s, "0x040300\n");
    }
    void init()
    {
        qputenv("TAOS_APPGROUPS_PCI_DIR", pciDir.toUtf8());   // direct localCards() calls in this test see the fixture
        resetDefaultFixture();
        always.clear();
        QFile::remove(fakeDir + u"/calls.log"_s);
        QDir(dataDir).removeRecursively();
        QDir(xdgData).removeRecursively();
        QDir(catDir).removeRecursively();
        setList();
    }

    // ---- the manifest
    void comfyManifestIsValid()
    {
        Manifest m;
        QString err;
        QVERIFY2(parseManifest(readAll(QStringLiteral(CATALOG_DIR) + u"/comfyui-desktop.json"_s), &m, &err), qPrintable(err));
        QCOMPARE(m.schema, 2);
        QCOMPARE(m.licence, u"AGPL-3.0-or-later"_s);
        QVERIFY(m.licenceRequired);
        QCOMPARE(m.recipe.first().op, u"download-deb"_s);
        QCOMPARE(m.recipe.first().args.value(u"sha256"_s).toString(), kComfySha);
        QCOMPARE(m.package, u"comfyui-desktop-2"_s);
        const QJsonObject s = manifestSummary(m);
        const QJsonObject g = s.value(u"grants"_s).toObject();
        QVERIFY(g.value(u"gpu_compute"_s).toBool());
        QVERIFY(g.value(u"network"_s).toBool());
        QVERIFY(g.value(u"gpu"_s).toBool());
        QCOMPARE(s.value(u"default_group"_s).toObject().value(u"name"_s).toString(), u"image-gen"_s);
        QCOMPARE(s.value(u"default_group"_s).toObject().value(u"display_name"_s).toString(), u"Image generation"_s);
        // the owner's ruling: no memory cap on this app, so it opts out of the default a new group gets
        QCOMPARE(s.value(u"memory_limit"_s).toString(), u"none"_s);
    }
    void downloadHostIsNarrowedToTheComfyPath()
    {
        QString why;
        QVERIFY2(urlAllowed(u"https://download.todesktop.com/241130tqe9q3y/comfyui-desktop-2-1.2.5-build-2612089j3jd34zh-amd64.deb"_s, &why), qPrintable(why));
        QVERIFY(!urlAllowed(u"https://download.todesktop.com/999999other/x.deb"_s, &why));
        QVERIFY(why.contains(u"path"_s));
        QVERIFY(!urlAllowed(u"https://download.todesktop.com/241130tqe9q3y/../999999other/x.deb"_s, &why));
        QVERIFY(!urlAllowed(u"https://download.todesktop.com/241130tqe9q3yX/x.deb"_s, &why));
    }

    // ---- install: the group, the card, the vendor's apt source
    void installDefaultsToImageGenAndNamesExactlyTheChosenCard()
    {
        always[u"FAKE_STATEFUL"_s] = u"1"_s;
        const Run r = installComfy();
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QCOMPARE(r.last.value(u"group"_s).toString(), u"image-gen"_s);
        const QString c = calls();
        QVERIFY2(c.contains(u"init images:debian/13 appgroup-image-gen"_s), qPrintable(c));
        QVERIFY(c.contains(u"user.taos.display_name=Image generation"_s));
        // default card = the one with the most memory (24576 MiB), by PCI address, for the app user
        QVERIFY2(c.contains(u"config device add appgroup-image-gen gpu-compute-0000-01-00-0 gpu pci=0000:01:00.0 uid=1000 gid=1000"_s), qPrintable(c));
        QVERIFY(!c.contains(kCard3060));
        QVERIFY(c.contains(u"config set appgroup-image-gen nvidia.runtime=true"_s));
        // the key is read at container start and nothing else lives in the new group, so it is restarted once
        QVERIFY2(c.contains(u"restart appgroup-image-gen"_s), qPrintable(c));
        // the new group's default cap was lifted (this app asks for none) and nothing capped it again
        QVERIFY2(c.contains(u"config set appgroup-image-gen limits.memory= "_s), qPrintable(c));
        QCOMPARE(c.count(u" limits.memory="_s), 2);   // init's default and the one that lifts it
        // the display render node grant is a separate device and is not the CUDA card
        QVERIFY(c.contains(u"config device add appgroup-image-gen gpu unix-char"_s));
        // the vendor's own apt source and unattended-upgrades hook are taken out again
        QVERIFY(c.contains(u"rm -f /etc/apt/sources.list.d/comfyui-desktop-2.sources /etc/apt/apt.conf.d/52comfyui-desktop-2-unattended-upgrades"_s));
        QVERIFY(c.contains(u"apt-get install -y /var/tmp/taos-dl-comfyui-desktop.deb"_s));
    }
    void aMissingGroupThatIsNotTheSuggestedOneStillFails()
    {
        QCOMPARE(installComfy({}, {u"--target"_s, u"group:somewhere"_s}).code, 3);
        QVERIFY(!calls().contains(u"appgroup-somewhere"_s));
        // another app is not given the suggested group of ComfyUI
        const Run r = cli({u"install"_s, u"antigravity"_s, u"--target"_s, u"group:image-gen"_s, u"--test-owner-ok"_s, u"antigravity"_s});
        QCOMPARE(r.code, 3);
    }
    void anExplicitTargetNeverCreatesTheSuggestedGroup()
    {
        // only the no --target path makes the suggested group; naming it explicitly needs it to exist already
        const Run r = installComfy({}, {u"--target"_s, u"group:image-gen"_s});
        QCOMPARE(r.code, 3);
        QVERIFY2(!calls().contains(u"init images:debian/13 appgroup-image-gen"_s), qPrintable(calls()));
        QVERIFY2(!calls().contains(u"user.taos.display_name"_s), qPrintable(calls()));
        // once it exists, an explicit target installs into it
        setList(imageGenWith({}));
        const Run ok = installComfy({}, {u"--target"_s, u"group:image-gen"_s});
        QVERIFY2(ok.code == 0, qPrintable(ok.raw + ok.err));
        QCOMPARE(ok.last.value(u"group"_s).toString(), u"image-gen"_s);
    }
    void noGrantMeansNoComputeDevice()
    {
        const Run r = cli({u"install"_s, u"antigravity"_s, u"--test-owner-ok"_s, u"antigravity"_s},
                          {{u"FAKE_SHA"_s, u"7baa36baab285cb46101af958b8f7be6305458db9a44d8b3d0938d61f38597d7"_s}, {u"FAKE_FPR"_s, u"35BAA0B33E9EB396F59CA838C0BA5CE6DC6315A3"_s}});
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QVERIFY(!calls().contains(u"gpu-compute"_s));
        QVERIFY(!calls().contains(u"nvidia.runtime"_s));
        QVERIFY(!calls().contains(u"pci="_s));
    }

    // ---- choosing the card
    void aFailedProbeWithTwoCardsPicksNothing()
    {
        const Run r = installComfy({{u"FAKE_SMI_FAIL"_s, u"1"_s}});
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QVERIFY2(r.err.contains(u"cannot tell which graphics card"_s), qPrintable(r.err));
        QVERIFY(!calls().contains(u"pci="_s));
    }
    void aFailedProbeWithOneCardUsesIt()
    {
        // leave one graphics card only (01:00): the other NVIDIA and the Intel iGPU go, so the single card is used
        QDir(pciDir + u"/"_s + kCard3060).removeRecursively();
        QDir(pciDir + u"/"_s + u"0000:00:02.0"_s).removeRecursively();
        const Run r = installComfy({{u"FAKE_SMI_FAIL"_s, u"1"_s}});
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QVERIFY(calls().contains(u"gpu pci=0000:01:00.0 uid=1000 gid=1000"_s));
        writeFile(pciDir + u"/"_s + kCard3060 + u"/vendor"_s, "0x10de\n");
        writeFile(pciDir + u"/"_s + kCard3060 + u"/class"_s, "0x030000\n");
        writeFile(pciDir + u"/"_s + u"0000:00:02.0"_s + u"/vendor"_s, "0x8086\n");
        writeFile(pciDir + u"/"_s + u"0000:00:02.0"_s + u"/class"_s, "0x030000\n");
    }
    void placementChoosesAnotherCardAndReplacesTheStaleDevice()
    {
        QVERIFY2(installComfy().code == 0, "install");
        // the group now holds the device for the default card (the fake does not track adds, so state it)
        setList(imageGenWith(u"\"gpu-compute-0000-01-00-0\":{\"type\":\"gpu\",\"pci\":\"0000:01:00.0\"}"_s,
                             u",\"nvidia.runtime\":\"true\",\"nvidia.driver.capabilities\":\"compute,utility\""_s));
        QFile::remove(fakeDir + u"/calls.log"_s);
        const Run r = cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, kCard3060, u"--json"_s});
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        const QString c = calls();
        QVERIFY2(c.contains(u"config device remove appgroup-image-gen gpu-compute-0000-01-00-0"_s), qPrintable(c));
        QVERIFY(c.contains(u"config device add appgroup-image-gen gpu-compute-0000-02-00-0 gpu pci=0000:02:00.0 uid=1000 gid=1000"_s));
        QVERIFY(!c.contains(u"restart"_s));   // the runtime key was already set: nothing to restart
        const Run g = cli({u"placement"_s, u"get"_s, u"comfyui-desktop"_s, u"--json"_s});
        QCOMPARE(g.last.value(u"gpus"_s).toArray(), QJsonArray{kCard3060});
        // clearing goes back to automatic
        QCOMPARE(cli({u"placement"_s, u"clear"_s, u"comfyui-desktop"_s}).code, 0);
        QVERIFY(cli({u"placement"_s, u"get"_s, u"comfyui-desktop"_s, u"--json"_s}).last.value(u"gpus"_s).toArray().isEmpty());
    }
    void placementTakesSeveralCards()
    {
        QVERIFY2(installComfy().code == 0, "install");
        setList(imageGenWith({}, u",\"nvidia.runtime\":\"true\""_s));
        QFile::remove(fakeDir + u"/calls.log"_s);
        const Run r = cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, kCard3090, u"--gpu"_s, kCard3060, u"--json"_s});
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QCOMPARE(r.last.value(u"event"_s).toString(), u"done"_s);
        QCOMPARE(r.last.value(u"gpus"_s).toArray(), (QJsonArray{kCard3090, kCard3060}));
        const QString c = calls();
        QVERIFY2(c.contains(u"gpu-compute-0000-01-00-0 gpu pci=0000:01:00.0"_s), qPrintable(c));
        QVERIFY2(c.contains(u"gpu-compute-0000-02-00-0 gpu pci=0000:02:00.0"_s), qPrintable(c));
        const Run g = cli({u"placement"_s, u"get"_s, u"--json"_s});
        QCOMPARE(g.last.value(u"apps"_s).toObject().value(u"comfyui-desktop"_s).toObject().value(u"gpus"_s).toArray(),
                 (QJsonArray{kCard3090, kCard3060}));
        // auto means "the default card", so it cannot be mixed with chosen cards
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, u"auto"_s, u"--gpu"_s, kCard3060}).code, 2);
        // a card that is not a graphics card on this computer refuses the whole change and keeps what was stored
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, kCard3060, u"--gpu"_s, u"0000:09:00.0"_s}).code, 5);
        QCOMPARE(cli({u"placement"_s, u"get"_s, u"comfyui-desktop"_s, u"--json"_s}).last.value(u"gpus"_s).toArray(),
                 (QJsonArray{kCard3090, kCard3060}));
    }
    void placementGetListsThisComputersCards()
    {
        // the cards taos-appgroups can hand to a group (every vendor), with the driver's id for NVIDIA so a page can
        // match the controller's list; the Intel iGPU is listed too, with empty driver fields it never gave
        const Run g = cli({u"placement"_s, u"get"_s, u"--json"_s},
                          {{u"FAKE_SMI_OUT"_s, u"00000000:01:00.0, 24576, GPU-aaaa-1111, Big Card\n00000000:02:00.0, 12288, GPU-bbbb-2222, Small Card\n"_s}});
        QCOMPARE(g.code, 0);
        const QJsonArray cards = g.last.value(u"cards"_s).toArray();
        QCOMPARE(cards.size(), 3);   // 01:00, 02:00 (NVIDIA, with driver fields) and 00:02 (Intel iGPU)
        auto card = [&](const QString &pci) {
            for (const QJsonValue &v : cards)
                if (v.toObject().value(u"pci"_s).toString() == pci)
                    return v.toObject();
            return QJsonObject();
        };
        const QJsonObject big = card(kCard3090);
        QCOMPARE(big.value(u"uuid"_s).toString(), u"GPU-aaaa-1111"_s);
        QCOMPARE(big.value(u"name"_s).toString(), u"Big Card"_s);
        QCOMPARE(big.value(u"memory_mib"_s).toInt(), 24576);
        QCOMPARE(card(kCard3060).value(u"uuid"_s).toString(), u"GPU-bbbb-2222"_s);
        // the Intel iGPU is listed too, with the driver fields it never gave (empty), never guessed
        QVERIFY(card(u"0000:00:02.0"_s).value(u"uuid"_s).toString().isEmpty());
        QVERIFY(card(u"0000:00:02.0"_s).value(u"memory_mib"_s).isNull());
        // the driver gives no answer: the cards are still listed, their ids are unknown (empty), never guessed
        const Run u = cli({u"placement"_s, u"get"_s, u"--json"_s}, {{u"FAKE_SMI_FAIL"_s, u"1"_s}});
        QCOMPARE(u.last.value(u"cards"_s).toArray().size(), 3);
        for (const QJsonValue &v : u.last.value(u"cards"_s).toArray())
            QVERIFY(v.toObject().value(u"uuid"_s).toString().isEmpty());
    }
    void placementRefusesWhatIsNotAGraphicsCard()
    {
        QVERIFY2(installComfy().code == 0, "install");
        // the Intel iGPU is a graphics card now (any vendor), so it can be chosen
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, u"0000:00:02.0"_s}).code, 0);
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, u"0000:09:00.0"_s}).code, 5);   // not on this machine
        // a non-graphics device (an NVIDIA audio device) is refused
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, u"0000:08:00.0"_s}).code, 5);
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, u"01:00.0; rm -rf /"_s}).code, 2);
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"nosuchapp"_s, u"--gpu"_s, kCard3060}).code, 3);
    }

    void hostCardsAreEnumeratedByVendor()
    {
        HostCards h;
        QDir(pciDir).removeRecursively();   // this test owns the machine
        h.setTwoCardFixture(pciDir);   // NVIDIA 01:00, AMD 02:00, Intel 00:02 (display)
        QList<LocalCard> cards = TaosAppGroups::localCards();
        // every graphics card, whatever vendor, is a compute candidate
        QCOMPARE(cards.size(), 3);
        QStringList pci;
        for (const LocalCard &c : cards)
            pci << c.pci;
        QVERIFY(pci.contains(kCard3090));
        QVERIFY(pci.contains(kCard3060));
        QVERIFY(pci.contains(u"0000:00:02.0"_s));
        QVERIFY(!isNvidiaCard(u"0000:00:02.0"_s));   // the Intel iGPU is not NVIDIA, but is a graphics card
        // a non-graphics NVIDIA device (an audio device, class 0x040300) is not a compute candidate
        h.add(pciDir, u"0000:07:00.0"_s, u"0x10de"_s, u"0x040300"_s);
        QCOMPARE(TaosAppGroups::localCards().size(), 3);
    }

    void anAmdOnlyHostOffersTheAmdCard()
    {
        HostCards h;
        QDir(pciDir).removeRecursively();
        h.add(pciDir, u"0000:01:00.0"_s, u"0x1002"_s, u"0x030000"_s);
        h.add(pciDir, u"0000:02:00.0"_s, u"0x8086"_s, u"0x030000"_s);
        QVERIFY2(TaosAppGroups::localCards().size() == 2, qPrintable(h.describe()));
        QVERIFY(isNvidiaCard(u"0000:01:00.0"_s) == false);
        // a placement can name the AMD card, and it is the card the group gets
        QVERIFY2(installComfy().code == 0, "install");
        QFile::remove(fakeDir + u"/calls.log"_s);
        const Run r = cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, u"0000:01:00.0"_s, u"--json"_s});
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QCOMPARE(r.last.value(u"gpus"_s).toArray(), QJsonArray{u"0000:01:00.0"_s});
        const QString c = calls();
        QVERIFY2(c.contains(u"gpu-compute-0000-01-00-0 gpu pci=0000:01:00.0 uid=1000 gid=1000"_s), qPrintable(c));
        QVERIFY(!c.contains(u"0000:02:00.0"_s));
    }

    void anIntelOnlyHostOffersTheIntelCard()
    {
        HostCards h;
        QDir(pciDir).removeRecursively();
        h.add(pciDir, u"0000:01:00.0"_s, u"0x8086"_s, u"0x030000"_s);
        QVERIFY2(TaosAppGroups::localCards().size() == 1, qPrintable(h.describe()));
        QVERIFY2(installComfy().code == 0, "install");
        QFile::remove(fakeDir + u"/calls.log"_s);
        const Run r = cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, u"0000:01:00.0"_s, u"--json"_s});
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QCOMPARE(r.last.value(u"gpus"_s).toArray(), QJsonArray{u"0000:01:00.0"_s});
        QVERIFY2(calls().contains(u"gpu-compute-0000-01-00-0 gpu pci=0000:01:00.0 uid=1000 gid=1000"_s), qPrintable(calls()));
    }

    void aHostWithNoNvidiaCardStillPassesTheCardThrough()
    {
        HostCards h;
        QDir(pciDir).removeRecursively();
        h.setTwoCardFixture(pciDir);
        // nvidia-smi absent or wrong: the cards come from sysfs, not from the driver's tool
        always[u"FAKE_SMI_OUT"_s] = u"00000000:03:00.0, 8192\n"_s;
        QVERIFY2(installComfy().code == 0, "install");
        QFile::remove(fakeDir + u"/calls.log"_s);
        const Run r = cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, u"0000:02:00.0"_s, u"--json"_s});
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QVERIFY2(calls().contains(u"gpu-compute-0000-02-00-0 gpu pci=0000:02:00.0 uid=1000 gid=1000"_s), qPrintable(calls()));
    }

    void aHostWithNoGpuOffersNoCardsAndRefusesChoosing()
    {
        HostCards h;
        QDir(pciDir).removeRecursively();   // no card at all: a machine with no GPU
        QVERIFY2(TaosAppGroups::localCards().isEmpty(), qPrintable(h.describe()));
        const Run r = cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--gpu"_s, u"0000:01:00.0"_s});
        QCOMPARE(r.code, 5);   // a machine with no compute card: nothing to choose, nothing invented
        QVERIFY2(r.err.contains(u"0000:01:00.0"_s), qPrintable(r.err));
        const Run g = cli({u"placement"_s, u"get"_s, u"--json"_s});
        QCOMPARE(g.last.value(u"cards"_s).toArray().size(), 0);
    }

    // ---- the optional memory cap
    void memoryCapIsAppliedOnlyWhenConfiguredAndCanBeCleared()
    {
        QVERIFY2(installComfy().code == 0, "install");
        QVERIFY(!calls().contains(u"config set appgroup-image-gen limits.memory=1"_s));
        setList(imageGenWith({}));
        QFile::remove(fakeDir + u"/calls.log"_s);
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--memory"_s, u"12GiB"_s}).code, 0);
        QVERIFY2(calls().contains(u"config set appgroup-image-gen limits.memory=12GiB"_s), qPrintable(calls()));
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--memory"_s, u"12"_s}).code, 2);
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--memory"_s, u"0GiB"_s}).code, 2);
        // we set it, so we take it off again
        setList(imageGenWith({}, u",\"limits.memory\":\"12GiB\",\"user.taos.limits_memory\":\"1\""_s));
        QFile::remove(fakeDir + u"/calls.log"_s);
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--memory"_s, u"none"_s}).code, 0);
        QVERIFY2(calls().contains(u"config set appgroup-image-gen limits.memory= "_s), qPrintable(calls()));
    }
    void aManifestCapAppliesAndAPlacementOverridesIt()
    {
        cappedCatalogue(u"capped"_s, u"\"limits\": {\"memory\": \"6GiB\"}"_s);
        const QMap<QString, QString> env{{u"TAOS_APPGROUPS_CATALOG"_s, catDir}};
        const Run r = cli({u"install"_s, u"capped"_s, u"--test-owner-ok"_s, u"capped"_s}, env);
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QVERIFY2(calls().contains(u"config set appgroup-image-gen limits.memory=6GiB"_s), qPrintable(calls()));
        setList(imageGenWith({}));
        QFile::remove(fakeDir + u"/calls.log"_s);
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"capped"_s, u"--memory"_s, u"8GiB"_s}, env).code, 0);
        QVERIFY(calls().contains(u"limits.memory=8GiB"_s));
    }

    // ---- the default cap of a group: 8GiB for a new one, or what was set by hand
    // the container's settings while an app's ask has replaced the default
    static QString replaced(const QString &limit, const QString &normal)
    {
        return (limit.isEmpty() ? QString() : capped(limit)) + u",\"user.taos.limits_memory\":\"1\",\"user.taos.default_memory\":\"%1\""_s.arg(normal);
    }
    static QString capped(const QString &limit) { return u",\"limits.memory\":\"%1\""_s.arg(limit); }
    QMap<QString, QString> cappedCatalogue(const QString &id, const QString &limits)
    {
        catalogCopy(id, limits.isEmpty() ? QString() : u"\"limits\": {\"memory\": \"none\"}"_s, limits);
        return {{u"TAOS_APPGROUPS_CATALOG"_s, catDir}};
    }
    // an app that says nothing about memory, installed in image-gen
    QMap<QString, QString> installQuiet()
    {
        const QMap<QString, QString> env = cappedCatalogue(u"quiet"_s, u"\"limits\": {}"_s);
        const Run r = cli({u"install"_s, u"quiet"_s, u"--test-owner-ok"_s, u"quiet"_s}, env);
        [&] { QVERIFY2(r.code == 0, qPrintable(r.raw + r.err)); }();
        return env;
    }
    void aNewGroupIsMadeWithTheDefaultCap()
    {
        QCOMPARE(cli({u"group"_s, u"create"_s, u"work"_s}).code, 0);
        const QString c = calls();
        // given to init itself, so the container never exists without it, and nothing takes it off again
        QVERIFY2(c.contains(u"init images:debian/13 appgroup-work -p user-apps -c limits.memory=8GiB"_s), qPrintable(c));
        QVERIFY2(!c.contains(u"unset appgroup-work"_s), qPrintable(c));
        QVERIFY2(!c.contains(u"config set appgroup-work limits.memory"_s), qPrintable(c));
    }
    void anAppThatSaysNothingKeepsTheDefault()
    {
        installQuiet();
        QVERIFY2(calls().contains(u"init images:debian/13 appgroup-image-gen -p user-apps -c limits.memory=8GiB"_s), qPrintable(calls()));
        QVERIFY2(!calls().contains(u"unset appgroup-image-gen limits.memory"_s), qPrintable(calls()));
        QVERIFY2(!calls().contains(u"config set appgroup-image-gen limits.memory"_s), qPrintable(calls()));
    }
    void aGroupFromBeforeTheDefaultIsNotCapped()
    {
        setList(imageGenWith({}));
        installQuiet();
        QVERIFY2(!calls().contains(u"limits.memory"_s), qPrintable(calls()));
    }
    void aLimitSetByHandStays()
    {
        setList(imageGenWith({}, capped(u"16GiB"_s)));
        installQuiet();
        QVERIFY2(!calls().contains(u"limits.memory"_s), qPrintable(calls()));
    }
    void anAskReplacesTheDefaultAndWithdrawingItBringsTheDefaultBack_data()
    {
        QTest::addColumn<QString>("normal");
        QTest::addColumn<QString>("ask");
        QTest::addColumn<QStringList>("withdraw");
        const QStringList clear{u"placement"_s, u"clear"_s, u"quiet"_s}, def{u"placement"_s, u"set"_s, u"quiet"_s, u"--memory"_s, u"default"_s};
        QTest::newRow("more than 8GiB") << u"8GiB"_s << u"12GiB"_s << clear;
        QTest::newRow("no cap") << u"8GiB"_s << u"none"_s << clear;
        QTest::newRow("no cap instead of one set by hand") << u"16GiB"_s << u"none"_s << def;
        QTest::newRow("less than one set by hand") << u"16GiB"_s << u"4GiB"_s << def;
    }
    void anAskReplacesTheDefaultAndWithdrawingItBringsTheDefaultBack()
    {
        QFETCH(QString, normal);
        QFETCH(QString, ask);
        QFETCH(QStringList, withdraw);
        const QMap<QString, QString> env = installQuiet();
        const QString set = u"config set appgroup-image-gen "_s;
        setList(imageGenWith({}, capped(normal)));
        QFile::remove(fakeDir + u"/calls.log"_s);
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"quiet"_s, u"--memory"_s, ask}, env).code, 0);
        // one call for all of it: the group is never left with the new cap and no memory of the old one
        QVERIFY2(calls().contains(set + u"limits.memory="_s + (ask == u"none"_s ? QString() : ask) + u" user.taos.limits_memory="_s + ask
                                  + u" user.taos.default_memory="_s + normal), qPrintable(calls()));
        // applying again changes nothing
        setList(imageGenWith({}, (ask == u"none"_s ? QString() : capped(ask)) + u",\"user.taos.limits_memory\":\"%1\",\"user.taos.default_memory\":\"%2\""_s.arg(ask, normal)));
        QFile::remove(fakeDir + u"/calls.log"_s);
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"quiet"_s, u"--gpu"_s, kCard3060}, env).code, 0);
        QVERIFY2(!calls().contains(u"memory"_s), qPrintable(calls()));
        QCOMPARE(cli({u"groups"_s, u"--json"_s}).last.value(u"groups"_s).toArray().last().toObject().value(u"default_memory"_s).toString(), normal);
        QCOMPARE(cli(withdraw, env).code, 0);
        QVERIFY2(calls().contains(set + u"limits.memory="_s + normal + u" user.taos.limits_memory= user.taos.default_memory="_s), qPrintable(calls()));
        if (withdraw.contains(u"default"_s))   // only the memory setting goes, the card stays
            QCOMPARE(cli({u"placement"_s, u"get"_s, u"quiet"_s, u"--json"_s}, env).last.value(u"gpus"_s).toArray(), QJsonArray{kCard3060});
    }
    void groupsSayTheirDefault()
    {
        setList(imageGenWith({}, capped(u"8GiB"_s)));
        const QJsonArray g = cli({u"groups"_s, u"--json"_s}).last.value(u"groups"_s).toArray();
        QCOMPARE(g.size(), 2);
        QCOMPARE(g[0].toObject().value(u"default_memory"_s), QJsonValue(QString()));   // made before there was a default
        QCOMPARE(g[1].toObject().value(u"default_memory"_s), QJsonValue(u"8GiB"_s));
    }
    void inAMixedGroupTheLargestWins_data()
    {
        QTest::addColumn<QString>("limits");
        QTest::addColumn<QString>("want");
        QTest::addColumn<QString>("never");
        // beside an app that says nothing (so it has the default), in a new group
        QTest::newRow("smaller than the default") << u"\"limits\": {\"memory\": \"6GiB\"}"_s << QString() << u"config set appgroup-image-gen limits.memory"_s;
        QTest::newRow("larger than the default") << u"\"limits\": {\"memory\": \"10GiB\"}"_s << u"config set appgroup-image-gen limits.memory=10GiB"_s << u"limits.memory= "_s;
        QTest::newRow("no limit is the largest") << u"\"limits\": {\"memory\": \"none\"}"_s << u"config set appgroup-image-gen limits.memory= "_s << u"limits.memory=1"_s;
    }
    void inAMixedGroupTheLargestWins()
    {
        QFETCH(QString, limits);
        QFETCH(QString, want);
        QFETCH(QString, never);
        installQuiet();
        setList(imageGenWith({}, capped(u"8GiB"_s)));
        const QMap<QString, QString> env = cappedCatalogue(u"asks"_s, limits);
        QFile::remove(fakeDir + u"/calls.log"_s);
        const Run r = cli({u"install"_s, u"asks"_s, u"--test-owner-ok"_s, u"asks"_s}, env);
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QVERIFY2(want.isEmpty() || calls().contains(want), qPrintable(calls()));
        QVERIFY2(!calls().contains(never), qPrintable(calls()));
    }
    // ---- the same rules on a stand-in that keeps what it is told, so several steps and half-failed ones are covered
    QString cfgOf(const QString &key, const QString &ct = u"appgroup-image-gen"_s) const
    {
        for (const QJsonValue &v : QJsonDocument::fromJson(readAll(fakeDir + u"/list.json"_s)).array())
            if (v.toObject().value(u"name"_s).toString() == ct)
                return v.toObject().value(u"config"_s).toObject().value(key).toString();
        return u"(no container)"_s;
    }
    QString limitOf(const QString &ct = u"appgroup-image-gen"_s) const { return cfgOf(u"limits.memory"_s, ct); }
    QJsonObject groupRow(const QString &name, const QMap<QString, QString> &env = {})
    {
        for (const QJsonValue &v : cli({u"groups"_s, u"--json"_s}, env).last.value(u"groups"_s).toArray())
            if (v.toObject().value(u"name"_s).toString() == name)
                return v.toObject();
        return {};
    }
    // "quiet" says nothing about memory and lives in image-gen, whose limit is `normal`
    QMap<QString, QString> quietInGroupWith(const QString &normal)
    {
        always[u"FAKE_STATEFUL"_s] = u"1"_s;
        setList(imageGenWith({}, normal.isEmpty() ? QString() : capped(normal)));
        return installQuiet();
    }
    Run setMemory(const QString &app, const QString &limit, const QMap<QString, QString> &env)
    {
        return cli({u"placement"_s, u"set"_s, app, u"--memory"_s, limit, u"--json"_s}, env);
    }
    void anOldStoredNoneIsNoAsk()
    {
        // the first Settings page stored "none" on every apply, also when only the card was changed
        const QMap<QString, QString> env = quietInGroupWith(u"16GiB"_s);
        writeFile(dataDir + u"/placement.json"_s, "{\"apps\":{\"quiet\":{\"gpu\":\"0000:01:00.0\",\"memory\":\"none\"}}}");
        QCOMPARE(cli({u"groups"_s, u"--json"_s}, env).code, 0);
        QCOMPARE(cli({u"placement"_s, u"get"_s, u"quiet"_s, u"--json"_s}, env).last.value(u"memory"_s).toString(), QString());
        QCOMPARE(cli({u"placement"_s, u"get"_s, u"quiet"_s, u"--json"_s}, env).last.value(u"gpus"_s).toArray(), QJsonArray{kCard3090});
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"quiet"_s, u"--gpu"_s, kCard3060}, env).code, 0);
        QCOMPARE(limitOf(), u"16GiB"_s);
        // one chosen now is meant, and stays over the next change
        QCOMPARE(setMemory(u"quiet"_s, u"none"_s, env).code, 0);
        QCOMPARE(limitOf(), QString());
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"quiet"_s, u"--gpu"_s, u"auto"_s}, env).code, 0);
        QCOMPARE(limitOf(), QString());
        QCOMPARE(cli({u"placement"_s, u"get"_s, u"quiet"_s, u"--json"_s}, env).last.value(u"memory"_s).toString(), u"none"_s);
    }
    void anOldStoredNoneDoesNotLiftAnotherAppsLimit()
    {
        QMap<QString, QString> env = quietInGroupWith({});
        env = cappedCatalogue(u"asks"_s, u"\"limits\": {\"memory\": \"12GiB\"}"_s);
        writeFile(dataDir + u"/placement.json"_s, "{\"apps\":{\"asks\":{\"memory\":\"none\"}}}");
        QCOMPARE(cli({u"install"_s, u"asks"_s, u"--test-owner-ok"_s, u"asks"_s}, env).code, 0);
        QCOMPARE(limitOf(), u"12GiB"_s);
    }
    void everyFormIncusTakesIsCompared_data()
    {
        QTest::addColumn<QString>("normal");
        QTest::addColumn<QString>("ask");
        QTest::addColumn<QString>("want");
        QTest::addColumn<int>("mib");   // the default, as `groups --json` gives it
        QTest::newRow("decimal, larger") << u"16GB"_s << u"12GiB"_s << u"16GB"_s << 15259;
        QTest::newRow("decimal, smaller") << u"8GB"_s << u"8GiB"_s << u"8GiB"_s << 7629;
        QTest::newRow("bytes, larger") << u"17179869184"_s << u"12GiB"_s << u"17179869184"_s << 16384;
        QTest::newRow("KiB, equal") << u"8388608KiB"_s << u"8GiB"_s << u"8388608KiB"_s << 8192;
        QTest::newRow("part of the memory, larger") << u"50%"_s << u"12GiB"_s << u"50%"_s << 16384;
        QTest::newRow("part of the memory, smaller") << u"25%"_s << u"12GiB"_s << u"12GiB"_s << 8192;
    }
    void everyFormIncusTakesIsCompared()
    {
        QFETCH(QString, normal);
        QFETCH(QString, ask);
        QFETCH(QString, want);
        QFETCH(int, mib);
        writeFile(m_tmp.path() + u"/meminfo"_s, "MemTotal:       33554432 kB\nMemFree: 1 kB\n");
        always[u"TAOS_APPGROUPS_MEMINFO"_s] = m_tmp.path() + u"/meminfo"_s;
        quietInGroupWith(normal);
        const QMap<QString, QString> env = cappedCatalogue(u"asks"_s, u"\"limits\": {\"memory\": \"%1\"}"_s.arg(ask));
        QCOMPARE(cli({u"install"_s, u"asks"_s, u"--test-owner-ok"_s, u"asks"_s}, env).code, 0);
        QCOMPARE(limitOf(), want);
        QCOMPARE(groupRow(u"image-gen"_s).value(u"default_memory_mib"_s).toInt(), mib);
        QCOMPARE(cli({u"remove"_s, u"asks"_s}, env).code, 0);
        QCOMPARE(limitOf(), normal);
    }
    void groupsSayTheLimitInForce()
    {
        const QMap<QString, QString> env = quietInGroupWith(u"8GiB"_s);
        QCOMPARE(groupRow(u"image-gen"_s).value(u"memory_mib"_s), QJsonValue(8192));
        const Run r = setMemory(u"quiet"_s, u"none"_s, env);
        QVERIFY(r.last.contains(u"group_memory_mib"_s));
        QVERIFY(r.last.value(u"group_memory_mib"_s).isNull());
        QJsonObject g = groupRow(u"image-gen"_s);
        QVERIFY(g.contains(u"memory_mib"_s) && g.value(u"memory_mib"_s).isNull());
        QCOMPARE(g.value(u"default_memory_mib"_s), QJsonValue(8192));
        QCOMPARE(setMemory(u"quiet"_s, u"12GiB"_s, env).last.value(u"group_memory_mib"_s), QJsonValue(12288));
        QCOMPARE(groupRow(u"image-gen"_s).value(u"memory_mib"_s), QJsonValue(12288));
        // a limit that cannot be read is not "no limit"
        setList(imageGenWith({}, capped(u"lots"_s)));
        QCOMPARE(groupRow(u"image-gen"_s).value(u"memory_mib"_s), QJsonValue(-1));
    }
    void aLimitSetByHandWhileAnAskHoldsIsNotLost()
    {
        const QMap<QString, QString> env = quietInGroupWith(u"8GiB"_s);
        QCOMPARE(setMemory(u"quiet"_s, u"12GiB"_s, env).code, 0);
        QProcess::execute(u"python3"_s, {u"-I"_s, QFileInfo(QStringLiteral(FAKE_INCUS)).path() + u"/fakeincus_config.py"_s, fakeDir + u"/list.json"_s,
                                        u"config"_s, u"set"_s, u"appgroup-image-gen"_s, u"limits.memory=20GiB"_s});
        QCOMPARE(groupRow(u"image-gen"_s).value(u"default_memory"_s).toString(), u"20GiB"_s);
        QCOMPARE(setMemory(u"quiet"_s, u"6GiB"_s, env).code, 0);
        QCOMPARE(limitOf(), u"6GiB"_s);
        QCOMPARE(cli({u"placement"_s, u"clear"_s, u"quiet"_s}, env).code, 0);
        QCOMPARE(limitOf(), u"20GiB"_s);
    }
    void theMarkerOfEarlierVersionsStillBringsTheDefaultBack()
    {
        const QMap<QString, QString> env = quietInGroupWith(u"8GiB"_s);
        setList(imageGenWith({}, replaced(u"12GiB"_s, u"8GiB"_s)));
        QCOMPARE(cli({u"placement"_s, u"clear"_s, u"quiet"_s}, env).code, 0);
        QCOMPARE(limitOf(), u"8GiB"_s);
        QCOMPARE(cfgOf(u"user.taos.limits_memory"_s), QString());
    }
    void aRefusedChangeLeavesTheGroupAsItWasAndSaysSo()
    {
        const QMap<QString, QString> env = quietInGroupWith(u"8GiB"_s);
        QMap<QString, QString> refuse = env;
        refuse[u"FAKE_FAIL_SET"_s] = u"limits.memory="_s;
        QCOMPARE(setMemory(u"quiet"_s, u"12GiB"_s, refuse).code, 4);
        QCOMPARE(limitOf(), u"8GiB"_s);
        QCOMPARE(cfgOf(u"user.taos.default_memory"_s) + cfgOf(u"user.taos.limits_memory"_s), QString());
        QCOMPARE(setMemory(u"quiet"_s, u"12GiB"_s, env).code, 0);   // trying again works
        QCOMPARE(limitOf(), u"12GiB"_s);
        // clear and remove do not say "done" over a limit that still holds
        Run r = cli({u"placement"_s, u"clear"_s, u"quiet"_s, u"--json"_s}, refuse);
        QCOMPARE(r.code, 4);
        QVERIFY(!r.last.value(u"ok"_s).toBool(true));
        r = cli({u"remove"_s, u"quiet"_s, u"--json"_s}, refuse);
        QCOMPARE(r.code, 4);
        QVERIFY2(r.last.value(u"error"_s).toString().contains(u"was removed"_s), qPrintable(r.raw));
    }
    void aFailedInstallTakesItsAskBack()
    {
        quietInGroupWith(u"8GiB"_s);
        const QMap<QString, QString> env = cappedCatalogue(u"asks"_s, u"\"limits\": {\"memory\": \"none\"}"_s);
        QDir(xdgData).removeRecursively();
        writeFile(xdgData, "in the way of the launcher");   // the launcher cannot be written
        const Run r = cli({u"install"_s, u"asks"_s, u"--test-owner-ok"_s, u"asks"_s}, env);
        QFile::remove(xdgData);
        QVERIFY(r.code != 0);
        QVERIFY2(calls().contains(u"user.taos.limits_memory=none"_s), qPrintable(calls()));   // it did hold during the install
        QCOMPARE(limitOf(), u"8GiB"_s);
    }
    void aMoveCarriesTheAskAndAFailedOneTakesItBack()
    {
        const QMap<QString, QString> env = quietInGroupWith(u"8GiB"_s);
        QCOMPARE(setMemory(u"quiet"_s, u"none"_s, env).code, 0);
        QCOMPARE(cli({u"group"_s, u"create"_s, u"work"_s}, env).code, 0);
        const QString work = u"appgroup-work"_s;
        const QStringList move{u"move"_s, u"quiet"_s, u"--to"_s, u"group:work"_s, u"--json"_s};
        QMap<QString, QString> bad = env;
        bad[u"FAKE_LDD_MISSING"_s] = u"1"_s;   // it would not start there
        QVERIFY(cli(move, bad).code != 0);
        QCOMPARE(limitOf(work), u"8GiB"_s);
        QCOMPARE(limitOf(), QString());
        bad = env;
        bad[u"FAKE_FAIL_EXEC"_s] = u"/.backup/"_s;   // it moved, but the old data could not be set aside
        const Run r = cli(move, bad);
        QVERIFY2(r.code != 0 && r.last.value(u"error"_s).toString().contains(u"now lives in"_s), qPrintable(r.raw));
        QCOMPARE(limitOf(work), QString());
        QCOMPARE(limitOf(), u"8GiB"_s);   // nobody asks there any more
    }
    void anAppInstalledBeforeItsManifestAskedKeepsTheRulingWhenMoved()
    {
        // ComfyUI installed by an earlier version: its saved manifest has no limits, the catalogue's asks for none
        always[u"FAKE_STATEFUL"_s] = u"1"_s;
        QVERIFY2(installComfy().code == 0, "install");
        QJsonObject idx = QJsonDocument::fromJson(readAll(dataDir + u"/installed.json"_s)).object();
        QJsonObject apps = idx.value(u"apps"_s).toObject(), rec = apps.value(u"comfyui-desktop"_s).toObject(), m = rec.value(u"manifest"_s).toObject();
        m.remove(u"limits"_s);
        rec[u"manifest"_s] = m;
        apps[u"comfyui-desktop"_s] = rec;
        idx[u"apps"_s] = apps;
        writeFile(dataDir + u"/installed.json"_s, QJsonDocument(idx).toJson());
        QCOMPARE(cli({u"group"_s, u"create"_s, u"work"_s}).code, 0);
        const Run r = cli({u"move"_s, u"comfyui-desktop"_s, u"--to"_s, u"group:work"_s, u"--json"_s});
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        QCOMPARE(limitOf(u"appgroup-work"_s), QString());
        QCOMPARE(cfgOf(u"user.taos.default_memory"_s, u"appgroup-work"_s), u"8GiB"_s);
    }
    void aManifestMayAskForNoLimitButNotForNonsense()
    {
        QString t = QString::fromUtf8(readAll(QStringLiteral(CATALOG_DIR) + u"/comfyui-desktop.json"_s));
        Manifest m;
        QString err;
        QVERIFY2(parseManifest(t.toUtf8(), &m, &err), qPrintable(err));
        QCOMPARE(m.limitsMemory, u"none"_s);
        QVERIFY(!parseManifest(t.replace(u"{\"memory\": \"none\"}"_s, u"{\"memory\": \"lots\"}"_s).toUtf8(), &m, &err));
        QVERIFY2(err.contains(u"none"_s), qPrintable(err));
    }
    void aGroupHoldsTheLargestCapAndEveryChosenCard()
    {
        // two apps in one group: a container has one memory limit and its devices are shared, so the group gets the larger cap
        // and one device per distinct chosen card
        cappedCatalogue(u"capped"_s, u"\"limits\": {\"memory\": \"6GiB\"}"_s);
        const QMap<QString, QString> env{{u"TAOS_APPGROUPS_CATALOG"_s, catDir}};
        QVERIFY2(cli({u"install"_s, u"capped"_s, u"--test-owner-ok"_s, u"capped"_s}, env).code == 0, "first");
        setList(imageGenWith({}));
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"capped"_s, u"--gpu"_s, kCard3060}, env).code, 0);
        QFile::remove(fakeDir + u"/calls.log"_s);
        cappedCatalogue(u"capped2"_s, u"\"limits\": {\"memory\": \"10GiB\"}"_s);
        const Run r = cli({u"install"_s, u"capped2"_s, u"--test-owner-ok"_s, u"capped2"_s}, env);
        QVERIFY2(r.code == 0, qPrintable(r.raw + r.err));
        const QString c = calls();
        QVERIFY2(c.contains(u"limits.memory=10GiB"_s), qPrintable(c));
        QVERIFY(c.contains(u"gpu-compute-0000-01-00-0 gpu pci=0000:01:00.0"_s));
        QVERIFY(c.contains(u"gpu-compute-0000-02-00-0 gpu pci=0000:02:00.0"_s));
        // the group has another app, which might be running: it is never restarted under it (the person is told)
        QVERIFY(!c.contains(u"restart appgroup-image-gen"_s));
        QVERIFY(r.err.contains(u"has other apps"_s));
    }

    // ---- state from before this change
    void aSingleCardPlacementFromBeforeStillReads()
    {
        // placement.json as the first version wrote it: one "gpu" string per app
        QVERIFY2(installComfy().code == 0, "install");
        writeFile(dataDir + u"/placement.json"_s, "{\"apps\": {\"comfyui-desktop\": {\"gpu\": \"0000:02:00.0\", \"memory\": \"8GiB\"}}}");
        const Run g = cli({u"placement"_s, u"get"_s, u"comfyui-desktop"_s, u"--json"_s});
        QCOMPARE(g.last.value(u"gpus"_s).toArray(), QJsonArray{kCard3060});
        QCOMPARE(g.last.value(u"memory"_s).toString(), u"8GiB"_s);
        QCOMPARE(cli({u"placement"_s, u"get"_s, u"--json"_s}).last.value(u"apps"_s).toObject().value(u"comfyui-desktop"_s).toObject().value(u"gpus"_s).toArray(),
                 QJsonArray{kCard3060});
        setList(imageGenWith({}));
        QFile::remove(fakeDir + u"/calls.log"_s);
        // changing only the memory keeps the card it had
        QCOMPARE(cli({u"placement"_s, u"set"_s, u"comfyui-desktop"_s, u"--memory"_s, u"none"_s}).code, 0);
        QVERIFY2(calls().contains(u"gpu-compute-0000-02-00-0 gpu pci=0000:02:00.0"_s), qPrintable(calls()));
    }
    void anIndexWithoutPlacementStillWorks()
    {
        QVERIFY2(cli({u"install"_s, u"antigravity"_s, u"--test-owner-ok"_s, u"antigravity"_s},
                     {{u"FAKE_SHA"_s, u"7baa36baab285cb46101af958b8f7be6305458db9a44d8b3d0938d61f38597d7"_s},
                      {u"FAKE_FPR"_s, u"35BAA0B33E9EB396F59CA838C0BA5CE6DC6315A3"_s}}).code == 0, "old-style app");
        QVERIFY(!QFileInfo::exists(dataDir + u"/placement.json"_s));
        const Run g = cli({u"placement"_s, u"get"_s, u"--json"_s});
        QCOMPARE(g.code, 0);
        QCOMPARE(g.last.value(u"apps"_s).toObject().size(), 0);
        QCOMPARE(cli({u"launchers"_s, u"sync"_s}).code, 0);
        QCOMPARE(cli({u"list"_s, u"--json"_s}).last.value(u"apps"_s).toArray().size(), 1);
    }
};

QTEST_GUILESS_MAIN(TstGpuCompute)
#include "tst_gpucompute.moc"
