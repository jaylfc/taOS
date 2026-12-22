// SPDX-License-Identifier: AGPL-3.0-or-later
#include "formfactor.h"

#include <QCoreApplication>
#include <QGuiApplication>
#include <QInputDevice>
#include <QScreen>
#include <QWindow>

const char *FormFactor::kCompact = "compact";
const char *FormFactor::kRegular = "regular";
const char *FormFactor::kExpanded = "expanded";
const char *FormFactor::kTouch = "touch";
const char *FormFactor::kPointer = "pointer";
const char *FormFactor::kBoth = "both";
const char *FormFactor::kPortrait = "portrait";
const char *FormFactor::kLandscape = "landscape";
const char *FormFactor::kPhone = "phone";
const char *FormFactor::kTablet = "tablet";
const char *FormFactor::kDesktop = "desktop";
QString FormFactor::m_override;
QSet<FormFactor *> FormFactor::m_instances;

FormFactor::FormFactor(const QSize &logicalSizeDp, qreal devicePixelRatio, InputFlags inputs,
                       QObject *parent)
    : QObject(parent), m_size(logicalSizeDp), m_devicePixelRatio(devicePixelRatio), m_inputs(inputs) {
    // TAOS_FORM_FACTOR is read once, at the first instantiation (start-up); it
    // overrides every property for tests and screenshots until it is cleared.
    if (m_override.isEmpty()) {
        const QString env = qEnvironmentVariable("TAOS_FORM_FACTOR");
        if (!env.isEmpty()) m_override = env;
    }
    m_instances.insert(this);
    recompute();
}

FormFactor::~FormFactor() {
    m_instances.remove(this);
}

FormFactor *FormFactor::forWindow(QWindow *window, QObject *parent) {
    auto *ff = new FormFactor(QSize(1920, 1080), 1.0, inputsFromDevices(), parent);
    if (!window) return ff;
    connect(window, &QWindow::screenChanged, ff, &FormFactor::followScreen);
    ff->followScreen(window->screen());
    return ff;
}

void FormFactor::followScreen(QScreen *screen) {
    disconnect(m_screenConn);
    if (!screen) return;   // between screens: keep what was true until the window has one again
    auto read = [this, screen] {
        // With no output connected Qt puts windows on a 0x0 stand-in: no screen, not a small one. Keep listening.
        if (screen->geometry().isEmpty()) return;
        m_devicePixelRatio = screen->devicePixelRatio();
        setSize(screen->geometry().size());
        setInputs(inputsFromDevices());   // docking a phone usually brings a keyboard or mouse too
    };
    m_screenConn = connect(screen, &QScreen::geometryChanged, this, read);
    read();
}

void FormFactor::setSize(const QSize &logicalSizeDp) {
    if (m_size == logicalSizeDp && m_override.isEmpty()) return;
    m_size = logicalSizeDp;
    recompute();
}

void FormFactor::setInputs(InputFlags inputs) {
    if (m_inputs == inputs && m_override.isEmpty()) return;
    m_inputs = inputs;
    recompute();
}

void FormFactor::setSafeAreas(const QMarginsF &areas) {
    if (m_areas == areas) return;
    m_areas = areas;
    emit changed();
}

QVariantList FormFactor::safeAreas() const {
    return {m_areas.top(), m_areas.bottom(), m_areas.left(), m_areas.right()};
}

void FormFactor::setOverride(const QString &name) {
    if (m_override == name) return;
    m_override = name;
    for (FormFactor *f : m_instances) f->recompute();
}

FormFactor::InputFlags FormFactor::inputFlagsFor(QInputDevice::DeviceType type) {
    switch (type) {
    case QInputDevice::DeviceType::TouchScreen:
        return Touch;
    case QInputDevice::DeviceType::TouchPad:   // moves a pointer: a laptop is not a touch device
    case QInputDevice::DeviceType::Mouse:
    case QInputDevice::DeviceType::Keyboard:
        return Pointer;
    default:
        return NoInput;
    }
}

FormFactor::InputFlags FormFactor::inputsFromDevices() {
    return inputsFrom(QInputDevice::devices());
}

FormFactor::InputFlags FormFactor::inputsFrom(const QList<const QInputDevice *> &devices) {
    InputFlags flags = NoInput;
    for (const QInputDevice *dev : devices)
        if (dev->name() != QLatin1String("core pointer") && dev->name() != QLatin1String("core keyboard"))
            flags |= inputFlagsFor(dev->type());
    return flags;
}

void FormFactor::recompute() {
    // An override only stands in for the output; what is derived from it is the same code as for a real one.
    QSize size = m_size;
    InputFlags inputs = m_inputs;
    if (m_override == QLatin1String("phone-portrait")) { size = QSize(412, 915); inputs = Touch; }
    else if (m_override == QLatin1String("phone-landscape")) { size = QSize(915, 412); inputs = Touch; }
    else if (m_override == QLatin1String("desktop")) { size = QSize(1920, 1080); inputs = Pointer; }

    const QString nextSizeClass = sizeClassForWidth(size.width());
    const QString nextInputType = QLatin1String(!(inputs & Touch) ? kPointer : inputs & Pointer ? kBoth : kTouch);
    const QString nextOrientation = QLatin1String(size.height() > size.width() ? kPortrait : kLandscape);
    const QString nextSurface = surfaceForSize(size, inputs & Touch);

    bool anythingChanged = false;
    if (m_sizeClass != nextSizeClass) { m_sizeClass = nextSizeClass; anythingChanged = true; }
    if (m_inputType != nextInputType) { m_inputType = nextInputType; anythingChanged = true; }
    if (m_orientation != nextOrientation) { m_orientation = nextOrientation; anythingChanged = true; }
    if (m_surface != nextSurface) { m_surface = nextSurface; anythingChanged = true; }
    if (anythingChanged) emit changed();
}

QString FormFactor::sizeClassForWidth(int widthDp) {
    if (widthDp < 600) return QLatin1String(kCompact);
    if (widthDp < 1024) return QLatin1String(kRegular);
    return QLatin1String(kExpanded);
}

QString FormFactor::surfaceForSize(const QSize &dp, bool touch) {
    const int shorter = qMin(dp.width(), dp.height());
    if (!touch || shorter >= 1024) return QLatin1String(kDesktop);
    return QLatin1String(shorter < 600 ? kPhone : kTablet);
}
