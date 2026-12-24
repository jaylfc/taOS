/****************************************************************************
** Meta object code from reading C++ file 'membersengine.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../native/apps/projects/src/membersengine.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'membersengine.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN4Taos11ProjectsApp13MembersEngineE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::ProjectsApp::MembersEngine::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos11ProjectsApp13MembersEngineE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::ProjectsApp::MembersEngine",
        "projectIdChanged",
        "",
        "stateChanged",
        "membersChanged",
        "invitesChanged",
        "mintChanged",
        "actionErrorChanged",
        "refresh",
        "mint",
        "kind",
        "ttlSecs",
        "approval",
        "label",
        "dismissMinted",
        "revoke",
        "inviteId",
        "removeMember",
        "memberId",
        "clearActionError",
        "projectId",
        "state",
        "errorText",
        "canManage",
        "members",
        "QVariantList",
        "invites",
        "minting",
        "mintError",
        "minted",
        "QVariantMap",
        "actionError",
        "linkIsLocal"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'projectIdChanged'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'stateChanged'
        QtMocHelpers::SignalData<void()>(3, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'membersChanged'
        QtMocHelpers::SignalData<void()>(4, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'invitesChanged'
        QtMocHelpers::SignalData<void()>(5, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'mintChanged'
        QtMocHelpers::SignalData<void()>(6, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'actionErrorChanged'
        QtMocHelpers::SignalData<void()>(7, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'refresh'
        QtMocHelpers::MethodData<void()>(8, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'mint'
        QtMocHelpers::MethodData<void(const QString &, int, const QString &, const QString &)>(9, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 10 }, { QMetaType::Int, 11 }, { QMetaType::QString, 12 }, { QMetaType::QString, 13 },
        }}),
        // Method 'dismissMinted'
        QtMocHelpers::MethodData<void()>(14, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'revoke'
        QtMocHelpers::MethodData<void(const QString &)>(15, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 16 },
        }}),
        // Method 'removeMember'
        QtMocHelpers::MethodData<void(const QString &)>(17, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'clearActionError'
        QtMocHelpers::MethodData<void()>(19, 2, QMC::AccessPublic, QMetaType::Void),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'projectId'
        QtMocHelpers::PropertyData<QString>(20, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 0),
        // property 'state'
        QtMocHelpers::PropertyData<QString>(21, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'errorText'
        QtMocHelpers::PropertyData<QString>(22, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'canManage'
        QtMocHelpers::PropertyData<bool>(23, QMetaType::Bool, QMC::DefaultPropertyFlags, 1),
        // property 'members'
        QtMocHelpers::PropertyData<QVariantList>(24, 0x80000000 | 25, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 2),
        // property 'invites'
        QtMocHelpers::PropertyData<QVariantList>(26, 0x80000000 | 25, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 3),
        // property 'minting'
        QtMocHelpers::PropertyData<bool>(27, QMetaType::Bool, QMC::DefaultPropertyFlags, 4),
        // property 'mintError'
        QtMocHelpers::PropertyData<QString>(28, QMetaType::QString, QMC::DefaultPropertyFlags, 4),
        // property 'minted'
        QtMocHelpers::PropertyData<QVariantMap>(29, 0x80000000 | 30, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 4),
        // property 'actionError'
        QtMocHelpers::PropertyData<QString>(31, QMetaType::QString, QMC::DefaultPropertyFlags, 5),
        // property 'linkIsLocal'
        QtMocHelpers::PropertyData<bool>(32, QMetaType::Bool, QMC::DefaultPropertyFlags, 4),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<MembersEngine, qt_meta_tag_ZN4Taos11ProjectsApp13MembersEngineE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::ProjectsApp::MembersEngine::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp13MembersEngineE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp13MembersEngineE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos11ProjectsApp13MembersEngineE_t>.metaTypes,
    nullptr
} };

void Taos::ProjectsApp::MembersEngine::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<MembersEngine *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->projectIdChanged(); break;
        case 1: _t->stateChanged(); break;
        case 2: _t->membersChanged(); break;
        case 3: _t->invitesChanged(); break;
        case 4: _t->mintChanged(); break;
        case 5: _t->actionErrorChanged(); break;
        case 6: _t->refresh(); break;
        case 7: _t->mint((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<int>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[3])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[4]))); break;
        case 8: _t->dismissMinted(); break;
        case 9: _t->revoke((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 10: _t->removeMember((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 11: _t->clearActionError(); break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (MembersEngine::*)()>(_a, &MembersEngine::projectIdChanged, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (MembersEngine::*)()>(_a, &MembersEngine::stateChanged, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (MembersEngine::*)()>(_a, &MembersEngine::membersChanged, 2))
            return;
        if (QtMocHelpers::indexOfMethod<void (MembersEngine::*)()>(_a, &MembersEngine::invitesChanged, 3))
            return;
        if (QtMocHelpers::indexOfMethod<void (MembersEngine::*)()>(_a, &MembersEngine::mintChanged, 4))
            return;
        if (QtMocHelpers::indexOfMethod<void (MembersEngine::*)()>(_a, &MembersEngine::actionErrorChanged, 5))
            return;
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<QString*>(_v) = _t->projectId(); break;
        case 1: *reinterpret_cast<QString*>(_v) = _t->state(); break;
        case 2: *reinterpret_cast<QString*>(_v) = _t->errorText(); break;
        case 3: *reinterpret_cast<bool*>(_v) = _t->canManage(); break;
        case 4: *reinterpret_cast<QVariantList*>(_v) = _t->members(); break;
        case 5: *reinterpret_cast<QVariantList*>(_v) = _t->invites(); break;
        case 6: *reinterpret_cast<bool*>(_v) = _t->minting(); break;
        case 7: *reinterpret_cast<QString*>(_v) = _t->mintError(); break;
        case 8: *reinterpret_cast<QVariantMap*>(_v) = _t->minted(); break;
        case 9: *reinterpret_cast<QString*>(_v) = _t->actionError(); break;
        case 10: *reinterpret_cast<bool*>(_v) = _t->linkIsLocal(); break;
        default: break;
        }
    }
    if (_c == QMetaObject::WriteProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: _t->setProjectId(*reinterpret_cast<QString*>(_v)); break;
        default: break;
        }
    }
}

const QMetaObject *Taos::ProjectsApp::MembersEngine::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::ProjectsApp::MembersEngine::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp13MembersEngineE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Taos::ProjectsApp::MembersEngine::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QObject::qt_metacall(_c, _id, _a);
    if (_id < 0)
        return _id;
    if (_c == QMetaObject::InvokeMetaMethod) {
        if (_id < 12)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 12;
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        if (_id < 12)
            *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType();
        _id -= 12;
    }
    if (_c == QMetaObject::ReadProperty || _c == QMetaObject::WriteProperty
            || _c == QMetaObject::ResetProperty || _c == QMetaObject::BindableProperty
            || _c == QMetaObject::RegisterPropertyMetaType) {
        qt_static_metacall(this, _c, _id, _a);
        _id -= 11;
    }
    return _id;
}

// SIGNAL 0
void Taos::ProjectsApp::MembersEngine::projectIdChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}

// SIGNAL 1
void Taos::ProjectsApp::MembersEngine::stateChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void Taos::ProjectsApp::MembersEngine::membersChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}

// SIGNAL 3
void Taos::ProjectsApp::MembersEngine::invitesChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 3, nullptr);
}

// SIGNAL 4
void Taos::ProjectsApp::MembersEngine::mintChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 4, nullptr);
}

// SIGNAL 5
void Taos::ProjectsApp::MembersEngine::actionErrorChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 5, nullptr);
}
QT_WARNING_POP
