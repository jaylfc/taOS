/****************************************************************************
** Meta object code from reading C++ file 'filesengine.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../native/apps/projects/files/src/filesengine.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'filesengine.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN4Taos11ProjectsApp11FilesEngineE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::ProjectsApp::FilesEngine::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos11ProjectsApp11FilesEngineE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::ProjectsApp::FilesEngine",
        "slugChanged",
        "",
        "activeChanged",
        "stateChanged",
        "liveChanged",
        "pathChanged",
        "rowsChanged",
        "selectionChanged",
        "sortChanged",
        "noticeChanged",
        "statsChanged",
        "openWanted",
        "QVariantMap",
        "entry",
        "openFolder",
        "path",
        "up",
        "refresh",
        "select",
        "name",
        "moveSelection",
        "by",
        "sortBy",
        "key",
        "say",
        "text",
        "takeArguments",
        "args",
        "forgetArguments",
        "slug",
        "active",
        "state",
        "errorText",
        "live",
        "rows",
        "Taos::JsonListModel*",
        "names",
        "count",
        "selectedName",
        "selected",
        "selectedRow",
        "sortKey",
        "ascending",
        "crumbs",
        "QVariantList",
        "notice",
        "statsText"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'slugChanged'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'activeChanged'
        QtMocHelpers::SignalData<void()>(3, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'stateChanged'
        QtMocHelpers::SignalData<void()>(4, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'liveChanged'
        QtMocHelpers::SignalData<void()>(5, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'pathChanged'
        QtMocHelpers::SignalData<void()>(6, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'rowsChanged'
        QtMocHelpers::SignalData<void()>(7, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'selectionChanged'
        QtMocHelpers::SignalData<void()>(8, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'sortChanged'
        QtMocHelpers::SignalData<void()>(9, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'noticeChanged'
        QtMocHelpers::SignalData<void()>(10, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'statsChanged'
        QtMocHelpers::SignalData<void()>(11, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'openWanted'
        QtMocHelpers::SignalData<void(const QVariantMap &)>(12, 2, QMC::AccessPublic, QMetaType::Void, {{
            { 0x80000000 | 13, 14 },
        }}),
        // Method 'openFolder'
        QtMocHelpers::MethodData<void(const QString &)>(15, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 16 },
        }}),
        // Method 'up'
        QtMocHelpers::MethodData<void()>(17, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'refresh'
        QtMocHelpers::MethodData<void()>(18, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'select'
        QtMocHelpers::MethodData<void(const QString &)>(19, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 20 },
        }}),
        // Method 'moveSelection'
        QtMocHelpers::MethodData<void(int)>(21, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::Int, 22 },
        }}),
        // Method 'sortBy'
        QtMocHelpers::MethodData<void(const QString &)>(23, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 24 },
        }}),
        // Method 'say'
        QtMocHelpers::MethodData<void(const QString &)>(25, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 26 },
        }}),
        // Method 'takeArguments'
        QtMocHelpers::MethodData<void(const QStringList &)>(27, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QStringList, 28 },
        }}),
        // Method 'forgetArguments'
        QtMocHelpers::MethodData<void()>(29, 2, QMC::AccessPublic, QMetaType::Void),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'slug'
        QtMocHelpers::PropertyData<QString>(30, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 0),
        // property 'active'
        QtMocHelpers::PropertyData<bool>(31, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 1),
        // property 'state'
        QtMocHelpers::PropertyData<QString>(32, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'errorText'
        QtMocHelpers::PropertyData<QString>(33, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'live'
        QtMocHelpers::PropertyData<bool>(34, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'path'
        QtMocHelpers::PropertyData<QString>(16, QMetaType::QString, QMC::DefaultPropertyFlags, 4),
        // property 'rows'
        QtMocHelpers::PropertyData<Taos::JsonListModel*>(35, 0x80000000 | 36, QMC::DefaultPropertyFlags | QMC::EnumOrFlag | QMC::Constant),
        // property 'names'
        QtMocHelpers::PropertyData<QStringList>(37, QMetaType::QStringList, QMC::DefaultPropertyFlags, 5),
        // property 'count'
        QtMocHelpers::PropertyData<int>(38, QMetaType::Int, QMC::DefaultPropertyFlags, 5),
        // property 'selectedName'
        QtMocHelpers::PropertyData<QString>(39, QMetaType::QString, QMC::DefaultPropertyFlags, 6),
        // property 'selected'
        QtMocHelpers::PropertyData<QVariantMap>(40, 0x80000000 | 13, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 6),
        // property 'selectedRow'
        QtMocHelpers::PropertyData<int>(41, QMetaType::Int, QMC::DefaultPropertyFlags, 6),
        // property 'sortKey'
        QtMocHelpers::PropertyData<QString>(42, QMetaType::QString, QMC::DefaultPropertyFlags, 7),
        // property 'ascending'
        QtMocHelpers::PropertyData<bool>(43, QMetaType::Bool, QMC::DefaultPropertyFlags, 7),
        // property 'crumbs'
        QtMocHelpers::PropertyData<QVariantList>(44, 0x80000000 | 45, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 4),
        // property 'notice'
        QtMocHelpers::PropertyData<QString>(46, QMetaType::QString, QMC::DefaultPropertyFlags, 8),
        // property 'statsText'
        QtMocHelpers::PropertyData<QString>(47, QMetaType::QString, QMC::DefaultPropertyFlags, 9),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<FilesEngine, qt_meta_tag_ZN4Taos11ProjectsApp11FilesEngineE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::ProjectsApp::FilesEngine::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp11FilesEngineE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp11FilesEngineE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos11ProjectsApp11FilesEngineE_t>.metaTypes,
    nullptr
} };

void Taos::ProjectsApp::FilesEngine::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<FilesEngine *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->slugChanged(); break;
        case 1: _t->activeChanged(); break;
        case 2: _t->stateChanged(); break;
        case 3: _t->liveChanged(); break;
        case 4: _t->pathChanged(); break;
        case 5: _t->rowsChanged(); break;
        case 6: _t->selectionChanged(); break;
        case 7: _t->sortChanged(); break;
        case 8: _t->noticeChanged(); break;
        case 9: _t->statsChanged(); break;
        case 10: _t->openWanted((*reinterpret_cast<std::add_pointer_t<QVariantMap>>(_a[1]))); break;
        case 11: _t->openFolder((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 12: _t->up(); break;
        case 13: _t->refresh(); break;
        case 14: _t->select((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 15: _t->moveSelection((*reinterpret_cast<std::add_pointer_t<int>>(_a[1]))); break;
        case 16: _t->sortBy((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 17: _t->say((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 18: _t->takeArguments((*reinterpret_cast<std::add_pointer_t<QStringList>>(_a[1]))); break;
        case 19: _t->forgetArguments(); break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)()>(_a, &FilesEngine::slugChanged, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)()>(_a, &FilesEngine::activeChanged, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)()>(_a, &FilesEngine::stateChanged, 2))
            return;
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)()>(_a, &FilesEngine::liveChanged, 3))
            return;
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)()>(_a, &FilesEngine::pathChanged, 4))
            return;
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)()>(_a, &FilesEngine::rowsChanged, 5))
            return;
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)()>(_a, &FilesEngine::selectionChanged, 6))
            return;
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)()>(_a, &FilesEngine::sortChanged, 7))
            return;
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)()>(_a, &FilesEngine::noticeChanged, 8))
            return;
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)()>(_a, &FilesEngine::statsChanged, 9))
            return;
        if (QtMocHelpers::indexOfMethod<void (FilesEngine::*)(const QVariantMap & )>(_a, &FilesEngine::openWanted, 10))
            return;
    }
    if (_c == QMetaObject::RegisterPropertyMetaType) {
        switch (_id) {
        default: *reinterpret_cast<int*>(_a[0]) = -1; break;
        case 6:
            *reinterpret_cast<int*>(_a[0]) = qRegisterMetaType< Taos::JsonListModel* >(); break;
        }
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<QString*>(_v) = _t->slug(); break;
        case 1: *reinterpret_cast<bool*>(_v) = _t->active(); break;
        case 2: *reinterpret_cast<QString*>(_v) = _t->state(); break;
        case 3: *reinterpret_cast<QString*>(_v) = _t->errorText(); break;
        case 4: *reinterpret_cast<bool*>(_v) = _t->live(); break;
        case 5: *reinterpret_cast<QString*>(_v) = _t->path(); break;
        case 6: *reinterpret_cast<Taos::JsonListModel**>(_v) = _t->rows(); break;
        case 7: *reinterpret_cast<QStringList*>(_v) = _t->names(); break;
        case 8: *reinterpret_cast<int*>(_v) = _t->count(); break;
        case 9: *reinterpret_cast<QString*>(_v) = _t->selectedName(); break;
        case 10: *reinterpret_cast<QVariantMap*>(_v) = _t->selected(); break;
        case 11: *reinterpret_cast<int*>(_v) = _t->selectedRow(); break;
        case 12: *reinterpret_cast<QString*>(_v) = _t->sortKey(); break;
        case 13: *reinterpret_cast<bool*>(_v) = _t->ascending(); break;
        case 14: *reinterpret_cast<QVariantList*>(_v) = _t->crumbs(); break;
        case 15: *reinterpret_cast<QString*>(_v) = _t->notice(); break;
        case 16: *reinterpret_cast<QString*>(_v) = _t->statsText(); break;
        default: break;
        }
    }
    if (_c == QMetaObject::WriteProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: _t->setSlug(*reinterpret_cast<QString*>(_v)); break;
        case 1: _t->setActive(*reinterpret_cast<bool*>(_v)); break;
        default: break;
        }
    }
}

const QMetaObject *Taos::ProjectsApp::FilesEngine::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::ProjectsApp::FilesEngine::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp11FilesEngineE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Taos::ProjectsApp::FilesEngine::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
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
        _id -= 17;
    }
    return _id;
}

// SIGNAL 0
void Taos::ProjectsApp::FilesEngine::slugChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}

// SIGNAL 1
void Taos::ProjectsApp::FilesEngine::activeChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void Taos::ProjectsApp::FilesEngine::stateChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}

// SIGNAL 3
void Taos::ProjectsApp::FilesEngine::liveChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 3, nullptr);
}

// SIGNAL 4
void Taos::ProjectsApp::FilesEngine::pathChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 4, nullptr);
}

// SIGNAL 5
void Taos::ProjectsApp::FilesEngine::rowsChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 5, nullptr);
}

// SIGNAL 6
void Taos::ProjectsApp::FilesEngine::selectionChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 6, nullptr);
}

// SIGNAL 7
void Taos::ProjectsApp::FilesEngine::sortChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 7, nullptr);
}

// SIGNAL 8
void Taos::ProjectsApp::FilesEngine::noticeChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 8, nullptr);
}

// SIGNAL 9
void Taos::ProjectsApp::FilesEngine::statsChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 9, nullptr);
}

// SIGNAL 10
void Taos::ProjectsApp::FilesEngine::openWanted(const QVariantMap & _t1)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 10, nullptr, _t1);
}
QT_WARNING_POP
