/****************************************************************************
** Meta object code from reading C++ file 'storeengine.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../../native/apps/store/src/storeengine.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'storeengine.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN4Taos5Store13ThemesServiceE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::Store::ThemesService::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos5Store13ThemesServiceE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::Store::ThemesService",
        "changed",
        "",
        "apply",
        "id",
        "originOf",
        "themes",
        "QVariantList",
        "mode"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'changed'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'apply'
        QtMocHelpers::MethodData<bool(const QString &)>(3, 2, QMC::AccessPublic, QMetaType::Bool, {{
            { QMetaType::QString, 4 },
        }}),
        // Method 'originOf'
        QtMocHelpers::MethodData<QString(const QString &) const>(5, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::QString, 4 },
        }}),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'themes'
        QtMocHelpers::PropertyData<QVariantList>(6, 0x80000000 | 7, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 0),
        // property 'mode'
        QtMocHelpers::PropertyData<QString>(8, QMetaType::QString, QMC::DefaultPropertyFlags, 0),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<ThemesService, qt_meta_tag_ZN4Taos5Store13ThemesServiceE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::Store::ThemesService::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos5Store13ThemesServiceE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos5Store13ThemesServiceE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos5Store13ThemesServiceE_t>.metaTypes,
    nullptr
} };

void Taos::Store::ThemesService::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<ThemesService *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->changed(); break;
        case 1: { bool _r = _t->apply((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<bool*>(_a[0]) = std::move(_r); }  break;
        case 2: { QString _r = _t->originOf((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (ThemesService::*)()>(_a, &ThemesService::changed, 0))
            return;
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<QVariantList*>(_v) = _t->themes(); break;
        case 1: *reinterpret_cast<QString*>(_v) = _t->mode(); break;
        default: break;
        }
    }
}

const QMetaObject *Taos::Store::ThemesService::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::Store::ThemesService::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos5Store13ThemesServiceE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Taos::Store::ThemesService::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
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
        _id -= 2;
    }
    return _id;
}

// SIGNAL 0
void Taos::Store::ThemesService::changed()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}
namespace {
struct qt_meta_tag_ZN4Taos5Store11StoreEngineE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::Store::StoreEngine::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos5Store11StoreEngineE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::Store::StoreEngine",
        "sessionChanged",
        "",
        "runningChanged",
        "stateChanged",
        "revisionChanged",
        "toast",
        "text",
        "installFinished",
        "id",
        "ok",
        "groupCreated",
        "name",
        "refresh",
        "list",
        "QVariantList",
        "section",
        "query",
        "chip",
        "chips",
        "discover",
        "discoverPage",
        "QVariantMap",
        "search",
        "count",
        "app",
        "loadDetail",
        "asks",
        "installedRows",
        "installState",
        "install",
        "variantId",
        "acceptConsent",
        "cancelConsent",
        "remove",
        "dismiss",
        "appGroups",
        "refreshGroups",
        "createAppGroup",
        "displayName",
        "lastAppGroup",
        "acceptInstalledLicence",
        "groupSlug",
        "chooseGroup",
        "group",
        "moveContainerApp",
        "checkAppUpdate",
        "updateContainerApp",
        "updateState",
        "open",
        "installWebapp",
        "storeId",
        "addWebsite",
        "url",
        "autoIcon",
        "session",
        "Taos::Session*",
        "running",
        "loaded",
        "loading",
        "errorText",
        "errorKind",
        "isAdmin",
        "revision",
        "webapps",
        "themes",
        "profileId",
        "sections",
        "usingSnapshot",
        "statusText",
        "groupWork"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'sessionChanged'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'runningChanged'
        QtMocHelpers::SignalData<void()>(3, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'stateChanged'
        QtMocHelpers::SignalData<void()>(4, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'revisionChanged'
        QtMocHelpers::SignalData<void()>(5, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'toast'
        QtMocHelpers::SignalData<void(const QString &)>(6, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 7 },
        }}),
        // Signal 'installFinished'
        QtMocHelpers::SignalData<void(const QString &, bool, const QString &)>(8, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 }, { QMetaType::Bool, 10 }, { QMetaType::QString, 7 },
        }}),
        // Signal 'groupCreated'
        QtMocHelpers::SignalData<void(const QString &)>(11, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 12 },
        }}),
        // Method 'refresh'
        QtMocHelpers::MethodData<void()>(13, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'list'
        QtMocHelpers::MethodData<QVariantList(const QString &, const QString &, const QString &) const>(14, 2, QMC::AccessPublic, 0x80000000 | 15, {{
            { QMetaType::QString, 16 }, { QMetaType::QString, 17 }, { QMetaType::QString, 18 },
        }}),
        // Method 'list'
        QtMocHelpers::MethodData<QVariantList(const QString &, const QString &) const>(14, 2, QMC::AccessPublic | QMC::MethodCloned, 0x80000000 | 15, {{
            { QMetaType::QString, 16 }, { QMetaType::QString, 17 },
        }}),
        // Method 'list'
        QtMocHelpers::MethodData<QVariantList(const QString &) const>(14, 2, QMC::AccessPublic | QMC::MethodCloned, 0x80000000 | 15, {{
            { QMetaType::QString, 16 },
        }}),
        // Method 'chips'
        QtMocHelpers::MethodData<QVariantList(const QString &) const>(19, 2, QMC::AccessPublic, 0x80000000 | 15, {{
            { QMetaType::QString, 16 },
        }}),
        // Method 'discover'
        QtMocHelpers::MethodData<QVariantList() const>(20, 2, QMC::AccessPublic, 0x80000000 | 15),
        // Method 'discoverPage'
        QtMocHelpers::MethodData<QVariantMap() const>(21, 2, QMC::AccessPublic, 0x80000000 | 22),
        // Method 'search'
        QtMocHelpers::MethodData<QVariantList(const QString &) const>(23, 2, QMC::AccessPublic, 0x80000000 | 15, {{
            { QMetaType::QString, 17 },
        }}),
        // Method 'count'
        QtMocHelpers::MethodData<int(const QString &) const>(24, 2, QMC::AccessPublic, QMetaType::Int, {{
            { QMetaType::QString, 16 },
        }}),
        // Method 'app'
        QtMocHelpers::MethodData<QVariantMap(const QString &) const>(25, 2, QMC::AccessPublic, 0x80000000 | 22, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'loadDetail'
        QtMocHelpers::MethodData<void(const QString &)>(26, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'asks'
        QtMocHelpers::MethodData<QVariantList(const QString &) const>(27, 2, QMC::AccessPublic, 0x80000000 | 15, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'installedRows'
        QtMocHelpers::MethodData<QVariantList() const>(28, 2, QMC::AccessPublic, 0x80000000 | 15),
        // Method 'installState'
        QtMocHelpers::MethodData<QVariantMap(const QString &) const>(29, 2, QMC::AccessPublic, 0x80000000 | 22, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'install'
        QtMocHelpers::MethodData<void(const QString &, const QString &)>(30, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 }, { QMetaType::QString, 31 },
        }}),
        // Method 'install'
        QtMocHelpers::MethodData<void(const QString &)>(30, 2, QMC::AccessPublic | QMC::MethodCloned, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'acceptConsent'
        QtMocHelpers::MethodData<void(const QString &)>(32, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'cancelConsent'
        QtMocHelpers::MethodData<void(const QString &)>(33, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'remove'
        QtMocHelpers::MethodData<void(const QString &)>(34, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'dismiss'
        QtMocHelpers::MethodData<void(const QString &)>(35, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'appGroups'
        QtMocHelpers::MethodData<QVariantList() const>(36, 2, QMC::AccessPublic, 0x80000000 | 15),
        // Method 'refreshGroups'
        QtMocHelpers::MethodData<void()>(37, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'createAppGroup'
        QtMocHelpers::MethodData<void(const QString &)>(38, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 39 },
        }}),
        // Method 'lastAppGroup'
        QtMocHelpers::MethodData<QString() const>(40, 2, QMC::AccessPublic, QMetaType::QString),
        // Method 'acceptInstalledLicence'
        QtMocHelpers::MethodData<void(const QString &)>(41, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'groupSlug'
        QtMocHelpers::MethodData<QString(const QString &) const>(42, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::QString, 39 },
        }}),
        // Method 'chooseGroup'
        QtMocHelpers::MethodData<void(const QString &, const QString &)>(43, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 }, { QMetaType::QString, 44 },
        }}),
        // Method 'moveContainerApp'
        QtMocHelpers::MethodData<void(const QString &, const QString &)>(45, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 }, { QMetaType::QString, 44 },
        }}),
        // Method 'checkAppUpdate'
        QtMocHelpers::MethodData<void(const QString &)>(46, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'updateContainerApp'
        QtMocHelpers::MethodData<void(const QString &)>(47, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'updateState'
        QtMocHelpers::MethodData<QVariantMap(const QString &) const>(48, 2, QMC::AccessPublic, 0x80000000 | 22, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'open'
        QtMocHelpers::MethodData<bool(const QString &)>(49, 2, QMC::AccessPublic, QMetaType::Bool, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'installWebapp'
        QtMocHelpers::MethodData<void(const QString &)>(50, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 51 },
        }}),
        // Method 'addWebsite'
        QtMocHelpers::MethodData<void(const QString &, const QString &, bool)>(52, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 53 }, { QMetaType::QString, 12 }, { QMetaType::Bool, 54 },
        }}),
        // Method 'addWebsite'
        QtMocHelpers::MethodData<void(const QString &, const QString &)>(52, 2, QMC::AccessPublic | QMC::MethodCloned, QMetaType::Void, {{
            { QMetaType::QString, 53 }, { QMetaType::QString, 12 },
        }}),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'session'
        QtMocHelpers::PropertyData<Taos::Session*>(55, 0x80000000 | 56, QMC::DefaultPropertyFlags | QMC::Writable | QMC::EnumOrFlag | QMC::StdCppSet, 0),
        // property 'running'
        QtMocHelpers::PropertyData<bool>(57, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 1),
        // property 'loaded'
        QtMocHelpers::PropertyData<bool>(58, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'loading'
        QtMocHelpers::PropertyData<bool>(59, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'errorText'
        QtMocHelpers::PropertyData<QString>(60, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'errorKind'
        QtMocHelpers::PropertyData<QString>(61, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'isAdmin'
        QtMocHelpers::PropertyData<bool>(62, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'revision'
        QtMocHelpers::PropertyData<int>(63, QMetaType::Int, QMC::DefaultPropertyFlags, 3),
        // property 'webapps'
        QtMocHelpers::PropertyData<QObject*>(64, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'themes'
        QtMocHelpers::PropertyData<QObject*>(65, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'profileId'
        QtMocHelpers::PropertyData<QString>(66, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'sections'
        QtMocHelpers::PropertyData<QVariantList>(67, 0x80000000 | 15, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 3),
        // property 'usingSnapshot'
        QtMocHelpers::PropertyData<bool>(68, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'statusText'
        QtMocHelpers::PropertyData<QString>(69, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'groupWork'
        QtMocHelpers::PropertyData<QVariantMap>(70, 0x80000000 | 22, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 3),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<StoreEngine, qt_meta_tag_ZN4Taos5Store11StoreEngineE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::Store::StoreEngine::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos5Store11StoreEngineE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos5Store11StoreEngineE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos5Store11StoreEngineE_t>.metaTypes,
    nullptr
} };

void Taos::Store::StoreEngine::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<StoreEngine *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->sessionChanged(); break;
        case 1: _t->runningChanged(); break;
        case 2: _t->stateChanged(); break;
        case 3: _t->revisionChanged(); break;
        case 4: _t->toast((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 5: _t->installFinished((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<bool>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[3]))); break;
        case 6: _t->groupCreated((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 7: _t->refresh(); break;
        case 8: { QVariantList _r = _t->list((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[3])));
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 9: { QVariantList _r = _t->list((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2])));
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 10: { QVariantList _r = _t->list((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 11: { QVariantList _r = _t->chips((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 12: { QVariantList _r = _t->discover();
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 13: { QVariantMap _r = _t->discoverPage();
            if (_a[0]) *reinterpret_cast<QVariantMap*>(_a[0]) = std::move(_r); }  break;
        case 14: { QVariantList _r = _t->search((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 15: { int _r = _t->count((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<int*>(_a[0]) = std::move(_r); }  break;
        case 16: { QVariantMap _r = _t->app((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantMap*>(_a[0]) = std::move(_r); }  break;
        case 17: _t->loadDetail((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 18: { QVariantList _r = _t->asks((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 19: { QVariantList _r = _t->installedRows();
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 20: { QVariantMap _r = _t->installState((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantMap*>(_a[0]) = std::move(_r); }  break;
        case 21: _t->install((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        case 22: _t->install((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 23: _t->acceptConsent((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 24: _t->cancelConsent((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 25: _t->remove((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 26: _t->dismiss((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 27: { QVariantList _r = _t->appGroups();
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 28: _t->refreshGroups(); break;
        case 29: _t->createAppGroup((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 30: { QString _r = _t->lastAppGroup();
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 31: _t->acceptInstalledLicence((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 32: { QString _r = _t->groupSlug((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 33: _t->chooseGroup((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        case 34: _t->moveContainerApp((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        case 35: _t->checkAppUpdate((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 36: _t->updateContainerApp((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 37: { QVariantMap _r = _t->updateState((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantMap*>(_a[0]) = std::move(_r); }  break;
        case 38: { bool _r = _t->open((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<bool*>(_a[0]) = std::move(_r); }  break;
        case 39: _t->installWebapp((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 40: _t->addWebsite((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<bool>>(_a[3]))); break;
        case 41: _t->addWebsite((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (StoreEngine::*)()>(_a, &StoreEngine::sessionChanged, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (StoreEngine::*)()>(_a, &StoreEngine::runningChanged, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (StoreEngine::*)()>(_a, &StoreEngine::stateChanged, 2))
            return;
        if (QtMocHelpers::indexOfMethod<void (StoreEngine::*)()>(_a, &StoreEngine::revisionChanged, 3))
            return;
        if (QtMocHelpers::indexOfMethod<void (StoreEngine::*)(const QString & )>(_a, &StoreEngine::toast, 4))
            return;
        if (QtMocHelpers::indexOfMethod<void (StoreEngine::*)(const QString & , bool , const QString & )>(_a, &StoreEngine::installFinished, 5))
            return;
        if (QtMocHelpers::indexOfMethod<void (StoreEngine::*)(const QString & )>(_a, &StoreEngine::groupCreated, 6))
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
        case 2: *reinterpret_cast<bool*>(_v) = _t->loaded(); break;
        case 3: *reinterpret_cast<bool*>(_v) = _t->loading(); break;
        case 4: *reinterpret_cast<QString*>(_v) = _t->errorText(); break;
        case 5: *reinterpret_cast<QString*>(_v) = _t->errorKind(); break;
        case 6: *reinterpret_cast<bool*>(_v) = _t->isAdmin(); break;
        case 7: *reinterpret_cast<int*>(_v) = _t->revision(); break;
        case 8: *reinterpret_cast<QObject**>(_v) = _t->webappsObject(); break;
        case 9: *reinterpret_cast<QObject**>(_v) = _t->themesObject(); break;
        case 10: *reinterpret_cast<QString*>(_v) = _t->profileId(); break;
        case 11: *reinterpret_cast<QVariantList*>(_v) = _t->sections(); break;
        case 12: *reinterpret_cast<bool*>(_v) = _t->usingSnapshot(); break;
        case 13: *reinterpret_cast<QString*>(_v) = _t->statusText(); break;
        case 14: *reinterpret_cast<QVariantMap*>(_v) = _t->groupWork(); break;
        default: break;
        }
    }
    if (_c == QMetaObject::WriteProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: _t->setSession(*reinterpret_cast<Taos::Session**>(_v)); break;
        case 1: _t->setRunning(*reinterpret_cast<bool*>(_v)); break;
        default: break;
        }
    }
}

const QMetaObject *Taos::Store::StoreEngine::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::Store::StoreEngine::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos5Store11StoreEngineE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Taos::Store::StoreEngine::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QObject::qt_metacall(_c, _id, _a);
    if (_id < 0)
        return _id;
    if (_c == QMetaObject::InvokeMetaMethod) {
        if (_id < 42)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 42;
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        if (_id < 42)
            *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType();
        _id -= 42;
    }
    if (_c == QMetaObject::ReadProperty || _c == QMetaObject::WriteProperty
            || _c == QMetaObject::ResetProperty || _c == QMetaObject::BindableProperty
            || _c == QMetaObject::RegisterPropertyMetaType) {
        qt_static_metacall(this, _c, _id, _a);
        _id -= 15;
    }
    return _id;
}

// SIGNAL 0
void Taos::Store::StoreEngine::sessionChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}

// SIGNAL 1
void Taos::Store::StoreEngine::runningChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void Taos::Store::StoreEngine::stateChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}

// SIGNAL 3
void Taos::Store::StoreEngine::revisionChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 3, nullptr);
}

// SIGNAL 4
void Taos::Store::StoreEngine::toast(const QString & _t1)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 4, nullptr, _t1);
}

// SIGNAL 5
void Taos::Store::StoreEngine::installFinished(const QString & _t1, bool _t2, const QString & _t3)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 5, nullptr, _t1, _t2, _t3);
}

// SIGNAL 6
void Taos::Store::StoreEngine::groupCreated(const QString & _t1)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 6, nullptr, _t1);
}
QT_WARNING_POP
