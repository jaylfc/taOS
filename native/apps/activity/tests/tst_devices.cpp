// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>
#include <QJsonDocument>

#include "devices.h"

using namespace Qt::StringLiterals;
using namespace Taos::Activity;

static QVariantMap parse(const QByteArray &j) { return QJsonDocument::fromJson(j).object().toVariantMap(); }

class TstDevices : public QObject
{
    Q_OBJECT
private Q_SLOTS:
    void convertPassesRealShape()
    {
        const QVariantMap dev = parse(R"({
            "hardware":{"cpu":{"model":"AMD Ryzen"},"ram_mb":65536},
            "stats":{
                "cpu":{"cores":[{"core":0,"load_percent":12.5,"freq_khz":3400000},{"core":1,"load_percent":null,"freq_khz":null}],"load_avg":[1.0,0.5,0.25],"overall_percent":12.5},
                "memory":{"total_mb":16384,"used_mb":8192,"available_mb":8192,"percent":50.0,"swap_total_mb":2048,"swap_used_mb":256,"swap_percent":12.5},
                "npu":{"cores":[{"core":0,"load_percent":30.0}],"freq_hz":1000000000,"type":"rknpu","tops":6},
                "gpus":[
                    {"index":0,"model":"RTX 3090","type":"nvidia","load":41,"vram":{"percent":62.5,"used_mb":15360,"total_mb":24576},"temperature":70,"watts":200,"freq_hz":1695000000,"freq_max_hz":2100000000,"shared_memory":false},
                    {"index":1,"model":"UHD","type":"intel","load":null,"vram":{"percent":null,"used_mb":null,"total_mb":null},"temperature":null,"watts":null,"shared_memory":true}
                ],
                "thermal":[{"name":"soc","temp_c":55.0},{"name":"gpu","temp_c":null}],
                "disk":[{"name":"/","used":100,"total":200},{"name":"/data","used":50,"total":100}],
                "network":[{"name":"eth0","rx_bps":100.0,"tx_bps":null,"rx_total":1,"tx_total":2}]
            }
        })");
        const QVariantMap out = Devices::convert(dev);
        const QVariantMap act = out.value(u"activity"_s).toMap();
        QVERIFY(!act.isEmpty());

        const QVariantMap disk = act.value(u"disk"_s).toMap();
        QCOMPARE(disk.value(u"total_gb"_s).toDouble(), 0.0); // 300 bytes rounds to 0 GB
        QVERIFY(disk.value(u"usage_percent"_s).isValid());
        const QVariantList drives = disk.value(u"drives"_s).toList();
        QCOMPARE(drives.size(), 2);
        QCOMPARE(drives.at(0).toMap().value(u"name"_s).toString(), u"/"_s);

        const QVariantList net = act.value(u"network"_s).toList();
        QCOMPARE(net.size(), 1);
        QCOMPARE(net.at(0).toMap().value(u"name"_s).toString(), u"eth0"_s);
        QCOMPARE(net.at(0).toMap().value(u"rx_bps"_s).toDouble(), 100.0);
        QVERIFY(net.at(0).toMap().value(u"tx_bps"_s).isNull());

        const QVariantList gpus = act.value(u"gpus"_s).toList();
        QCOMPARE(gpus.size(), 2);
        QCOMPARE(gpus.at(0).toMap().value(u"loadPercent"_s).toDouble(), 41.0);
        QVERIFY(gpus.at(1).toMap().value(u"loadPercent"_s).isNull());
        QCOMPARE(gpus.at(0).toMap().value(u"watts"_s).toDouble(), 200.0);
        QVERIFY(gpus.at(1).toMap().value(u"watts"_s).isNull());
        QCOMPARE(gpus.at(0).toMap().value(u"freqHz"_s).toDouble(), 1695000000.0);
        QCOMPARE(gpus.at(0).toMap().value(u"freqMaxHz"_s).toDouble(), 2100000000.0);
        QCOMPARE(gpus.at(0).toMap().value(u"sharedMemory"_s).toBool(), false);
        QCOMPARE(gpus.at(1).toMap().value(u"sharedMemory"_s).toBool(), true);

        const QVariantList therm = act.value(u"thermal"_s).toList();
        QCOMPARE(therm.size(), 2);
        QVERIFY(therm.at(1).toMap().value(u"temp_c"_s).isNull());

        const QVariantList cores = act.value(u"cpu"_s).toMap().value(u"cores"_s).toList();
        QCOMPARE(cores.size(), 2);
        QVERIFY(cores.at(1).toMap().value(u"load_percent"_s).isNull());
    }

    void nullStatsStayNull()
    {
        const QVariantMap dev = parse(R"({"hardware":{},"stats":null})");
        const QVariantMap out = Devices::convert(dev);
        QVERIFY(!out.value(u"activity"_s).isValid() || out.value(u"activity"_s).isNull());
    }

    void nullPartsStayNull()
    {
        const QVariantMap dev = parse(R"({"hardware":{},"stats":{"cpu":null,"memory":null,"npu":null,"gpus":null,"thermal":null,"disk":null,"network":null}})");
        const QVariantMap out = Devices::convert(dev);
        const QVariantMap act = out.value(u"activity"_s).toMap();
        QVERIFY(act.value(u"cpu"_s).isNull());
        QVERIFY(act.value(u"memory"_s).isNull());
        QVERIFY(act.value(u"npu"_s).isNull());
        QVERIFY(act.value(u"gpus"_s).isNull());
        QVERIFY(act.value(u"thermal"_s).isNull());
        QVERIFY(act.value(u"disk"_s).isNull());
        QVERIFY(act.value(u"network"_s).isNull());
    }

    void emptyListsStayEmpty()
    {
        const QVariantMap dev = parse(R"({"hardware":{},"stats":{"cpu":{"cores":[],"load_avg":null,"overall_percent":null},"memory":null,"npu":{"cores":[],"freq_hz":null,"type":null,"tops":null},"gpus":[],"thermal":[],"disk":[],"network":[]}})");
        const QVariantMap out = Devices::convert(dev);
        const QVariantMap act = out.value(u"activity"_s).toMap();
        QCOMPARE(act.value(u"gpus"_s).toList().size(), 0);
        QCOMPARE(act.value(u"thermal"_s).toList().size(), 0);
        QCOMPARE(act.value(u"disk"_s).toList().size(), 0);
        QCOMPARE(act.value(u"network"_s).toList().size(), 0);
        QCOMPARE(act.value(u"cpu"_s).toMap().value(u"cores"_s).toList().size(), 0);
    }

    void noFakeShapeBranches()
    {
        const QVariantMap dev = parse(R"({"hardware":{},"stats":{"disk":{"total":2000,"used":1000},"network":[{"iface":"eth0","rates":{"rx_bps":100,"tx_bps":50}}]}})");
        const QVariantMap out = Devices::convert(dev);
        const QVariantMap act = out.value(u"activity"_s).toMap();
        QVERIFY(!act.value(u"disk"_s).isValid() || act.value(u"disk"_s).isNull() || act.value(u"disk"_s).toList().isEmpty());
        const QVariantList net = act.value(u"network"_s).toList();
        QCOMPARE(net.size(), 1);
        QVERIFY(net.at(0).toMap().value(u"name"_s).toString().isEmpty());
        QVERIFY(net.at(0).toMap().value(u"rx_bps"_s).isNull());
        QVERIFY(net.at(0).toMap().value(u"tx_bps"_s).isNull());
    }
};

QTEST_GUILESS_MAIN(TstDevices)
#include "tst_devices.moc"
