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
        ff.setSafeAreas(QMarginsF(8, 12, 5, 20));                // QMarginsF is left, top, right, bottom
        QCOMPARE(ff.safeAreas(), (QVariantList{12.0, 20.0, 8.0, 5.0}));   // ours: top, bottom, left, right
        QCOMPARE(spy.count(), 1);
        ff.setSafeAreas(QMarginsF(8, 12, 5, 20));                // no change, no notify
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
    // A laptop's touchpad must not switch the shell to its touch layout.
    void touchpadIsAPointer() {
        using T = QInputDevice::DeviceType;
        QCOMPARE(FormFactor::inputFlagsFor(T::TouchPad), FormFactor::InputFlags(FormFactor::Pointer));
        QCOMPARE(FormFactor::inputFlagsFor(T::TouchScreen), FormFactor::InputFlags(FormFactor::Touch));
        QCOMPARE(FormFactor::inputFlagsFor(T::Mouse), FormFactor::InputFlags(FormFactor::Pointer));
        QCOMPARE(FormFactor::inputFlagsFor(T::Unknown), FormFactor::InputFlags(FormFactor::NoInput));
    }
};

QTEST_MAIN(TestFormFactor)
#include "test_formfactor.moc"
