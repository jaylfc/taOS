/****************************************************************************
** Meta object code from reading C++ file 'taskengine.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../native/apps/taostask/src/taskengine.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'taskengine.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN4Taos7TaskApp10TaskEngineE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::TaskApp::TaskEngine::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos7TaskApp10TaskEngineE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::TaskApp::TaskEngine",
        "runningChanged",
        "",
        "windowVisibleChanged",
        "sampleModeChanged",
        "statusChanged",
        "clockChanged",
        "dataChanged",
        "announcementChanged",
        "actionErrorChanged",
        "saveErrorChanged",
        "refresh",
        "startSample",
        "scenario",
        "loadSampleAt",
        "offsetSeconds",
        "stopSample",
        "bumpToFront",
        "jobId",
        "changeBand",
        "band",
        "cancelTask",
        "retryTask",
        "savePlacement",
        "kind",
        "id",
        "anyCard",
        "gpus",
        "ramLimitMib",
        "resetPlacement",
        "saveConfig",
        "QVariantMap",
        "cfg",
        "jobById",
        "placementEffect",
        "subjectName",
        "selectedIds",
        "formatWait",
        "createdAt",
        "formatDuration",
        "seconds",
        "clearActionError",
        "clearSaveError",
        "running",
        "windowVisible",
        "sampleMode",
        "sampleScenario",
        "sampleScenarios",
        "QVariantList",
        "bandOptions",
        "loading",
        "live",
        "reconnecting",
        "streamDown",
        "fallbackMode",
        "queueOff",
        "queueNotConfigured",
        "stale",
        "staleSince",
        "viewerIsAdmin",
        "now",
        "deviceCount",
        "activeCount",
        "waitingCount",
        "headerSummary",
        "announcement",
        "actionError",
        "actionErrorJobId",
        "saveError",
        "lanes",
        "waitingAnyCard",
        "allJobs",
        "priorities",
        "feed",
        "placements",
        "config"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'runningChanged'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'windowVisibleChanged'
        QtMocHelpers::SignalData<void()>(3, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'sampleModeChanged'
        QtMocHelpers::SignalData<void()>(4, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'statusChanged'
        QtMocHelpers::SignalData<void()>(5, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'clockChanged'
        QtMocHelpers::SignalData<void()>(6, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'dataChanged'
        QtMocHelpers::SignalData<void()>(7, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'announcementChanged'
        QtMocHelpers::SignalData<void()>(8, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'actionErrorChanged'
        QtMocHelpers::SignalData<void()>(9, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'saveErrorChanged'
        QtMocHelpers::SignalData<void()>(10, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'refresh'
        QtMocHelpers::MethodData<void()>(11, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'startSample'
        QtMocHelpers::MethodData<void(const QString &)>(12, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 13 },
        }}),
        // Method 'startSample'
        QtMocHelpers::MethodData<void()>(12, 2, QMC::AccessPublic | QMC::MethodCloned, QMetaType::Void),
        // Method 'loadSampleAt'
        QtMocHelpers::MethodData<void(const QString &, double)>(14, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 13 }, { QMetaType::Double, 15 },
        }}),
        // Method 'stopSample'
        QtMocHelpers::MethodData<void()>(16, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'bumpToFront'
        QtMocHelpers::MethodData<void(const QString &)>(17, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'changeBand'
        QtMocHelpers::MethodData<void(const QString &, int)>(19, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 }, { QMetaType::Int, 20 },
        }}),
        // Method 'cancelTask'
        QtMocHelpers::MethodData<void(const QString &)>(21, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'retryTask'
        QtMocHelpers::MethodData<void(const QString &)>(22, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'savePlacement'
        QtMocHelpers::MethodData<void(const QString &, const QString &, bool, const QStringList &, int)>(23, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 24 }, { QMetaType::QString, 25 }, { QMetaType::Bool, 26 }, { QMetaType::QStringList, 27 },
            { QMetaType::Int, 28 },
        }}),
        // Method 'resetPlacement'
        QtMocHelpers::MethodData<void(const QString &, const QString &)>(29, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 24 }, { QMetaType::QString, 25 },
        }}),
        // Method 'saveConfig'
        QtMocHelpers::MethodData<void(const QVariantMap &)>(30, 2, QMC::AccessPublic, QMetaType::Void, {{
            { 0x80000000 | 31, 32 },
        }}),
        // Method 'jobById'
        QtMocHelpers::MethodData<QVariantMap(const QString &) const>(33, 2, QMC::AccessPublic, 0x80000000 | 31, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'placementEffect'
        QtMocHelpers::MethodData<QString(const QString &, bool, const QStringList &) const>(34, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::QString, 35 }, { QMetaType::Bool, 26 }, { QMetaType::QStringList, 36 },
        }}),
        // Method 'formatWait'
        QtMocHelpers::MethodData<QString(double) const>(37, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::Double, 38 },
        }}),
        // Method 'formatDuration'
        QtMocHelpers::MethodData<QString(double) const>(39, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::Double, 40 },
        }}),
        // Method 'clearActionError'
        QtMocHelpers::MethodData<void()>(41, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'clearSaveError'
        QtMocHelpers::MethodData<void()>(42, 2, QMC::AccessPublic, QMetaType::Void),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'running'
        QtMocHelpers::PropertyData<bool>(43, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 0),
        // property 'windowVisible'
        QtMocHelpers::PropertyData<bool>(44, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 1),
        // property 'sampleMode'
        QtMocHelpers::PropertyData<bool>(45, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'sampleScenario'
        QtMocHelpers::PropertyData<QString>(46, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'sampleScenarios'
        QtMocHelpers::PropertyData<QVariantList>(47, 0x80000000 | 48, QMC::DefaultPropertyFlags | QMC::EnumOrFlag | QMC::Constant),
        // property 'bandOptions'
        QtMocHelpers::PropertyData<QVariantList>(49, 0x80000000 | 48, QMC::DefaultPropertyFlags | QMC::EnumOrFlag | QMC::Constant),
        // property 'loading'
        QtMocHelpers::PropertyData<bool>(50, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'live'
        QtMocHelpers::PropertyData<bool>(51, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'reconnecting'
        QtMocHelpers::PropertyData<bool>(52, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'streamDown'
        QtMocHelpers::PropertyData<bool>(53, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'fallbackMode'
        QtMocHelpers::PropertyData<bool>(54, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'queueOff'
        QtMocHelpers::PropertyData<bool>(55, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'queueNotConfigured'
        QtMocHelpers::PropertyData<bool>(56, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'stale'
        QtMocHelpers::PropertyData<bool>(57, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'staleSince'
        QtMocHelpers::PropertyData<QString>(58, QMetaType::QString, QMC::DefaultPropertyFlags, 3),
        // property 'viewerIsAdmin'
        QtMocHelpers::PropertyData<bool>(59, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'now'
        QtMocHelpers::PropertyData<double>(60, QMetaType::Double, QMC::DefaultPropertyFlags, 4),
        // property 'deviceCount'
        QtMocHelpers::PropertyData<int>(61, QMetaType::Int, QMC::DefaultPropertyFlags, 5),
        // property 'activeCount'
        QtMocHelpers::PropertyData<int>(62, QMetaType::Int, QMC::DefaultPropertyFlags, 5),
        // property 'waitingCount'
        QtMocHelpers::PropertyData<int>(63, QMetaType::Int, QMC::DefaultPropertyFlags, 5),
        // property 'headerSummary'
        QtMocHelpers::PropertyData<QString>(64, QMetaType::QString, QMC::DefaultPropertyFlags, 5),
        // property 'announcement'
        QtMocHelpers::PropertyData<QString>(65, QMetaType::QString, QMC::DefaultPropertyFlags, 6),
        // property 'actionError'
        QtMocHelpers::PropertyData<QString>(66, QMetaType::QString, QMC::DefaultPropertyFlags, 7),
        // property 'actionErrorJobId'
        QtMocHelpers::PropertyData<QString>(67, QMetaType::QString, QMC::DefaultPropertyFlags, 7),
        // property 'saveError'
        QtMocHelpers::PropertyData<QString>(68, QMetaType::QString, QMC::DefaultPropertyFlags, 8),
        // property 'lanes'
        QtMocHelpers::PropertyData<QVariantList>(69, 0x80000000 | 48, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 5),
        // property 'waitingAnyCard'
        QtMocHelpers::PropertyData<QVariantList>(70, 0x80000000 | 48, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 5),
        // property 'allJobs'
        QtMocHelpers::PropertyData<QVariantList>(71, 0x80000000 | 48, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 5),
        // property 'priorities'
        QtMocHelpers::PropertyData<QVariantMap>(72, 0x80000000 | 31, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 5),
        // property 'feed'
        QtMocHelpers::PropertyData<QVariantList>(73, 0x80000000 | 48, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 5),
        // property 'placements'
        QtMocHelpers::PropertyData<QVariantList>(74, 0x80000000 | 48, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 5),
        // property 'config'
        QtMocHelpers::PropertyData<QVariantMap>(75, 0x80000000 | 31, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 5),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<TaskEngine, qt_meta_tag_ZN4Taos7TaskApp10TaskEngineE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::TaskApp::TaskEngine::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos7TaskApp10TaskEngineE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos7TaskApp10TaskEngineE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos7TaskApp10TaskEngineE_t>.metaTypes,
    nullptr
} };

void Taos::TaskApp::TaskEngine::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<TaskEngine *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->runningChanged(); break;
        case 1: _t->windowVisibleChanged(); break;
        case 2: _t->sampleModeChanged(); break;
        case 3: _t->statusChanged(); break;
        case 4: _t->clockChanged(); break;
        case 5: _t->dataChanged(); break;
        case 6: _t->announcementChanged(); break;
        case 7: _t->actionErrorChanged(); break;
        case 8: _t->saveErrorChanged(); break;
        case 9: _t->refresh(); break;
        case 10: _t->startSample((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 11: _t->startSample(); break;
        case 12: _t->loadSampleAt((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<double>>(_a[2]))); break;
        case 13: _t->stopSample(); break;
        case 14: _t->bumpToFront((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 15: _t->changeBand((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<int>>(_a[2]))); break;
        case 16: _t->cancelTask((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 17: _t->retryTask((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 18: _t->savePlacement((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<bool>>(_a[3])),(*reinterpret_cast<std::add_pointer_t<QStringList>>(_a[4])),(*reinterpret_cast<std::add_pointer_t<int>>(_a[5]))); break;
        case 19: _t->resetPlacement((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        case 20: _t->saveConfig((*reinterpret_cast<std::add_pointer_t<QVariantMap>>(_a[1]))); break;
        case 21: { QVariantMap _r = _t->jobById((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantMap*>(_a[0]) = std::move(_r); }  break;
        case 22: { QString _r = _t->placementEffect((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<bool>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<QStringList>>(_a[3])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 23: { QString _r = _t->formatWait((*reinterpret_cast<std::add_pointer_t<double>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 24: { QString _r = _t->formatDuration((*reinterpret_cast<std::add_pointer_t<double>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 25: _t->clearActionError(); break;
        case 26: _t->clearSaveError(); break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (TaskEngine::*)()>(_a, &TaskEngine::runningChanged, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (TaskEngine::*)()>(_a, &TaskEngine::windowVisibleChanged, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (TaskEngine::*)()>(_a, &TaskEngine::sampleModeChanged, 2))
            return;
        if (QtMocHelpers::indexOfMethod<void (TaskEngine::*)()>(_a, &TaskEngine::statusChanged, 3))
            return;
        if (QtMocHelpers::indexOfMethod<void (TaskEngine::*)()>(_a, &TaskEngine::clockChanged, 4))
            return;
        if (QtMocHelpers::indexOfMethod<void (TaskEngine::*)()>(_a, &TaskEngine::dataChanged, 5))
            return;
        if (QtMocHelpers::indexOfMethod<void (TaskEngine::*)()>(_a, &TaskEngine::announcementChanged, 6))
            return;
        if (QtMocHelpers::indexOfMethod<void (TaskEngine::*)()>(_a, &TaskEngine::actionErrorChanged, 7))
            return;
        if (QtMocHelpers::indexOfMethod<void (TaskEngine::*)()>(_a, &TaskEngine::saveErrorChanged, 8))
            return;
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<bool*>(_v) = _t->running(); break;
        case 1: *reinterpret_cast<bool*>(_v) = _t->windowVisible(); break;
        case 2: *reinterpret_cast<bool*>(_v) = _t->sampleMode(); break;
        case 3: *reinterpret_cast<QString*>(_v) = _t->sampleScenario(); break;
        case 4: *reinterpret_cast<QVariantList*>(_v) = _t->sampleScenarios(); break;
        case 5: *reinterpret_cast<QVariantList*>(_v) = _t->bandOptions(); break;
        case 6: *reinterpret_cast<bool*>(_v) = _t->loading(); break;
        case 7: *reinterpret_cast<bool*>(_v) = _t->live(); break;
        case 8: *reinterpret_cast<bool*>(_v) = _t->reconnecting(); break;
        case 9: *reinterpret_cast<bool*>(_v) = _t->streamDown(); break;
        case 10: *reinterpret_cast<bool*>(_v) = _t->fallbackMode(); break;
        case 11: *reinterpret_cast<bool*>(_v) = _t->queueOff(); break;
        case 12: *reinterpret_cast<bool*>(_v) = _t->queueNotConfigured(); break;
        case 13: *reinterpret_cast<bool*>(_v) = _t->stale(); break;
        case 14: *reinterpret_cast<QString*>(_v) = _t->staleSince(); break;
        case 15: *reinterpret_cast<bool*>(_v) = _t->viewerIsAdmin(); break;
        case 16: *reinterpret_cast<double*>(_v) = _t->now(); break;
        case 17: *reinterpret_cast<int*>(_v) = _t->deviceCount(); break;
        case 18: *reinterpret_cast<int*>(_v) = _t->activeCount(); break;
        case 19: *reinterpret_cast<int*>(_v) = _t->waitingCount(); break;
        case 20: *reinterpret_cast<QString*>(_v) = _t->headerSummary(); break;
        case 21: *reinterpret_cast<QString*>(_v) = _t->announcement(); break;
        case 22: *reinterpret_cast<QString*>(_v) = _t->actionError(); break;
        case 23: *reinterpret_cast<QString*>(_v) = _t->actionErrorJobId(); break;
        case 24: *reinterpret_cast<QString*>(_v) = _t->saveError(); break;
        case 25: *reinterpret_cast<QVariantList*>(_v) = _t->lanes(); break;
        case 26: *reinterpret_cast<QVariantList*>(_v) = _t->waitingAnyCard(); break;
        case 27: *reinterpret_cast<QVariantList*>(_v) = _t->allJobs(); break;
        case 28: *reinterpret_cast<QVariantMap*>(_v) = _t->priorities(); break;
        case 29: *reinterpret_cast<QVariantList*>(_v) = _t->feed(); break;
        case 30: *reinterpret_cast<QVariantList*>(_v) = _t->placements(); break;
        case 31: *reinterpret_cast<QVariantMap*>(_v) = _t->config(); break;
        default: break;
        }
    }
    if (_c == QMetaObject::WriteProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: _t->setRunning(*reinterpret_cast<bool*>(_v)); break;
        case 1: _t->setWindowVisible(*reinterpret_cast<bool*>(_v)); break;
        default: break;
        }
    }
}

const QMetaObject *Taos::TaskApp::TaskEngine::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::TaskApp::TaskEngine::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos7TaskApp10TaskEngineE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Taos::TaskApp::TaskEngine::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QObject::qt_metacall(_c, _id, _a);
    if (_id < 0)
        return _id;
    if (_c == QMetaObject::InvokeMetaMethod) {
        if (_id < 27)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 27;
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        if (_id < 27)
            *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType();
        _id -= 27;
    }
    if (_c == QMetaObject::ReadProperty || _c == QMetaObject::WriteProperty
            || _c == QMetaObject::ResetProperty || _c == QMetaObject::BindableProperty
            || _c == QMetaObject::RegisterPropertyMetaType) {
        qt_static_metacall(this, _c, _id, _a);
        _id -= 32;
    }
    return _id;
}

// SIGNAL 0
void Taos::TaskApp::TaskEngine::runningChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}

// SIGNAL 1
void Taos::TaskApp::TaskEngine::windowVisibleChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void Taos::TaskApp::TaskEngine::sampleModeChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}

// SIGNAL 3
void Taos::TaskApp::TaskEngine::statusChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 3, nullptr);
}

// SIGNAL 4
void Taos::TaskApp::TaskEngine::clockChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 4, nullptr);
}

// SIGNAL 5
void Taos::TaskApp::TaskEngine::dataChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 5, nullptr);
}

// SIGNAL 6
void Taos::TaskApp::TaskEngine::announcementChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 6, nullptr);
}

// SIGNAL 7
void Taos::TaskApp::TaskEngine::actionErrorChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 7, nullptr);
}

// SIGNAL 8
void Taos::TaskApp::TaskEngine::saveErrorChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 8, nullptr);
}
QT_WARNING_POP
