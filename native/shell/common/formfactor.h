// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QInputDevice>
#include <QMarginsF>
#include <QObject>
#include <QSet>
#include <QSize>
#include <QVariantList>

class QScreen;

// FormFactor: what a single output/surface is and how it is used. One instance
// per QQuickWindow/screen (a phone driving an external monitor reports desktop
// on that output). Every property NOTIFYs `changed`, so QML bindings follow a
// resize, a keyboard or mouse being attached or detached, or an override
// without anything restarting.
//
// sizeClass comes from the output's logical width in dp (documented breakpoints):
//   compact   width  < 600 dp   -> phone
//   regular   600 <= width < 1024 dp -> tablet
//   expanded  width >= 1024 dp  -> desktop
// orientation is portrait when height is greater than width, else landscape.
// inputType is live: touch, pointer or both. Attaching a keyboard or mouse to a
// touch device flips it to pointer-style on that output; detaching flips back.
// safeAreas are the top, bottom, left and right insets in dp.
// surface is derived from sizeClass (phone / tablet / desktop) unless the
// environment override forces one named form factor.
//
// TAOS_FORM_FACTOR=phone-portrait|phone-landscape|desktop overrides every
// property for tests and screenshots.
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
    // The one way a shell program makes one: sized from the screen and following its geometry.
    // Qt screen geometry is already in dp, so it is never divided by the pixel ratio again.
    // With no screen it reports a 1920x1080 desktop. The caller's parent must outlive the QML engine.
    static FormFactor *forScreen(QScreen *screen, QObject *parent);

    // The output's logical size in dp; recomputes sizeClass, orientation, surface.
    void setSize(const QSize &logicalSizeDp);
    QSize size() const { return m_size; }
    qreal devicePixelRatio() const { return m_devicePixelRatio; }
    // Live input devices on this output; recomputes inputType.
    void setInputs(InputFlags inputs);
    InputFlags inputs() const { return m_inputs; }
    // Top, bottom, left, right insets in dp. These are the output's own; a remote
    // override reports its insets instead until it is reverted.
    void setSafeAreas(const QMarginsF &areas);
    QMarginsF safeAreasMargins() const { return m_shownAreas; }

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
    // The flag one device type counts as; a touchpad is a pointer, not touch.
    static InputFlags inputFlagsFor(QInputDevice::DeviceType type);

    // Override of this one output by an external engine (the iPhone mirror stream)
    // while a remote device is attached: size class, orientation, safe areas (the
    // iOS insets) and input type. `callerId` is a non-empty owner name that the
    // host process has already authenticated; this class does not authenticate it.
    // While an override is set, only that owner may change or revert it. The host
    // must call revertRemoteOverride on detach or engine exit. TAOS_FORM_FACTOR
    // takes precedence over a remote override.
    bool setRemoteOverride(const QString &callerId, const QString &sizeClass,
                           const QString &orientation, const QMarginsF &safeAreas,
                           const QString &inputType);
    bool revertRemoteOverride(const QString &callerId);
    bool hasRemoteOverride() const { return !m_remoteOwner.isEmpty(); }
    QString remoteOverrideOwner() const { return m_remoteOwner; }

signals:
    void changed();

private:
    static const char *kCompact, *kRegular, *kExpanded;
    static const char *kTouch, *kPointer, *kBoth;
    static const char *kPortrait, *kLandscape;
    static const char *kPhone, *kTablet, *kDesktop;
    void recompute();
    QString sizeClassForWidth(int widthDp) const;
    QString surfaceForSizeClass(const QString &sizeClass) const;

    QSize m_size;
    qreal m_devicePixelRatio;
    InputFlags m_inputs;
    QMarginsF m_areas, m_shownAreas;   // the output's own insets, and the ones reported
    QString m_sizeClass, m_inputType, m_orientation, m_surface;
    QString m_remoteOwner;   // empty when there is no remote override
    QString m_remoteSizeClass, m_remoteOrientation, m_remoteInputType;
    QMarginsF m_remoteAreas;
    static QString m_override;
    static QSet<FormFactor *> m_instances;
};

Q_DECLARE_OPERATORS_FOR_FLAGS(FormFactor::InputFlags)
