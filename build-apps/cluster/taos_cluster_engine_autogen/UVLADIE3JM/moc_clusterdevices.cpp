/****************************************************************************
** Meta object code from reading C++ file 'clusterdevices.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../native/apps/cluster/src/clusterdevices.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'clusterdevices.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN4Taos4Apps14ClusterDevicesE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::Apps::ClusterDevices::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos4Apps14ClusterDevicesE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::Apps::ClusterDevices",
        "sessionChanged",
        "",
        "runningChanged",
        "windowActiveChanged",
        "stateChanged",
        "devicesChanged",
        "selectionChanged",
        "rightsChanged",
        "busyChanged",
        "seenWords",
        "unixSeconds",
        "nowMs",
        "device",
        "QVariantMap",
        "id",
        "rightOn",
        "right",
        "select",
        "setRight",
        "enabled",
        "refresh",
        "session",
        "Taos::Session*",
        "running",
        "windowActive",
        "loaded",
        "loading",
        "errorText",
        "errorKind",
        "count",
        "devices",
        "QVariantList",
        "groups",
        "selectedId",
        "rights",
        "rightsState",
        "rightsError",
        "busy",
        "busyRight"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'sessionChanged'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'runningChanged'
        QtMocHelpers::SignalData<void()>(3, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'windowActiveChanged'
        QtMocHelpers::SignalData<void()>(4, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'stateChanged'
        QtMocHelpers::SignalData<void()>(5, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'devicesChanged'
        QtMocHelpers::SignalData<void()>(6, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'selectionChanged'
        QtMocHelpers::SignalData<void()>(7, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'rightsChanged'
        QtMocHelpers::SignalData<void()>(8, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'busyChanged'
        QtMocHelpers::SignalData<void()>(9, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'seenWords'
        QtMocHelpers::MethodData<QString(double, double) const>(10, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::Double, 11 }, { QMetaType::Double, 12 },
        }}),
        // Method 'device'
        QtMocHelpers::MethodData<QVariantMap(const QString &) const>(13, 2, QMC::AccessPublic, 0x80000000 | 14, {{
            { QMetaType::QString, 15 },
        }}),
        // Method 'rightOn'
        QtMocHelpers::MethodData<bool(const QString &) const>(16, 2, QMC::AccessPublic, QMetaType::Bool, {{
            { QMetaType::QString, 17 },
        }}),
        // Method 'select'
        QtMocHelpers::MethodData<void(const QString &)>(18, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 15 },
        }}),
        // Method 'setRight'
        QtMocHelpers::MethodData<void(const QString &, bool)>(19, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 17 }, { QMetaType::Bool, 20 },
        }}),
        // Method 'refresh'
        QtMocHelpers::MethodData<void()>(21, 2, QMC::AccessPublic, QMetaType::Void),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'session'
        QtMocHelpers::PropertyData<Taos::Session*>(22, 0x80000000 | 23, QMC::DefaultPropertyFlags | QMC::Writable | QMC::EnumOrFlag | QMC::StdCppSet, 0),
        // property 'running'
        QtMocHelpers::PropertyData<bool>(24, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 1),
        // property 'windowActive'
        QtMocHelpers::PropertyData<bool>(25, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 2),
        // property 'loaded'
        QtMocHelpers::PropertyData<bool>(26, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'loading'
        QtMocHelpers::PropertyData<bool>(27, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'errorText'
        QtMocHelpers::PropertyData<QString>(28, QMetaType::QString, QMC::DefaultPropertyFlags, 3),
        // property 'errorKind'
        QtMocHelpers::PropertyData<QString>(29, QMetaType::QString, QMC::DefaultPropertyFlags, 3),
        // property 'count'
        QtMocHelpers::PropertyData<int>(30, QMetaType::Int, QMC::DefaultPropertyFlags, 4),
        // property 'devices'
        QtMocHelpers::PropertyData<QVariantList>(31, 0x80000000 | 32, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 4),
        // property 'groups'
        QtMocHelpers::PropertyData<QVariantList>(33, 0x80000000 | 32, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 4),
        // property 'selectedId'
        QtMocHelpers::PropertyData<QString>(34, QMetaType::QString, QMC::DefaultPropertyFlags, 5),
        // property 'rights'
        QtMocHelpers::PropertyData<QVariantList>(35, 0x80000000 | 32, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 6),
        // property 'rightsState'
        QtMocHelpers::PropertyData<QString>(36, QMetaType::QString, QMC::DefaultPropertyFlags, 6),
        // property 'rightsError'
        QtMocHelpers::PropertyData<QString>(37, QMetaType::QString, QMC::DefaultPropertyFlags, 6),
        // property 'busy'
        QtMocHelpers::PropertyData<bool>(38, QMetaType::Bool, QMC::DefaultPropertyFlags, 7),
        // property 'busyRight'
        QtMocHelpers::PropertyData<QString>(39, QMetaType::QString, QMC::DefaultPropertyFlags, 7),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<ClusterDevices, qt_meta_tag_ZN4Taos4Apps14ClusterDevicesE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::Apps::ClusterDevices::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos4Apps14ClusterDevicesE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos4Apps14ClusterDevicesE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos4Apps14ClusterDevicesE_t>.metaTypes,
    nullptr
} };

void Taos::Apps::ClusterDevices::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<ClusterDevices *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->sessionChanged(); break;
        case 1: _t->runningChanged(); break;
        case 2: _t->windowActiveChanged(); break;
        case 3: _t->stateChanged(); break;
        case 4: _t->devicesChanged(); break;
        case 5: _t->selectionChanged(); break;
        case 6: _t->rightsChanged(); break;
        case 7: _t->busyChanged(); break;
        case 8: { QString _r = _t->seenWords((*reinterpret_cast<std::add_pointer_t<double>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<double>>(_a[2])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 9: { QVariantMap _r = _t->device((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantMap*>(_a[0]) = std::move(_r); }  break;
        case 10: { bool _r = _t->rightOn((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<bool*>(_a[0]) = std::move(_r); }  break;
        case 11: _t->select((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 12: _t->setRight((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<bool>>(_a[2]))); break;
        case 13: _t->refresh(); break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (ClusterDevices::*)()>(_a, &ClusterDevices::sessionChanged, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (ClusterDevices::*)()>(_a, &ClusterDevices::runningChanged, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (ClusterDevices::*)()>(_a, &ClusterDevices::windowActiveChanged, 2))
            return;
        if (QtMocHelpers::indexOfMethod<void (ClusterDevices::*)()>(_a, &ClusterDevices::stateChanged, 3))
            return;
        if (QtMocHelpers::indexOfMethod<void (ClusterDevices::*)()>(_a, &ClusterDevices::devicesChanged, 4))
            return;
        if (QtMocHelpers::indexOfMethod<void (ClusterDevices::*)()>(_a, &ClusterDevices::selectionChanged, 5))
            return;
        if (QtMocHelpers::indexOfMethod<void (ClusterDevices::*)()>(_a, &ClusterDevices::rightsChanged, 6))
            return;
        if (QtMocHelpers::indexOfMethod<void (ClusterDevices::*)()>(_a, &ClusterDevices::busyChanged, 7))
            return;
    }
    if (_c == QMetaObject::RegisterPropertyMetaType) {
        switch (_id) {
        default: *reinterpret_cast<int*>(_a[0]) = -1; break;
        case 0:
            *reinterpret_cast<int*>(_a[0]) = qRegisterMetaType< Taos::Session* >(); break;
        }
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<Taos::Session**>(_v) = _t->session(); break;
        case 1: *reinterpret_cast<bool*>(_v) = _t->running(); break;
        case 2: *reinterpret_cast<bool*>(_v) = _t->windowActive(); break;
        case 3: *reinterpret_cast<bool*>(_v) = _t->loaded(); break;
        case 4: *reinterpret_cast<bool*>(_v) = _t->loading(); break;
        case 5: *reinterpret_cast<QString*>(_v) = _t->errorText(); break;
        case 6: *reinterpret_cast<QString*>(_v) = _t->errorKind(); break;
        case 7: *reinterpret_cast<int*>(_v) = _t->count(); break;
        case 8: *reinterpret_cast<QVariantList*>(_v) = _t->devices(); break;
        case 9: *reinterpret_cast<QVariantList*>(_v) = _t->groups(); break;
        case 10: *reinterpret_cast<QString*>(_v) = _t->selectedId(); break;
        case 11: *reinterpret_cast<QVariantList*>(_v) = _t->rights(); break;
        case 12: *reinterpret_cast<QString*>(_v) = _t->rightsState(); break;
        case 13: *reinterpret_cast<QString*>(_v) = _t->rightsError(); break;
        case 14: *reinterpret_cast<bool*>(_v) = _t->busy(); break;
        case 15: *reinterpret_cast<QString*>(_v) = _t->busyRight(); break;
        default: break;
        }
    }
    if (_c == QMetaObject::WriteProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: _t->setSession(*reinterpret_cast<Taos::Session**>(_v)); break;
        case 1: _t->setRunning(*reinterpret_cast<bool*>(_v)); break;
        case 2: _t->setWindowActive(*reinterpret_cast<bool*>(_v)); break;
        default: break;
        }
    }
}

const QMetaObject *Taos::Apps::ClusterDevices::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::Apps::ClusterDevices::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos4Apps14ClusterDevicesE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Taos::Apps::ClusterDevices::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QObject::qt_metacall(_c, _id, _a);
    if (_id < 0)
        return _id;
    if (_c == QMetaObject::InvokeMetaMethod) {
        if (_id < 14)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 14;
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        if (_id < 14)
            *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType();
        _id -= 14;
    }
    if (_c == QMetaObject::ReadProperty || _c == QMetaObject::WriteProperty
            || _c == QMetaObject::ResetProperty || _c == QMetaObject::BindableProperty
            || _c == QMetaObject::RegisterPropertyMetaType) {
        qt_static_metacall(this, _c, _id, _a);
        _id -= 16;
    }
    return _id;
}

// SIGNAL 0
void Taos::Apps::ClusterDevices::sessionChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}

// SIGNAL 1
void Taos::Apps::ClusterDevices::runningChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void Taos::Apps::ClusterDevices::windowActiveChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}

// SIGNAL 3
void Taos::Apps::ClusterDevices::stateChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 3, nullptr);
}

// SIGNAL 4
void Taos::Apps::ClusterDevices::devicesChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 4, nullptr);
}

// SIGNAL 5
void Taos::Apps::ClusterDevices::selectionChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 5, nullptr);
}

// SIGNAL 6
void Taos::Apps::ClusterDevices::rightsChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 6, nullptr);
}

// SIGNAL 7
void Taos::Apps::ClusterDevices::busyChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 7, nullptr);
}
QT_WARNING_POP
