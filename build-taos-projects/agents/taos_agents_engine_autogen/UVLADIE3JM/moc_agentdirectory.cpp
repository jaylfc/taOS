/****************************************************************************
** Meta object code from reading C++ file 'agentdirectory.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../native/apps/agents/src/agentdirectory.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'agentdirectory.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN4Taos4Apps10AgentProxyE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::Apps::AgentProxy::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos4Apps10AgentProxyE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::Apps::AgentProxy"
    };

    QtMocHelpers::UintData qt_methods {
    };
    QtMocHelpers::UintData qt_properties {
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<AgentProxy, qt_meta_tag_ZN4Taos4Apps10AgentProxyE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::Apps::AgentProxy::staticMetaObject = { {
    QMetaObject::SuperData::link<QSortFilterProxyModel::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos4Apps10AgentProxyE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos4Apps10AgentProxyE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos4Apps10AgentProxyE_t>.metaTypes,
    nullptr
} };

void Taos::Apps::AgentProxy::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<AgentProxy *>(_o);
    (void)_t;
    (void)_c;
    (void)_id;
    (void)_a;
}

const QMetaObject *Taos::Apps::AgentProxy::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::Apps::AgentProxy::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos4Apps10AgentProxyE_t>.strings))
        return static_cast<void*>(this);
    return QSortFilterProxyModel::qt_metacast(_clname);
}

int Taos::Apps::AgentProxy::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QSortFilterProxyModel::qt_metacall(_c, _id, _a);
    return _id;
}
namespace {
struct qt_meta_tag_ZN4Taos4Apps14AgentDirectoryE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::Apps::AgentDirectory::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos4Apps14AgentDirectoryE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::Apps::AgentDirectory",
        "sessionChanged",
        "",
        "runningChanged",
        "stateChanged",
        "viewChanged",
        "taosAgentChanged",
        "activityChanged",
        "actionFinished",
        "name",
        "action",
        "ok",
        "text",
        "launchFailed",
        "agent",
        "QVariantMap",
        "act",
        "isBusy",
        "busyAction",
        "actionError",
        "clearActionError",
        "refresh",
        "messageAgent",
        "openWebWizard",
        "loadActivity",
        "clearActivity",
        "progressLabel",
        "session",
        "Taos::Session*",
        "running",
        "model",
        "QAbstractItemModel*",
        "loaded",
        "loading",
        "live",
        "errorText",
        "errorKind",
        "totalCount",
        "shownCount",
        "isAdmin",
        "filterText",
        "stateFilter",
        "deviceFilter",
        "groupByDevice",
        "devices",
        "QVariantList",
        "stateCounts",
        "revision",
        "taosAgent",
        "canMessage",
        "controllerUrl",
        "activity",
        "activityState"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'sessionChanged'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'runningChanged'
        QtMocHelpers::SignalData<void()>(3, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'stateChanged'
        QtMocHelpers::SignalData<void()>(4, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'viewChanged'
        QtMocHelpers::SignalData<void()>(5, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'taosAgentChanged'
        QtMocHelpers::SignalData<void()>(6, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'activityChanged'
        QtMocHelpers::SignalData<void()>(7, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'actionFinished'
        QtMocHelpers::SignalData<void(const QString &, const QString &, bool, const QString &)>(8, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 }, { QMetaType::QString, 10 }, { QMetaType::Bool, 11 }, { QMetaType::QString, 12 },
        }}),
        // Signal 'launchFailed'
        QtMocHelpers::SignalData<void(const QString &)>(13, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 12 },
        }}),
        // Method 'agent'
        QtMocHelpers::MethodData<QVariantMap(const QString &) const>(14, 2, QMC::AccessPublic, 0x80000000 | 15, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'act'
        QtMocHelpers::MethodData<void(const QString &, const QString &)>(16, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 }, { QMetaType::QString, 10 },
        }}),
        // Method 'isBusy'
        QtMocHelpers::MethodData<bool(const QString &) const>(17, 2, QMC::AccessPublic, QMetaType::Bool, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'busyAction'
        QtMocHelpers::MethodData<QString(const QString &) const>(18, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'actionError'
        QtMocHelpers::MethodData<QString(const QString &) const>(19, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'clearActionError'
        QtMocHelpers::MethodData<void(const QString &)>(20, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'refresh'
        QtMocHelpers::MethodData<void()>(21, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'messageAgent'
        QtMocHelpers::MethodData<bool(const QString &)>(22, 2, QMC::AccessPublic, QMetaType::Bool, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'openWebWizard'
        QtMocHelpers::MethodData<bool()>(23, 2, QMC::AccessPublic, QMetaType::Bool),
        // Method 'loadActivity'
        QtMocHelpers::MethodData<void(const QString &)>(24, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'clearActivity'
        QtMocHelpers::MethodData<void()>(25, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'progressLabel'
        QtMocHelpers::MethodData<QString(const QString &)>(26, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::QString, 10 },
        }}),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'session'
        QtMocHelpers::PropertyData<Taos::Session*>(27, 0x80000000 | 28, QMC::DefaultPropertyFlags | QMC::Writable | QMC::EnumOrFlag | QMC::StdCppSet, 0),
        // property 'running'
        QtMocHelpers::PropertyData<bool>(29, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 1),
        // property 'model'
        QtMocHelpers::PropertyData<QAbstractItemModel*>(30, 0x80000000 | 31, QMC::DefaultPropertyFlags | QMC::EnumOrFlag | QMC::Constant),
        // property 'loaded'
        QtMocHelpers::PropertyData<bool>(32, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'loading'
        QtMocHelpers::PropertyData<bool>(33, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'live'
        QtMocHelpers::PropertyData<bool>(34, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'errorText'
        QtMocHelpers::PropertyData<QString>(35, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'errorKind'
        QtMocHelpers::PropertyData<QString>(36, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'totalCount'
        QtMocHelpers::PropertyData<int>(37, QMetaType::Int, QMC::DefaultPropertyFlags, 2),
        // property 'shownCount'
        QtMocHelpers::PropertyData<int>(38, QMetaType::Int, QMC::DefaultPropertyFlags, 3),
        // property 'isAdmin'
        QtMocHelpers::PropertyData<bool>(39, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'filterText'
        QtMocHelpers::PropertyData<QString>(40, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 3),
        // property 'stateFilter'
        QtMocHelpers::PropertyData<QString>(41, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 3),
        // property 'deviceFilter'
        QtMocHelpers::PropertyData<QString>(42, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 3),
        // property 'groupByDevice'
        QtMocHelpers::PropertyData<bool>(43, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 3),
        // property 'devices'
        QtMocHelpers::PropertyData<QVariantList>(44, 0x80000000 | 45, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 2),
        // property 'stateCounts'
        QtMocHelpers::PropertyData<QVariantMap>(46, 0x80000000 | 15, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 2),
        // property 'revision'
        QtMocHelpers::PropertyData<int>(47, QMetaType::Int, QMC::DefaultPropertyFlags, 2),
        // property 'taosAgent'
        QtMocHelpers::PropertyData<QVariantMap>(48, 0x80000000 | 15, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 4),
        // property 'canMessage'
        QtMocHelpers::PropertyData<bool>(49, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'controllerUrl'
        QtMocHelpers::PropertyData<QString>(50, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'activity'
        QtMocHelpers::PropertyData<QVariantList>(51, 0x80000000 | 45, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 5),
        // property 'activityState'
        QtMocHelpers::PropertyData<QString>(52, QMetaType::QString, QMC::DefaultPropertyFlags, 5),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<AgentDirectory, qt_meta_tag_ZN4Taos4Apps14AgentDirectoryE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::Apps::AgentDirectory::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos4Apps14AgentDirectoryE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos4Apps14AgentDirectoryE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos4Apps14AgentDirectoryE_t>.metaTypes,
    nullptr
} };

void Taos::Apps::AgentDirectory::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<AgentDirectory *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->sessionChanged(); break;
        case 1: _t->runningChanged(); break;
        case 2: _t->stateChanged(); break;
        case 3: _t->viewChanged(); break;
        case 4: _t->taosAgentChanged(); break;
        case 5: _t->activityChanged(); break;
        case 6: _t->actionFinished((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<bool>>(_a[3])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[4]))); break;
        case 7: _t->launchFailed((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 8: { QVariantMap _r = _t->agent((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantMap*>(_a[0]) = std::move(_r); }  break;
        case 9: _t->act((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        case 10: { bool _r = _t->isBusy((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<bool*>(_a[0]) = std::move(_r); }  break;
        case 11: { QString _r = _t->busyAction((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 12: { QString _r = _t->actionError((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 13: _t->clearActionError((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 14: _t->refresh(); break;
        case 15: { bool _r = _t->messageAgent((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<bool*>(_a[0]) = std::move(_r); }  break;
        case 16: { bool _r = _t->openWebWizard();
            if (_a[0]) *reinterpret_cast<bool*>(_a[0]) = std::move(_r); }  break;
        case 17: _t->loadActivity((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 18: _t->clearActivity(); break;
        case 19: { QString _r = _t->progressLabel((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (AgentDirectory::*)()>(_a, &AgentDirectory::sessionChanged, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (AgentDirectory::*)()>(_a, &AgentDirectory::runningChanged, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (AgentDirectory::*)()>(_a, &AgentDirectory::stateChanged, 2))
            return;
        if (QtMocHelpers::indexOfMethod<void (AgentDirectory::*)()>(_a, &AgentDirectory::viewChanged, 3))
            return;
        if (QtMocHelpers::indexOfMethod<void (AgentDirectory::*)()>(_a, &AgentDirectory::taosAgentChanged, 4))
            return;
        if (QtMocHelpers::indexOfMethod<void (AgentDirectory::*)()>(_a, &AgentDirectory::activityChanged, 5))
            return;
        if (QtMocHelpers::indexOfMethod<void (AgentDirectory::*)(const QString & , const QString & , bool , const QString & )>(_a, &AgentDirectory::actionFinished, 6))
            return;
        if (QtMocHelpers::indexOfMethod<void (AgentDirectory::*)(const QString & )>(_a, &AgentDirectory::launchFailed, 7))
            return;
    }
    if (_c == QMetaObject::RegisterPropertyMetaType) {
        switch (_id) {
        default: *reinterpret_cast<int*>(_a[0]) = -1; break;
        case 2:
            *reinterpret_cast<int*>(_a[0]) = qRegisterMetaType< QAbstractItemModel* >(); break;
        case 0:
            *reinterpret_cast<int*>(_a[0]) = qRegisterMetaType< Taos::Session* >(); break;
        }
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<Taos::Session**>(_v) = _t->session(); break;
        case 1: *reinterpret_cast<bool*>(_v) = _t->running(); break;
        case 2: *reinterpret_cast<QAbstractItemModel**>(_v) = _t->model(); break;
        case 3: *reinterpret_cast<bool*>(_v) = _t->loaded(); break;
        case 4: *reinterpret_cast<bool*>(_v) = _t->loading(); break;
        case 5: *reinterpret_cast<bool*>(_v) = _t->live(); break;
        case 6: *reinterpret_cast<QString*>(_v) = _t->errorText(); break;
        case 7: *reinterpret_cast<QString*>(_v) = _t->errorKind(); break;
        case 8: *reinterpret_cast<int*>(_v) = _t->totalCount(); break;
        case 9: *reinterpret_cast<int*>(_v) = _t->shownCount(); break;
        case 10: *reinterpret_cast<bool*>(_v) = _t->isAdmin(); break;
        case 11: *reinterpret_cast<QString*>(_v) = _t->filterText(); break;
        case 12: *reinterpret_cast<QString*>(_v) = _t->stateFilter(); break;
        case 13: *reinterpret_cast<QString*>(_v) = _t->deviceFilter(); break;
        case 14: *reinterpret_cast<bool*>(_v) = _t->groupByDevice(); break;
        case 15: *reinterpret_cast<QVariantList*>(_v) = _t->devices(); break;
        case 16: *reinterpret_cast<QVariantMap*>(_v) = _t->stateCounts(); break;
        case 17: *reinterpret_cast<int*>(_v) = _t->revision(); break;
        case 18: *reinterpret_cast<QVariantMap*>(_v) = _t->taosAgent(); break;
        case 19: *reinterpret_cast<bool*>(_v) = _t->canMessage(); break;
        case 20: *reinterpret_cast<QString*>(_v) = _t->controllerUrl(); break;
        case 21: *reinterpret_cast<QVariantList*>(_v) = _t->activity(); break;
        case 22: *reinterpret_cast<QString*>(_v) = _t->activityState(); break;
        default: break;
        }
    }
    if (_c == QMetaObject::WriteProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: _t->setSession(*reinterpret_cast<Taos::Session**>(_v)); break;
        case 1: _t->setRunning(*reinterpret_cast<bool*>(_v)); break;
        case 11: _t->setFilterText(*reinterpret_cast<QString*>(_v)); break;
        case 12: _t->setStateFilter(*reinterpret_cast<QString*>(_v)); break;
        case 13: _t->setDeviceFilter(*reinterpret_cast<QString*>(_v)); break;
        case 14: _t->setGroupByDevice(*reinterpret_cast<bool*>(_v)); break;
        default: break;
        }
    }
}

const QMetaObject *Taos::Apps::AgentDirectory::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::Apps::AgentDirectory::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos4Apps14AgentDirectoryE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Taos::Apps::AgentDirectory::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QObject::qt_metacall(_c, _id, _a);
    if (_id < 0)
        return _id;
    if (_c == QMetaObject::InvokeMetaMethod) {
        if (_id < 20)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 20;
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        if (_id < 20)
            *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType();
        _id -= 20;
    }
    if (_c == QMetaObject::ReadProperty || _c == QMetaObject::WriteProperty
            || _c == QMetaObject::ResetProperty || _c == QMetaObject::BindableProperty
            || _c == QMetaObject::RegisterPropertyMetaType) {
        qt_static_metacall(this, _c, _id, _a);
        _id -= 23;
    }
    return _id;
}

// SIGNAL 0
void Taos::Apps::AgentDirectory::sessionChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}

// SIGNAL 1
void Taos::Apps::AgentDirectory::runningChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void Taos::Apps::AgentDirectory::stateChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}

// SIGNAL 3
void Taos::Apps::AgentDirectory::viewChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 3, nullptr);
}

// SIGNAL 4
void Taos::Apps::AgentDirectory::taosAgentChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 4, nullptr);
}

// SIGNAL 5
void Taos::Apps::AgentDirectory::activityChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 5, nullptr);
}

// SIGNAL 6
void Taos::Apps::AgentDirectory::actionFinished(const QString & _t1, const QString & _t2, bool _t3, const QString & _t4)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 6, nullptr, _t1, _t2, _t3, _t4);
}

// SIGNAL 7
void Taos::Apps::AgentDirectory::launchFailed(const QString & _t1)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 7, nullptr, _t1);
}
QT_WARNING_POP
