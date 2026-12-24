/****************************************************************************
** Meta object code from reading C++ file 'theme.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../../native/shell/common/theme.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'theme.h' doesn't include <QObject>."
#elif Q_MOC_OUTPUT_REVISION != 69
#error "This file was generated using the moc from 6.12.0. It"
#error "cannot be used with the include files from this version of Qt."
#error "(The moc has changed too much.)"
#endif

#ifndef Q_CONSTINIT
#define Q_CONSTINIT
#endif

QT_WARNING_PUSH
QT_WARNING_DISABLE_DEPRECATED
QT_WARNING_DISABLE_GCC("-Wuseless-cast")
namespace {
struct qt_meta_tag_ZN5ThemeE_t {};
} // unnamed namespace

template <> constexpr inline auto Theme::qt_create_metaobjectdata<qt_meta_tag_ZN5ThemeE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Theme",
        "changed",
        "",
        "skinChanged",
        "layoutChanged",
        "radius",
        "base",
        "space",
        "id",
        "name",
        "variant",
        "dark",
        "source",
        "ground",
        "QColor",
        "barBackground",
        "stroke",
        "text",
        "textSecondary",
        "textTertiary",
        "accent",
        "warning",
        "danger",
        "hover",
        "pressed",
        "surface",
        "raised",
        "hairline",
        "accentText",
        "ok",
        "series1",
        "series2",
        "selection",
        "focusRing",
        "live",
        "track",
        "scrollbar",
        "attention",
        "accentDim",
        "glassTint",
        "glassVeil",
        "glassStroke",
        "shadow",
        "glassHighlight",
        "scrim",
        "codePaper",
        "blurRadius",
        "reduceMotion",
        "windowButtons",
        "radiusScale",
        "borderWidth",
        "shadowStrength",
        "fontStack",
        "fontSize",
        "iconStroke",
        "titleBarHeight",
        "buttonShape",
        "buttonSize",
        "buttonOrder",
        "barSurface",
        "dockSurface",
        "spacingFactor",
        "windowRadius",
        "windowGap",
        "fontDisplayStack",
        "fontDataStack",
        "upperTitles",
        "titleTracking",
        "focusBorder",
        "brackets",
        "scanlines",
        "barStyle",
        "cellShape",
        "dockZones",
        "activeTitle",
        "trayWidth",
        "wallpaperPath",
        "bevelLight",
        "bevelDark",
        "topBar",
        "barHeight",
        "barEdge",
        "clockPlace",
        "dockMode",
        "taskbarHeight",
        "dockEdge",
        "launcherPlace",
        "startLabel"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'changed'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'skinChanged'
        QtMocHelpers::SignalData<void()>(3, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'layoutChanged'
        QtMocHelpers::SignalData<void()>(4, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'radius'
        QtMocHelpers::MethodData<qreal(qreal) const>(5, 2, QMC::AccessPublic, QMetaType::QReal, {{
            { QMetaType::QReal, 6 },
        }}),
        // Method 'space'
        QtMocHelpers::MethodData<qreal(qreal) const>(7, 2, QMC::AccessPublic, QMetaType::QReal, {{
            { QMetaType::QReal, 6 },
        }}),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'id'
        QtMocHelpers::PropertyData<QString>(8, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'name'
        QtMocHelpers::PropertyData<QString>(9, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'variant'
        QtMocHelpers::PropertyData<QString>(10, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'dark'
        QtMocHelpers::PropertyData<bool>(11, QMetaType::Bool, QMC::DefaultPropertyFlags, 0),
        // property 'source'
        QtMocHelpers::PropertyData<QString>(12, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'ground'
        QtMocHelpers::PropertyData<QColor>(13, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'barBackground'
        QtMocHelpers::PropertyData<QColor>(15, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'stroke'
        QtMocHelpers::PropertyData<QColor>(16, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'text'
        QtMocHelpers::PropertyData<QColor>(17, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'textSecondary'
        QtMocHelpers::PropertyData<QColor>(18, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'textTertiary'
        QtMocHelpers::PropertyData<QColor>(19, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'accent'
        QtMocHelpers::PropertyData<QColor>(20, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'warning'
        QtMocHelpers::PropertyData<QColor>(21, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'danger'
        QtMocHelpers::PropertyData<QColor>(22, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'hover'
        QtMocHelpers::PropertyData<QColor>(23, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'pressed'
        QtMocHelpers::PropertyData<QColor>(24, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'surface'
        QtMocHelpers::PropertyData<QColor>(25, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'raised'
        QtMocHelpers::PropertyData<QColor>(26, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'hairline'
        QtMocHelpers::PropertyData<QColor>(27, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'accentText'
        QtMocHelpers::PropertyData<QColor>(28, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'ok'
        QtMocHelpers::PropertyData<QColor>(29, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'series1'
        QtMocHelpers::PropertyData<QColor>(30, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'series2'
        QtMocHelpers::PropertyData<QColor>(31, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'selection'
        QtMocHelpers::PropertyData<QColor>(32, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'focusRing'
        QtMocHelpers::PropertyData<QColor>(33, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'live'
        QtMocHelpers::PropertyData<QColor>(34, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'track'
        QtMocHelpers::PropertyData<QColor>(35, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'scrollbar'
        QtMocHelpers::PropertyData<QColor>(36, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'attention'
        QtMocHelpers::PropertyData<QColor>(37, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'accentDim'
        QtMocHelpers::PropertyData<QColor>(38, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'glassTint'
        QtMocHelpers::PropertyData<QColor>(39, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'glassVeil'
        QtMocHelpers::PropertyData<QColor>(40, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'glassStroke'
        QtMocHelpers::PropertyData<QColor>(41, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'shadow'
        QtMocHelpers::PropertyData<QColor>(42, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'glassHighlight'
        QtMocHelpers::PropertyData<QColor>(43, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'scrim'
        QtMocHelpers::PropertyData<QColor>(44, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'codePaper'
        QtMocHelpers::PropertyData<QColor>(45, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag | QMC::Constant),
        // property 'blurRadius'
        QtMocHelpers::PropertyData<qreal>(46, QMetaType::QReal, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'reduceMotion'
        QtMocHelpers::PropertyData<bool>(47, QMetaType::Bool, QMC::DefaultPropertyFlags, 0),
        // property 'windowButtons'
        QtMocHelpers::PropertyData<QString>(48, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'radiusScale'
        QtMocHelpers::PropertyData<qreal>(49, QMetaType::QReal, QMC::DefaultPropertyFlags, 1),
        // property 'borderWidth'
        QtMocHelpers::PropertyData<int>(50, QMetaType::Int, QMC::DefaultPropertyFlags, 1),
        // property 'shadowStrength'
        QtMocHelpers::PropertyData<qreal>(51, QMetaType::QReal, QMC::DefaultPropertyFlags, 1),
        // property 'fontStack'
        QtMocHelpers::PropertyData<QString>(52, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'fontSize'
        QtMocHelpers::PropertyData<int>(53, QMetaType::Int, QMC::DefaultPropertyFlags, 1),
        // property 'iconStroke'
        QtMocHelpers::PropertyData<qreal>(54, QMetaType::QReal, QMC::DefaultPropertyFlags, 1),
        // property 'titleBarHeight'
        QtMocHelpers::PropertyData<int>(55, QMetaType::Int, QMC::DefaultPropertyFlags, 1),
        // property 'buttonShape'
        QtMocHelpers::PropertyData<QString>(56, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'buttonSize'
        QtMocHelpers::PropertyData<int>(57, QMetaType::Int, QMC::DefaultPropertyFlags, 0),
        // property 'buttonOrder'
        QtMocHelpers::PropertyData<QStringList>(58, QMetaType::QStringList, QMC::DefaultPropertyFlags, 0),
        // property 'barSurface'
        QtMocHelpers::PropertyData<QString>(59, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'dockSurface'
        QtMocHelpers::PropertyData<QString>(60, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'spacingFactor'
        QtMocHelpers::PropertyData<qreal>(61, QMetaType::QReal, QMC::DefaultPropertyFlags, 1),
        // property 'windowRadius'
        QtMocHelpers::PropertyData<int>(62, QMetaType::Int, QMC::DefaultPropertyFlags, 1),
        // property 'windowGap'
        QtMocHelpers::PropertyData<int>(63, QMetaType::Int, QMC::DefaultPropertyFlags, 1),
        // property 'fontDisplayStack'
        QtMocHelpers::PropertyData<QString>(64, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'fontDataStack'
        QtMocHelpers::PropertyData<QString>(65, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'upperTitles'
        QtMocHelpers::PropertyData<bool>(66, QMetaType::Bool, QMC::DefaultPropertyFlags, 1),
        // property 'titleTracking'
        QtMocHelpers::PropertyData<qreal>(67, QMetaType::QReal, QMC::DefaultPropertyFlags, 1),
        // property 'focusBorder'
        QtMocHelpers::PropertyData<QString>(68, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'brackets'
        QtMocHelpers::PropertyData<bool>(69, QMetaType::Bool, QMC::DefaultPropertyFlags, 1),
        // property 'scanlines'
        QtMocHelpers::PropertyData<bool>(70, QMetaType::Bool, QMC::DefaultPropertyFlags, 1),
        // property 'barStyle'
        QtMocHelpers::PropertyData<QString>(71, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'cellShape'
        QtMocHelpers::PropertyData<QString>(72, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'dockZones'
        QtMocHelpers::PropertyData<QString>(73, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'activeTitle'
        QtMocHelpers::PropertyData<QString>(74, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'trayWidth'
        QtMocHelpers::PropertyData<int>(75, QMetaType::Int, QMC::DefaultPropertyFlags, 0),
        // property 'wallpaperPath'
        QtMocHelpers::PropertyData<QString>(76, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'bevelLight'
        QtMocHelpers::PropertyData<QColor>(77, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'bevelDark'
        QtMocHelpers::PropertyData<QColor>(78, 0x80000000 | 14, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'topBar'
        QtMocHelpers::PropertyData<bool>(79, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'barHeight'
        QtMocHelpers::PropertyData<int>(80, QMetaType::Int, QMC::DefaultPropertyFlags, 2),
        // property 'barEdge'
        QtMocHelpers::PropertyData<QString>(81, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'clockPlace'
        QtMocHelpers::PropertyData<QString>(82, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'dockMode'
        QtMocHelpers::PropertyData<QString>(83, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'taskbarHeight'
        QtMocHelpers::PropertyData<int>(84, QMetaType::Int, QMC::DefaultPropertyFlags, 2),
        // property 'dockEdge'
        QtMocHelpers::PropertyData<QString>(85, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'launcherPlace'
        QtMocHelpers::PropertyData<QString>(86, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'startLabel'
        QtMocHelpers::PropertyData<QString>(87, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<Theme, qt_meta_tag_ZN5ThemeE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Theme::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN5ThemeE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN5ThemeE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN5ThemeE_t>.metaTypes,
    nullptr
} };

void Theme::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<Theme *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->changed(); break;
        case 1: _t->skinChanged(); break;
        case 2: _t->layoutChanged(); break;
        case 3: { qreal _r = _t->radius((*reinterpret_cast<std::add_pointer_t<qreal>>(_a[1])));
            if (_a[0]) *reinterpret_cast<qreal*>(_a[0]) = std::move(_r); }  break;
        case 4: { qreal _r = _t->space((*reinterpret_cast<std::add_pointer_t<qreal>>(_a[1])));
            if (_a[0]) *reinterpret_cast<qreal*>(_a[0]) = std::move(_r); }  break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (Theme::*)()>(_a, &Theme::changed, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (Theme::*)()>(_a, &Theme::skinChanged, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (Theme::*)()>(_a, &Theme::layoutChanged, 2))
            return;
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<QString*>(_v) = _t->id(); break;
        case 1: *reinterpret_cast<QString*>(_v) = _t->name(); break;
        case 2: *reinterpret_cast<QString*>(_v) = _t->variant(); break;
        case 3: *reinterpret_cast<bool*>(_v) = _t->dark(); break;
        case 4: *reinterpret_cast<QString*>(_v) = _t->source(); break;
        case 5: *reinterpret_cast<QColor*>(_v) = _t->ground(); break;
        case 6: *reinterpret_cast<QColor*>(_v) = _t->barBackground(); break;
        case 7: *reinterpret_cast<QColor*>(_v) = _t->stroke(); break;
        case 8: *reinterpret_cast<QColor*>(_v) = _t->text(); break;
        case 9: *reinterpret_cast<QColor*>(_v) = _t->textSecondary(); break;
        case 10: *reinterpret_cast<QColor*>(_v) = _t->textTertiary(); break;
        case 11: *reinterpret_cast<QColor*>(_v) = _t->accent(); break;
        case 12: *reinterpret_cast<QColor*>(_v) = _t->warning(); break;
        case 13: *reinterpret_cast<QColor*>(_v) = _t->danger(); break;
        case 14: *reinterpret_cast<QColor*>(_v) = _t->hover(); break;
        case 15: *reinterpret_cast<QColor*>(_v) = _t->pressed(); break;
        case 16: *reinterpret_cast<QColor*>(_v) = _t->surface(); break;
        case 17: *reinterpret_cast<QColor*>(_v) = _t->raised(); break;
        case 18: *reinterpret_cast<QColor*>(_v) = _t->hairline(); break;
        case 19: *reinterpret_cast<QColor*>(_v) = _t->accentText(); break;
        case 20: *reinterpret_cast<QColor*>(_v) = _t->ok(); break;
        case 21: *reinterpret_cast<QColor*>(_v) = _t->series1(); break;
        case 22: *reinterpret_cast<QColor*>(_v) = _t->series2(); break;
        case 23: *reinterpret_cast<QColor*>(_v) = _t->selection(); break;
        case 24: *reinterpret_cast<QColor*>(_v) = _t->focusRing(); break;
        case 25: *reinterpret_cast<QColor*>(_v) = _t->live(); break;
        case 26: *reinterpret_cast<QColor*>(_v) = _t->track(); break;
        case 27: *reinterpret_cast<QColor*>(_v) = _t->scrollbar(); break;
        case 28: *reinterpret_cast<QColor*>(_v) = _t->attention(); break;
        case 29: *reinterpret_cast<QColor*>(_v) = _t->accentDim(); break;
        case 30: *reinterpret_cast<QColor*>(_v) = _t->glassTint(); break;
        case 31: *reinterpret_cast<QColor*>(_v) = _t->glassVeil(); break;
        case 32: *reinterpret_cast<QColor*>(_v) = _t->glassStroke(); break;
        case 33: *reinterpret_cast<QColor*>(_v) = _t->shadow(); break;
        case 34: *reinterpret_cast<QColor*>(_v) = _t->glassHighlight(); break;
        case 35: *reinterpret_cast<QColor*>(_v) = _t->scrim(); break;
        case 36: *reinterpret_cast<QColor*>(_v) = _t->codePaper(); break;
        case 37: *reinterpret_cast<qreal*>(_v) = _t->blurRadius(); break;
        case 38: *reinterpret_cast<bool*>(_v) = _t->reduceMotion(); break;
        case 39: *reinterpret_cast<QString*>(_v) = _t->windowButtons(); break;
        case 40: *reinterpret_cast<qreal*>(_v) = _t->radiusScale(); break;
        case 41: *reinterpret_cast<int*>(_v) = _t->borderWidth(); break;
        case 42: *reinterpret_cast<qreal*>(_v) = _t->shadowStrength(); break;
        case 43: *reinterpret_cast<QString*>(_v) = _t->fontStack(); break;
        case 44: *reinterpret_cast<int*>(_v) = _t->fontSize(); break;
        case 45: *reinterpret_cast<qreal*>(_v) = _t->iconStroke(); break;
        case 46: *reinterpret_cast<int*>(_v) = _t->titleBarHeight(); break;
        case 47: *reinterpret_cast<QString*>(_v) = _t->buttonShape(); break;
        case 48: *reinterpret_cast<int*>(_v) = _t->buttonSize(); break;
        case 49: *reinterpret_cast<QStringList*>(_v) = _t->buttonOrder(); break;
        case 50: *reinterpret_cast<QString*>(_v) = _t->barSurface(); break;
        case 51: *reinterpret_cast<QString*>(_v) = _t->dockSurface(); break;
        case 52: *reinterpret_cast<qreal*>(_v) = _t->spacingFactor(); break;
        case 53: *reinterpret_cast<int*>(_v) = _t->windowRadius(); break;
        case 54: *reinterpret_cast<int*>(_v) = _t->windowGap(); break;
        case 55: *reinterpret_cast<QString*>(_v) = _t->fontDisplayStack(); break;
        case 56: *reinterpret_cast<QString*>(_v) = _t->fontDataStack(); break;
        case 57: *reinterpret_cast<bool*>(_v) = _t->upperTitles(); break;
        case 58: *reinterpret_cast<qreal*>(_v) = _t->titleTracking(); break;
        case 59: *reinterpret_cast<QString*>(_v) = _t->focusBorder(); break;
        case 60: *reinterpret_cast<bool*>(_v) = _t->brackets(); break;
        case 61: *reinterpret_cast<bool*>(_v) = _t->scanlines(); break;
        case 62: *reinterpret_cast<QString*>(_v) = _t->barStyle(); break;
        case 63: *reinterpret_cast<QString*>(_v) = _t->cellShape(); break;
        case 64: *reinterpret_cast<QString*>(_v) = _t->dockZones(); break;
        case 65: *reinterpret_cast<QString*>(_v) = _t->activeTitle(); break;
        case 66: *reinterpret_cast<int*>(_v) = _t->trayWidth(); break;
        case 67: *reinterpret_cast<QString*>(_v) = _t->wallpaperPath(); break;
        case 68: *reinterpret_cast<QColor*>(_v) = _t->bevelLight(); break;
        case 69: *reinterpret_cast<QColor*>(_v) = _t->bevelDark(); break;
        case 70: *reinterpret_cast<bool*>(_v) = _t->topBar(); break;
        case 71: *reinterpret_cast<int*>(_v) = _t->barHeight(); break;
        case 72: *reinterpret_cast<QString*>(_v) = _t->barEdge(); break;
        case 73: *reinterpret_cast<QString*>(_v) = _t->clockPlace(); break;
        case 74: *reinterpret_cast<QString*>(_v) = _t->dockMode(); break;
        case 75: *reinterpret_cast<int*>(_v) = _t->taskbarHeight(); break;
        case 76: *reinterpret_cast<QString*>(_v) = _t->dockEdge(); break;
        case 77: *reinterpret_cast<QString*>(_v) = _t->launcherPlace(); break;
        case 78: *reinterpret_cast<QString*>(_v) = _t->startLabel(); break;
        default: break;
        }
    }
}

const QMetaObject *Theme::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Theme::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN5ThemeE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Theme::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QObject::qt_metacall(_c, _id, _a);
    if (_id < 0)
        return _id;
    if (_c == QMetaObject::InvokeMetaMethod) {
        if (_id < 5)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 5;
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        if (_id < 5)
            *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType();
        _id -= 5;
    }
    if (_c == QMetaObject::ReadProperty || _c == QMetaObject::WriteProperty
            || _c == QMetaObject::ResetProperty || _c == QMetaObject::BindableProperty
            || _c == QMetaObject::RegisterPropertyMetaType) {
        qt_static_metacall(this, _c, _id, _a);
        _id -= 79;
    }
    return _id;
}

// SIGNAL 0
void Theme::changed()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}

// SIGNAL 1
void Theme::skinChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void Theme::layoutChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}
QT_WARNING_POP
