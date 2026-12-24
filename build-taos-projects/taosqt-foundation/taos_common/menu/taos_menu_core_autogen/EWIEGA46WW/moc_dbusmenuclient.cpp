/****************************************************************************
** Meta object code from reading C++ file 'dbusmenuclient.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../../../native/shell/common/menu/dbusmenuclient.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'dbusmenuclient.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN14DBusMenuClientE_t {};
} // unnamed namespace

template <> constexpr inline auto DBusMenuClient::qt_create_metaobjectdata<qt_meta_tag_ZN14DBusMenuClientE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "DBusMenuClient",
        "layoutUpdated",
        "",
        "revision",
        "parent",
        "itemsPropertiesUpdated",
        "modelChanged",
        "aboutToShowFinished",
        "parentId",
        "needUpdate",
        "staleLayoutReady",
        "refreshCoalesced",
        "onGetLayoutReply",
        "QDBusPendingCall",
        "pc",
        "onGroupPropsReply",
        "onAboutToShowReply",
        "onEventReply",
        "QDBusPendingCallWatcher*",
        "w",
        "onLayoutUpdatedMsg",
        "QDBusMessage",
        "m",
        "onItemsPropsMsg",
        "coalesceTimeout"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'layoutUpdated'
        QtMocHelpers::SignalData<void(uint, int)>(1, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::UInt, 3 }, { QMetaType::Int, 4 },
        }}),
        // Signal 'itemsPropertiesUpdated'
        QtMocHelpers::SignalData<void()>(5, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'modelChanged'
        QtMocHelpers::SignalData<void()>(6, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'aboutToShowFinished'
        QtMocHelpers::SignalData<void(int, bool)>(7, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::Int, 8 }, { QMetaType::Bool, 9 },
        }}),
        // Signal 'staleLayoutReady'
        QtMocHelpers::SignalData<void(int)>(10, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::Int, 8 },
        }}),
        // Signal 'refreshCoalesced'
        QtMocHelpers::SignalData<void()>(11, 2, QMC::AccessPublic, QMetaType::Void),
        // Slot 'onGetLayoutReply'
        QtMocHelpers::SlotData<void(const QDBusPendingCall &, int)>(12, 2, QMC::AccessPrivate, QMetaType::Void, {{
            { 0x80000000 | 13, 14 }, { QMetaType::Int, 8 },
        }}),
        // Slot 'onGroupPropsReply'
        QtMocHelpers::SlotData<void(const QDBusPendingCall &)>(15, 2, QMC::AccessPrivate, QMetaType::Void, {{
            { 0x80000000 | 13, 14 },
        }}),
        // Slot 'onAboutToShowReply'
        QtMocHelpers::SlotData<void(const QDBusPendingCall &, int)>(16, 2, QMC::AccessPrivate, QMetaType::Void, {{
            { 0x80000000 | 13, 14 }, { QMetaType::Int, 8 },
        }}),
        // Slot 'onEventReply'
        QtMocHelpers::SlotData<void(QDBusPendingCallWatcher *)>(17, 2, QMC::AccessPrivate, QMetaType::Void, {{
            { 0x80000000 | 18, 19 },
        }}),
        // Slot 'onLayoutUpdatedMsg'
        QtMocHelpers::SlotData<void(const QDBusMessage &)>(20, 2, QMC::AccessPrivate, QMetaType::Void, {{
            { 0x80000000 | 21, 22 },
        }}),
        // Slot 'onItemsPropsMsg'
        QtMocHelpers::SlotData<void(const QDBusMessage &)>(23, 2, QMC::AccessPrivate, QMetaType::Void, {{
            { 0x80000000 | 21, 22 },
        }}),
        // Slot 'coalesceTimeout'
        QtMocHelpers::SlotData<void()>(24, 2, QMC::AccessPrivate, QMetaType::Void),
    };
    QtMocHelpers::UintData qt_properties {
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<DBusMenuClient, qt_meta_tag_ZN14DBusMenuClientE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject DBusMenuClient::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN14DBusMenuClientE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN14DBusMenuClientE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN14DBusMenuClientE_t>.metaTypes,
    nullptr
} };

void DBusMenuClient::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<DBusMenuClient *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->layoutUpdated((*reinterpret_cast<std::add_pointer_t<uint>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<int>>(_a[2]))); break;
        case 1: _t->itemsPropertiesUpdated(); break;
        case 2: _t->modelChanged(); break;
        case 3: _t->aboutToShowFinished((*reinterpret_cast<std::add_pointer_t<int>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<bool>>(_a[2]))); break;
        case 4: _t->staleLayoutReady((*reinterpret_cast<std::add_pointer_t<int>>(_a[1]))); break;
        case 5: _t->refreshCoalesced(); break;
        case 6: _t->onGetLayoutReply((*reinterpret_cast<std::add_pointer_t<QDBusPendingCall>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<int>>(_a[2]))); break;
        case 7: _t->onGroupPropsReply((*reinterpret_cast<std::add_pointer_t<QDBusPendingCall>>(_a[1]))); break;
        case 8: _t->onAboutToShowReply((*reinterpret_cast<std::add_pointer_t<QDBusPendingCall>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<int>>(_a[2]))); break;
        case 9: _t->onEventReply((*reinterpret_cast<std::add_pointer_t<QDBusPendingCallWatcher*>>(_a[1]))); break;
        case 10: _t->onLayoutUpdatedMsg((*reinterpret_cast<std::add_pointer_t<QDBusMessage>>(_a[1]))); break;
        case 11: _t->onItemsPropsMsg((*reinterpret_cast<std::add_pointer_t<QDBusMessage>>(_a[1]))); break;
        case 12: _t->coalesceTimeout(); break;
        default: ;
        }
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        switch (_id) {
        default: *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType(); break;
        case 9:
            switch (*reinterpret_cast<int*>(_a[1])) {
            default: *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType(); break;
            case 0:
                *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType::fromType< QDBusPendingCallWatcher* >(); break;
            }
            break;
        case 10:
            switch (*reinterpret_cast<int*>(_a[1])) {
            default: *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType(); break;
            case 0:
                *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType::fromType< QDBusMessage >(); break;
            }
            break;
        case 11:
            switch (*reinterpret_cast<int*>(_a[1])) {
            default: *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType(); break;
            case 0:
                *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType::fromType< QDBusMessage >(); break;
            }
            break;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (DBusMenuClient::*)(uint , int )>(_a, &DBusMenuClient::layoutUpdated, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (DBusMenuClient::*)()>(_a, &DBusMenuClient::itemsPropertiesUpdated, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (DBusMenuClient::*)()>(_a, &DBusMenuClient::modelChanged, 2))
            return;
        if (QtMocHelpers::indexOfMethod<void (DBusMenuClient::*)(int , bool )>(_a, &DBusMenuClient::aboutToShowFinished, 3))
            return;
        if (QtMocHelpers::indexOfMethod<void (DBusMenuClient::*)(int )>(_a, &DBusMenuClient::staleLayoutReady, 4))
            return;
        if (QtMocHelpers::indexOfMethod<void (DBusMenuClient::*)()>(_a, &DBusMenuClient::refreshCoalesced, 5))
            return;
    }
}

const QMetaObject *DBusMenuClient::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *DBusMenuClient::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN14DBusMenuClientE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int DBusMenuClient::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QObject::qt_metacall(_c, _id, _a);
    if (_id < 0)
        return _id;
    if (_c == QMetaObject::InvokeMetaMethod) {
        if (_id < 13)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 13;
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        if (_id < 13)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 13;
    }
    return _id;
}

// SIGNAL 0
void DBusMenuClient::layoutUpdated(uint _t1, int _t2)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 0, nullptr, _t1, _t2);
}

// SIGNAL 1
void DBusMenuClient::itemsPropertiesUpdated()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void DBusMenuClient::modelChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}

// SIGNAL 3
void DBusMenuClient::aboutToShowFinished(int _t1, bool _t2)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 3, nullptr, _t1, _t2);
}

// SIGNAL 4
void DBusMenuClient::staleLayoutReady(int _t1)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 4, nullptr, _t1);
}

// SIGNAL 5
void DBusMenuClient::refreshCoalesced()
{
    QMetaObject::activate(this, &staticMetaObject, 5, nullptr);
}
QT_WARNING_POP
