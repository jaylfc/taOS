// SPDX-License-Identifier: AGPL-3.0-or-later
#include "formfactor.h"

#include <QCoreApplication>
#include <QGuiApplication>
#include <QInputDevice>
#include <cmath>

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
    if (m_remoteOverrideActive) return;  // the remote engine owns the insets
    if (m_areas == areas) return;
    m_areas = areas;
    emit changed();
}

bool FormFactor::setRemoteOverride(const QString &callerId, const QString &sizeClass,
                                   const QString &orientation, const QMarginsF &safeAreas,
                                   const QString &inputType) {
    if (m_remoteOverrideActive && m_remoteOverrideOwner != callerId) return false;  // not the owner
    m_remoteOverrideActive = true;
    m_remoteOverrideOwner = callerId;
    m_remoteSizeClass = sizeClass;
    m_remoteOrientation = orientation;
    m_remoteInputType = inputType;
    m_remoteSafeAreas = safeAreas;
    recompute();
    emit changed();
    return true;
}

bool FormFactor::revertRemoteOverride(const QString &callerId) {
    if (!m_remoteOverrideActive) return false;
    if (m_remoteOverrideOwner != callerId) return false;  // not the owner
    m_remoteOverrideActive = false;
    m_remoteOverrideOwner.clear();
    recompute();
    emit changed();
    return true;
}

QVariantList FormFactor::safeAreas() const {
    return {m_areas.top(), m_areas.bottom(), m_areas.left(), m_areas.right()};
}

void FormFactor::setOverride(const QString &name) {
    if (m_override == name) return;
    m_override = name;
    for (FormFactor *f : m_instances) f->recompute();
}

FormFactor::InputFlags FormFactor::inputsFromDevices() {
    InputFlags flags = NoInput;
    for (QInputDevice *dev : QGuiApplication::inputDevices()) {
        switch (dev->deviceType()) {
        case QInputDevice::DeviceType::TouchScreen:
        case QInputDevice::DeviceType::TouchPad:
            flags |= Touch;
            break;
        case QInputDevice::DeviceType::Mouse:
        case QInputDevice::DeviceType::Keyboard:
            flags |= Pointer;
            break;
        default:
            break;
        }
    }
    return flags;
}

void FormFactor::recompute() {
    QString nextSizeClass, nextInputType, nextOrientation, nextSurface;
    QMarginsF nextAreas = m_areas;

    if (m_override == QLatin1String("phone-portrait")) {
        nextSizeClass = QLatin1String(kCompact);
        nextInputType = QLatin1String(kTouch);
        nextOrientation = QLatin1String(kPortrait);
        nextSurface = QLatin1String(kPhone);
        nextAreas = QMarginsF(0, 0, 0, 0);
    } else if (m_override == QLatin1String("phone-landscape")) {
        nextSizeClass = QLatin1String(kCompact);
        nextInputType = QLatin1String(kTouch);
        nextOrientation = QLatin1String(kLandscape);
        nextSurface = QLatin1String(kPhone);
        nextAreas = QMarginsF(0, 0, 0, 0);
    } else if (m_override == QLatin1String("desktop")) {
        nextSizeClass = QLatin1String(kExpanded);
        nextInputType = QLatin1String(kPointer);
        nextOrientation = QLatin1String(kLandscape);
        nextSurface = QLatin1String(kDesktop);
        nextAreas = QMarginsF(0, 0, 0, 0);
    } else if (m_remoteOverrideActive) {
        nextSizeClass = m_remoteSizeClass;
        nextInputType = m_remoteInputType;
        nextOrientation = m_remoteOrientation;
        nextSurface = surfaceForSizeClass(nextSizeClass);
        nextAreas = m_remoteSafeAreas;
    } else {
        nextSizeClass = sizeClassForWidth(m_size.width());
        if (m_inputs & Touch && m_inputs & Pointer) nextInputType = QLatin1String(kBoth);
        else if (m_inputs & Touch) nextInputType = QLatin1String(kTouch);
        else if (m_inputs & Pointer) nextInputType = QLatin1String(kPointer);
        else nextInputType = QLatin1String(kPointer);
        nextOrientation = m_size.height() > m_size.width() ? QLatin1String(kPortrait) : QLatin1String(kLandscape);
        nextSurface = surfaceForSizeClass(nextSizeClass);
    }

    bool changed = false;
    if (m_sizeClass != nextSizeClass) { m_sizeClass = nextSizeClass; changed = true; }
    if (m_inputType != nextInputType) { m_inputType = nextInputType; changed = true; }
    if (m_orientation != nextOrientation) { m_orientation = nextOrientation; changed = true; }
    if (m_surface != nextSurface) { m_surface = nextSurface; changed = true; }
    if (m_areas != nextAreas) { m_areas = nextAreas; changed = true; }
    if (changed) emit changed();
}

QString FormFactor::sizeClassForWidth(int widthDp) const {
    if (widthDp < 600) return QLatin1String(kCompact);
    if (widthDp < 1024) return QLatin1String(kRegular);
    return QLatin1String(kExpanded);
}

QString FormFactor::surfaceForSizeClass(const QString &sizeClass) const {
    if (sizeClass == QLatin1String(kCompact)) return QLatin1String(kPhone);
    if (sizeClass == QLatin1String(kRegular)) return QLatin1String(kTablet);
    return QLatin1String(kDesktop);
}

#include "formfactor.moc"
