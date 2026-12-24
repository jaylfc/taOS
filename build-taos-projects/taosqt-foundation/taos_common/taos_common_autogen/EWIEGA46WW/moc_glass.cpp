/****************************************************************************
** Meta object code from reading C++ file 'glass.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../../native/shell/common/glass.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'glass.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN5StyleE_t {};
} // unnamed namespace

template <> constexpr inline auto Style::qt_create_metaobjectdata<qt_meta_tag_ZN5StyleE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Style",
        "changed",
        "",
        "space",
        "base",
        "radius",
        "ground",
        "QColor",
        "text",
        "textSecondary",
        "textTertiary",
        "stroke",
        "accent",
        "danger",
        "warning",
        "glassTint",
        "glassVeil",
        "glassStroke",
        "glassHighlight",
        "scrim",
        "blurRadius",
        "dark",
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
        "reduceMotion",
        "windowButtons",
        "radiusScale",
        "borderWidth",
        "shadowStrength",
        "fontStack",
        "dockMode",
        "dockEdge",
        "taskbarHeight",
        "launcherPlace",
        "dockSurface",
        "attention",
        "accentDim",
        "fontDisplayStack",
        "fontDataStack",
        "upperTitles",
        "titleTracking",
        "scanlines",
        "bevelLight",
        "bevelDark",
        "fontSize",
        "spacingFactor"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'changed'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'space'
        QtMocHelpers::MethodData<qreal(qreal) const>(3, 2, QMC::AccessPublic, QMetaType::QReal, {{
            { QMetaType::QReal, 4 },
        }}),
        // Method 'radius'
        QtMocHelpers::MethodData<qreal(qreal) const>(5, 2, QMC::AccessPublic, QMetaType::QReal, {{
            { QMetaType::QReal, 4 },
        }}),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'ground'
        QtMocHelpers::PropertyData<QColor>(6, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'text'
        QtMocHelpers::PropertyData<QColor>(8, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'textSecondary'
        QtMocHelpers::PropertyData<QColor>(9, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'textTertiary'
        QtMocHelpers::PropertyData<QColor>(10, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'stroke'
        QtMocHelpers::PropertyData<QColor>(11, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'accent'
        QtMocHelpers::PropertyData<QColor>(12, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'danger'
        QtMocHelpers::PropertyData<QColor>(13, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'warning'
        QtMocHelpers::PropertyData<QColor>(14, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'glassTint'
        QtMocHelpers::PropertyData<QColor>(15, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'glassVeil'
        QtMocHelpers::PropertyData<QColor>(16, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'glassStroke'
        QtMocHelpers::PropertyData<QColor>(17, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'glassHighlight'
        QtMocHelpers::PropertyData<QColor>(18, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'scrim'
        QtMocHelpers::PropertyData<QColor>(19, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'blurRadius'
        QtMocHelpers::PropertyData<qreal>(20, QMetaType::QReal, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'dark'
        QtMocHelpers::PropertyData<bool>(21, QMetaType::Bool, QMC::DefaultPropertyFlags, 0),
        // property 'surface'
        QtMocHelpers::PropertyData<QColor>(22, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'raised'
        QtMocHelpers::PropertyData<QColor>(23, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'hairline'
        QtMocHelpers::PropertyData<QColor>(24, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'accentText'
        QtMocHelpers::PropertyData<QColor>(25, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'ok'
        QtMocHelpers::PropertyData<QColor>(26, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'series1'
        QtMocHelpers::PropertyData<QColor>(27, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'series2'
        QtMocHelpers::PropertyData<QColor>(28, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'selection'
        QtMocHelpers::PropertyData<QColor>(29, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'focusRing'
        QtMocHelpers::PropertyData<QColor>(30, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'live'
        QtMocHelpers::PropertyData<QColor>(31, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'track'
        QtMocHelpers::PropertyData<QColor>(32, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'scrollbar'
        QtMocHelpers::PropertyData<QColor>(33, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'reduceMotion'
        QtMocHelpers::PropertyData<bool>(34, QMetaType::Bool, QMC::DefaultPropertyFlags, 0),
        // property 'windowButtons'
        QtMocHelpers::PropertyData<QString>(35, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'radiusScale'
        QtMocHelpers::PropertyData<qreal>(36, QMetaType::QReal, QMC::DefaultPropertyFlags, 0),
        // property 'borderWidth'
        QtMocHelpers::PropertyData<int>(37, QMetaType::Int, QMC::DefaultPropertyFlags, 0),
        // property 'shadowStrength'
        QtMocHelpers::PropertyData<qreal>(38, QMetaType::QReal, QMC::DefaultPropertyFlags, 0),
        // property 'fontStack'
        QtMocHelpers::PropertyData<QString>(39, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'dockMode'
        QtMocHelpers::PropertyData<QString>(40, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'dockEdge'
        QtMocHelpers::PropertyData<QString>(41, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'taskbarHeight'
        QtMocHelpers::PropertyData<int>(42, QMetaType::Int, QMC::DefaultPropertyFlags, 0),
        // property 'launcherPlace'
        QtMocHelpers::PropertyData<QString>(43, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'dockSurface'
        QtMocHelpers::PropertyData<QString>(44, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'attention'
        QtMocHelpers::PropertyData<QColor>(45, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'accentDim'
        QtMocHelpers::PropertyData<QColor>(46, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'fontDisplayStack'
        QtMocHelpers::PropertyData<QString>(47, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'fontDataStack'
        QtMocHelpers::PropertyData<QString>(48, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
        // property 'upperTitles'
        QtMocHelpers::PropertyData<bool>(49, QMetaType::Bool, QMC::DefaultPropertyFlags, 0),
        // property 'titleTracking'
        QtMocHelpers::PropertyData<qreal>(50, QMetaType::QReal, QMC::DefaultPropertyFlags, 0),
        // property 'scanlines'
        QtMocHelpers::PropertyData<bool>(51, QMetaType::Bool, QMC::DefaultPropertyFlags, 0),
        // property 'bevelLight'
        QtMocHelpers::PropertyData<QColor>(52, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'bevelDark'
        QtMocHelpers::PropertyData<QColor>(53, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'fontSize'
        QtMocHelpers::PropertyData<int>(54, QMetaType::Int, QMC::DefaultPropertyFlags, 0),
        // property 'spacingFactor'
        QtMocHelpers::PropertyData<qreal>(55, QMetaType::QReal, QMC::DefaultPropertyFlags, 0),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<Style, qt_meta_tag_ZN5StyleE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Style::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN5StyleE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN5StyleE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN5StyleE_t>.metaTypes,
    nullptr
} };

void Style::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<Style *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->changed(); break;
        case 1: { qreal _r = _t->space((*reinterpret_cast<std::add_pointer_t<qreal>>(_a[1])));
            if (_a[0]) *reinterpret_cast<qreal*>(_a[0]) = std::move(_r); }  break;
        case 2: { qreal _r = _t->radius((*reinterpret_cast<std::add_pointer_t<qreal>>(_a[1])));
            if (_a[0]) *reinterpret_cast<qreal*>(_a[0]) = std::move(_r); }  break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (Style::*)()>(_a, &Style::changed, 0))
            return;
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<QColor*>(_v) = _t->ground(); break;
        case 1: *reinterpret_cast<QColor*>(_v) = _t->text(); break;
        case 2: *reinterpret_cast<QColor*>(_v) = _t->textSecondary(); break;
        case 3: *reinterpret_cast<QColor*>(_v) = _t->textTertiary(); break;
        case 4: *reinterpret_cast<QColor*>(_v) = _t->stroke(); break;
        case 5: *reinterpret_cast<QColor*>(_v) = _t->accent(); break;
        case 6: *reinterpret_cast<QColor*>(_v) = _t->danger(); break;
        case 7: *reinterpret_cast<QColor*>(_v) = _t->warning(); break;
        case 8: *reinterpret_cast<QColor*>(_v) = _t->glassTint(); break;
        case 9: *reinterpret_cast<QColor*>(_v) = _t->glassVeil(); break;
        case 10: *reinterpret_cast<QColor*>(_v) = _t->glassStroke(); break;
        case 11: *reinterpret_cast<QColor*>(_v) = _t->glassHighlight(); break;
        case 12: *reinterpret_cast<QColor*>(_v) = _t->scrim(); break;
        case 13: *reinterpret_cast<qreal*>(_v) = _t->blurRadius(); break;
        case 14: *reinterpret_cast<bool*>(_v) = _t->dark(); break;
        case 15: *reinterpret_cast<QColor*>(_v) = _t->surface(); break;
        case 16: *reinterpret_cast<QColor*>(_v) = _t->raised(); break;
        case 17: *reinterpret_cast<QColor*>(_v) = _t->hairline(); break;
        case 18: *reinterpret_cast<QColor*>(_v) = _t->accentText(); break;
        case 19: *reinterpret_cast<QColor*>(_v) = _t->ok(); break;
        case 20: *reinterpret_cast<QColor*>(_v) = _t->series1(); break;
        case 21: *reinterpret_cast<QColor*>(_v) = _t->series2(); break;
        case 22: *reinterpret_cast<QColor*>(_v) = _t->selection(); break;
        case 23: *reinterpret_cast<QColor*>(_v) = _t->focusRing(); break;
        case 24: *reinterpret_cast<QColor*>(_v) = _t->live(); break;
        case 25: *reinterpret_cast<QColor*>(_v) = _t->track(); break;
        case 26: *reinterpret_cast<QColor*>(_v) = _t->scrollbar(); break;
        case 27: *reinterpret_cast<bool*>(_v) = _t->reduceMotion(); break;
        case 28: *reinterpret_cast<QString*>(_v) = _t->windowButtons(); break;
        case 29: *reinterpret_cast<qreal*>(_v) = _t->radiusScale(); break;
        case 30: *reinterpret_cast<int*>(_v) = _t->borderWidth(); break;
        case 31: *reinterpret_cast<qreal*>(_v) = _t->shadowStrength(); break;
        case 32: *reinterpret_cast<QString*>(_v) = _t->fontStack(); break;
        case 33: *reinterpret_cast<QString*>(_v) = _t->dockMode(); break;
        case 34: *reinterpret_cast<QString*>(_v) = _t->dockEdge(); break;
        case 35: *reinterpret_cast<int*>(_v) = _t->taskbarHeight(); break;
        case 36: *reinterpret_cast<QString*>(_v) = _t->launcherPlace(); break;
        case 37: *reinterpret_cast<QString*>(_v) = _t->dockSurface(); break;
        case 38: *reinterpret_cast<QColor*>(_v) = _t->attention(); break;
        case 39: *reinterpret_cast<QColor*>(_v) = _t->accentDim(); break;
        case 40: *reinterpret_cast<QString*>(_v) = _t->fontDisplayStack(); break;
        case 41: *reinterpret_cast<QString*>(_v) = _t->fontDataStack(); break;
        case 42: *reinterpret_cast<bool*>(_v) = _t->upperTitles(); break;
        case 43: *reinterpret_cast<qreal*>(_v) = _t->titleTracking(); break;
        case 44: *reinterpret_cast<bool*>(_v) = _t->scanlines(); break;
        case 45: *reinterpret_cast<QColor*>(_v) = _t->bevelLight(); break;
        case 46: *reinterpret_cast<QColor*>(_v) = _t->bevelDark(); break;
        case 47: *reinterpret_cast<int*>(_v) = _t->fontSize(); break;
        case 48: *reinterpret_cast<qreal*>(_v) = _t->spacingFactor(); break;
        default: break;
        }
    }
}

const QMetaObject *Style::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Style::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN5StyleE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Style::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QObject::qt_metacall(_c, _id, _a);
    if (_id < 0)
        return _id;
    if (_c == QMetaObject::InvokeMetaMethod) {
        if (_id < 3)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 3;
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        if (_id < 3)
            *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType();
        _id -= 3;
    }
    if (_c == QMetaObject::ReadProperty || _c == QMetaObject::WriteProperty
            || _c == QMetaObject::ResetProperty || _c == QMetaObject::BindableProperty
            || _c == QMetaObject::RegisterPropertyMetaType) {
        qt_static_metacall(this, _c, _id, _a);
        _id -= 49;
    }
    return _id;
}

// SIGNAL 0
void Style::changed()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}
QT_WARNING_POP
