// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QInputDevice>
#include <QMarginsF>
#include <QObject>
#include <QSet>
#include <QSize>
#include <QVariantList>

class QScreen;
class QWindow;

// FormFactor: what a single output/surface is and how it is used. One instance
// per window, reporting the screen that window is on (a phone driving an external
// monitor with a shorter side of 1024 dp or more reports desktop there). Every property NOTIFYs `changed`, so QML
// bindings follow a resize, a move to another screen or an override without
// anything restarting.
//
// sizeClass comes from the output's logical width in dp (documented breakpoints):
//   compact   width  < 600 dp
//   regular   600 <= width < 1024 dp
//   expanded  width >= 1024 dp
// surface is what the device is, so turning it round changes nothing. It goes by
// the shorter side, and only with a touch screen present (in the session, not
// per output):
//   phone     touch and shorter side < 600 dp
//   tablet    touch and 600 <= shorter side < 1024 dp
//   desktop   the rest, so every output without touch
// A phone on its side is therefore surface phone with sizeClass regular. It
// depends on the same device list as inputType, with the limits below.
// orientation is portrait when height is greater than width, else landscape.
// inputType is touch, pointer or both, from Qt's input device list. It is read
// when the window is made and again when its screen or that screen's geometry
// changes. On Wayland, the only platform the shell runs on, that list does not
// follow the seat: a mouse that is detached is not noticed (Qt keeps listing a
// pointer until the program restarts), and a keyboard does not count (Qt lists
// no keyboard device for it).
// safeAreas are the top, bottom, left and right insets in dp.
//
// TAOS_FORM_FACTOR=phone-portrait|phone-landscape|desktop stands in for the
// output (412x915 touch, 915x412 touch, 1920x1080 pointer) for tests and
// screenshots, so it reports exactly what a real output of that size does.
class FormFactor : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString sizeClass READ sizeClass NOTIFY changed)
    Q_PROPERTY(QString inputType READ inputType NOTIFY changed)
    Q_PROPERTY(QString orientation READ orientation NOTIFY changed)
    Q_PROPERTY(QVariantList safeAreas READ safeAreas NOTIFY changed)
    Q_PROPERTY(QString surface READ surface NOTIFY changed)
public:
    enum InputFlag { NoInput = 0, Touch = 1, Pointer = 2 };
    Q_DECLARE_FLAGS(InputFlags, InputFlag)

    // logicalSizeDp: the output's logical size in device-independent pixels.
    // inputs: the touch/pointer devices present on this output right now.
    FormFactor(const QSize &logicalSizeDp, qreal devicePixelRatio, InputFlags inputs,
               QObject *parent = nullptr);
    ~FormFactor() override;
    // The one way a shell program makes one: it reports the screen `window` is on, and follows the
    // window to another screen (a launcher opened elsewhere, a monitor unplugged) and that screen's geometry.
    // Qt screen geometry is already in dp, so it is never divided by the pixel ratio again.
    // With no screen (or Qt's 0x0 stand-in) it keeps the last value; with none yet, a 1920x1080 desktop. taos::loadView (viewloader.h) puts one in a window's QML.
    static FormFactor *forWindow(QWindow *window, QObject *parent);

    // The output's logical size in dp; recomputes sizeClass, orientation, surface.
    void setSize(const QSize &logicalSizeDp);
    QSize size() const { return m_size; }
    qreal devicePixelRatio() const { return m_devicePixelRatio; }
    // Live input devices on this output; recomputes inputType.
    void setInputs(InputFlags inputs);
    InputFlags inputs() const { return m_inputs; }
    // Top, bottom, left, right insets in dp.
    void setSafeAreas(const QMarginsF &areas);
    QMarginsF safeAreasMargins() const { return m_areas; }

    QString sizeClass() const { return m_sizeClass; }
    QString inputType() const { return m_inputType; }
    QString orientation() const { return m_orientation; }
    // [top, bottom, left, right] in dp, for QML.
    QVariantList safeAreas() const;
    QString surface() const { return m_surface; }

    // Test and screenshot override: phone-portrait, phone-landscape, desktop,
    // or "" to clear it and report from the output again. Process-wide.
    static void setOverride(const QString &name);
    static QString override() { return m_override; }
    // The input flags the running session actually has (QGuiApplication), for
    // shell mains to pass to the constructor. No real devices offscreen.
    static InputFlags inputsFromDevices();
    // The same for a given list. Qt invents a "core pointer" and a "core keyboard" when a session has none;
    // they are not devices, and counting them would make a touch-only phone report `both`.
    static InputFlags inputsFrom(const QList<const QInputDevice *> &devices);
    // The flag one device type counts as; a touchpad is a pointer, not touch.
    static InputFlags inputFlagsFor(QInputDevice::DeviceType type);

signals:
    void changed();

private:
    static const char *kCompact, *kRegular, *kExpanded;
    static const char *kTouch, *kPointer, *kBoth;
    static const char *kPortrait, *kLandscape;
    static const char *kPhone, *kTablet, *kDesktop;
    void recompute();
    void followScreen(QScreen *screen);
    static QString sizeClassForWidth(int widthDp);
    static QString surfaceForSize(const QSize &dp, bool touch);

    QSize m_size;
    qreal m_devicePixelRatio;
    InputFlags m_inputs;
    QMarginsF m_areas;
    QString m_sizeClass, m_inputType, m_orientation, m_surface;
    QMetaObject::Connection m_screenConn;
    static QString m_override;
    static QSet<FormFactor *> m_instances;
};

Q_DECLARE_OPERATORS_FOR_FLAGS(FormFactor::InputFlags)
