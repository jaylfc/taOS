// SPDX-License-Identifier: AGPL-3.0-or-later
#include <QtTest>

#include "formfactor.h"

// FormFactor: one instance per output, every property NOTIFYs changed. Size
// class from logical width in dp (compact < 600, regular 600-1023, expanded
// >= 1024), live inputType, orientation, safeAreas, surface derived from the
// size class, overridable with TAOS_FORM_FACTOR.
class TestFormFactor : public QObject {
    Q_OBJECT
private slots:
    void sizeClassFromWidth() {
        FormFactor ff(QSize(400, 900), 1, FormFactor::Touch);
        QCOMPARE(ff.sizeClass(), QStringLiteral("compact"));
        QCOMPARE(ff.surface(), QStringLiteral("phone"));

        ff.setSize(QSize(700, 900));
        QCOMPARE(ff.sizeClass(), QStringLiteral("regular"));
        QCOMPARE(ff.surface(), QStringLiteral("tablet"));

        ff.setSize(QSize(1200, 900));
        QCOMPARE(ff.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(ff.surface(), QStringLiteral("desktop"));
    }
    void breakpoints() {
        FormFactor ff(QSize(599, 900), 1, FormFactor::NoInput);
        QCOMPARE(ff.sizeClass(), QStringLiteral("compact"));
        ff.setSize(QSize(600, 900));
        QCOMPARE(ff.sizeClass(), QStringLiteral("regular"));
        ff.setSize(QSize(1023, 900));
        QCOMPARE(ff.sizeClass(), QStringLiteral("regular"));
        ff.setSize(QSize(1024, 900));
        QCOMPARE(ff.sizeClass(), QStringLiteral("expanded"));
    }
    void orientationFromSize() {
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QCOMPARE(ff.orientation(), QStringLiteral("portrait"));
        ff.setSize(QSize(915, 412));
        QCOMPARE(ff.orientation(), QStringLiteral("landscape"));
        ff.setSize(QSize(1920, 1080));
        QCOMPARE(ff.orientation(), QStringLiteral("landscape"));
        ff.setSize(QSize(1080, 1920));
        QCOMPARE(ff.orientation(), QStringLiteral("portrait"));
    }
    void inputTypeLive() {
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QSignalSpy spy(&ff, &FormFactor::changed);
        QCOMPARE(ff.inputType(), QStringLiteral("touch"));
        QCOMPARE(spy.count(), 0);

        ff.setInputs(FormFactor::Touch | FormFactor::Pointer);   // attach a keyboard / mouse
        QCOMPARE(ff.inputType(), QStringLiteral("both"));
        QCOMPARE(spy.count(), 1);

        ff.setInputs(FormFactor::Pointer);                       // touch screen unplugged
        QCOMPARE(ff.inputType(), QStringLiteral("pointer"));
        QCOMPARE(spy.count(), 2);

        ff.setInputs(FormFactor::Touch);                         // back to touch only
        QCOMPARE(ff.inputType(), QStringLiteral("touch"));
        QCOMPARE(spy.count(), 3);
    }
    void perOutputIndependence() {
        FormFactor phone(QSize(412, 915), 1, FormFactor::Touch);
        FormFactor desktop(QSize(1920, 1080), 1, FormFactor::Pointer);
        QCOMPARE(phone.sizeClass(), QStringLiteral("compact"));
        QCOMPARE(phone.surface(), QStringLiteral("phone"));
        QCOMPARE(desktop.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(desktop.surface(), QStringLiteral("desktop"));
        QCOMPARE(phone.inputType(), QStringLiteral("touch"));
        QCOMPARE(desktop.inputType(), QStringLiteral("pointer"));
        // resizing one output does not move the other
        phone.setSize(QSize(1920, 1080));
        QCOMPARE(phone.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(desktop.sizeClass(), QStringLiteral("expanded"));
    }
    void safeAreas() {
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QCOMPARE(ff.safeAreas(), (QVariantList{0.0, 0.0, 0.0, 0.0}));
        QSignalSpy spy(&ff, &FormFactor::changed);
        ff.setSafeAreas(QMarginsF(8, 12, 4, 4));
        QCOMPARE(ff.safeAreas(), (QVariantList{8.0, 12.0, 4.0, 4.0}));
        QCOMPARE(spy.count(), 1);
        ff.setSafeAreas(QMarginsF(8, 12, 4, 4));                 // no change, no notify
        QCOMPARE(spy.count(), 1);
    }
    void envOverride() {
        FormFactor::setOverride(QLatin1String("phone-portrait"));
        FormFactor desktop(QSize(1920, 1080), 1, FormFactor::Pointer);
        QCOMPARE(desktop.sizeClass(), QStringLiteral("compact"));
        QCOMPARE(desktop.inputType(), QStringLiteral("touch"));
        QCOMPARE(desktop.orientation(), QStringLiteral("portrait"));
        QCOMPARE(desktop.surface(), QStringLiteral("phone"));

        FormFactor::setOverride(QLatin1String("phone-landscape"));
        FormFactor phoneLand(QSize(412, 915), 1, FormFactor::Touch);
        QCOMPARE(phoneLand.sizeClass(), QStringLiteral("compact"));
        QCOMPARE(phoneLand.orientation(), QStringLiteral("landscape"));
        QCOMPARE(phoneLand.surface(), QStringLiteral("phone"));

        FormFactor::setOverride(QLatin1String("desktop"));
        FormFactor phone(QSize(412, 915), 1, FormFactor::Touch);
        QCOMPARE(phone.sizeClass(), QStringLiteral("expanded"));
        QCOMPARE(phone.inputType(), QStringLiteral("pointer"));
        QCOMPARE(phone.orientation(), QStringLiteral("landscape"));
        QCOMPARE(phone.surface(), QStringLiteral("desktop"));

        FormFactor::setOverride(QString());
        FormFactor back(QSize(412, 915), 1, FormFactor::Touch);
        QCOMPARE(back.sizeClass(), QStringLiteral("compact"));
        QCOMPARE(back.surface(), QStringLiteral("phone"));
        QCOMPARE(back.inputType(), QStringLiteral("touch"));
        QCOMPARE(back.orientation(), QStringLiteral("portrait"));
    }
    void overrideNotifies() {
        FormFactor::setOverride(QString());
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QSignalSpy spy(&ff, &FormFactor::changed);
        FormFactor::setOverride(QLatin1String("desktop"));
        QCOMPARE(spy.count(), 1);
        QCOMPARE(ff.surface(), QStringLiteral("desktop"));
        FormFactor::setOverride(QLatin1String("desktop"));       // same, no notify
        QCOMPARE(spy.count(), 1);
        FormFactor::setOverride(QString());
        QCOMPARE(spy.count(), 2);
        FormFactor::setOverride(QString());
    }
    void remoteOverrideSetAndRevert() {
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QSignalSpy spy(&ff, &FormFactor::changed);
        QCOMPARE(ff.hasRemoteOverride(), false);
        QVERIFY(ff.setRemoteOverride(QLatin1String("stream-engine"), QLatin1String("expanded"),
                                     QLatin1String("landscape"), QMarginsF(8, 12, 4, 4),
                                     QLatin1String("touch")));
        QCOMPARE(ff.hasRemoteOverride(), true);
        QCOMPARE(ff.remoteOverrideOwner(), QLatin1String("stream-engine"));
        QCOMPARE(ff.sizeClass(), QLatin1String("expanded"));
        QCOMPARE(ff.surface(), QLatin1String("desktop"));
        QCOMPARE(ff.orientation(), QLatin1String("landscape"));
        QCOMPARE(ff.inputType(), QLatin1String("touch"));
        QCOMPARE(ff.safeAreas(), (QVariantList{8.0, 12.0, 4.0, 4.0}));
        QCOMPARE(spy.count(), 1);  // live re-layout on set

        QVERIFY(ff.revertRemoteOverride(QLatin1String("stream-engine")));
        QCOMPARE(ff.hasRemoteOverride(), false);
        QCOMPARE(ff.sizeClass(), QLatin1String("compact"));  // restored exactly
        QCOMPARE(ff.surface(), QLatin1String("phone"));
        QCOMPARE(ff.orientation(), QLatin1String("portrait"));
        QCOMPARE(ff.inputType(), QLatin1String("touch"));
        QCOMPARE(ff.safeAreas(), (QVariantList{0.0, 0.0, 0.0, 0.0}));
        QCOMPARE(spy.count(), 2);  // live re-layout on revert
    }
    void remoteOverrideRejectedForWrongCaller() {
        FormFactor ff(QSize(412, 915), 1, FormFactor::Touch);
        QVERIFY(ff.setRemoteOverride(QLatin1String("engine-a"), QLatin1String("expanded"),
                                     QLatin1String("landscape"), QMarginsF(8, 12, 4, 4),
                                     QLatin1String("touch")));
        QVERIFY(!ff.setRemoteOverride(QLatin1String("engine-b"), QLatin1String("expanded"),
                                      QLatin1String("landscape"), QMarginsF(0, 0, 0, 0),
                                      QLatin1String("touch")));  // not the owner
        QVERIFY(!ff.revertRemoteOverride(QLatin1String("engine-b")));  // not the owner
        QVERIFY(ff.revertRemoteOverride(QLatin1String("engine-a")));  // owner reverts
        QCOMPARE(ff.hasRemoteOverride(), false);
    }
    void remoteOverrideScopedPerOutput() {
        FormFactor phone(QSize(412, 915), 1, FormFactor::Touch);
        FormFactor desktop(QSize(1920, 1080), 1, FormFactor::Pointer);
        QVERIFY(phone.setRemoteOverride(QLatin1String("engine-a"), QLatin1String("expanded"),
                                        QLatin1String("landscape"), QMarginsF(8, 12, 4, 4),
                                        QLatin1String("touch")));
        QCOMPARE(phone.sizeClass(), QLatin1String("expanded"));
        QCOMPARE(phone.surface(), QLatin1String("desktop"));
        QCOMPARE(desktop.sizeClass(), QLatin1String("expanded"));  // unchanged
        QCOMPARE(desktop.surface(), QLatin1String("desktop"));
        QCOMPARE(desktop.orientation(), QLatin1String("landscape"));
        QCOMPARE(desktop.inputType(), QLatin1String("pointer"));
        QVERIFY(phone.revertRemoteOverride(QLatin1String("engine-a")));
        QCOMPARE(phone.sizeClass(), QLatin1String("compact"));  // restored exactly
        QCOMPARE(phone.inputType(), QLatin1String("touch"));
    }
};

QTEST_MAIN(TestFormFactor)
#include "test_formfactor.moc"
