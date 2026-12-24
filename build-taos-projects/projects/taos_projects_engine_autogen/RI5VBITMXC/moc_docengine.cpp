/****************************************************************************
** Meta object code from reading C++ file 'docengine.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../native/apps/projects/files/src/docengine.h"
#include <QtGui/qtextcursor.h>
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'docengine.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN4Taos11ProjectsApp9DocEngineE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::ProjectsApp::DocEngine::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos11ProjectsApp9DocEngineE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::ProjectsApp::DocEngine",
        "slugChanged",
        "",
        "stateChanged",
        "rendered",
        "messageChanged",
        "coloursChanged",
        "viewChanged",
        "reads",
        "name",
        "load",
        "path",
        "size",
        "close",
        "retry",
        "openLink",
        "link",
        "download",
        "slug",
        "state",
        "errorText",
        "markdown",
        "headings",
        "QVariantList",
        "message",
        "saving",
        "colours",
        "QVariantMap",
        "monoFamily",
        "view",
        "QQuickTextDocument*",
        "downloadDir",
        "launcher"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'slugChanged'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'stateChanged'
        QtMocHelpers::SignalData<void()>(3, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'rendered'
        QtMocHelpers::SignalData<void()>(4, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'messageChanged'
        QtMocHelpers::SignalData<void()>(5, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'coloursChanged'
        QtMocHelpers::SignalData<void()>(6, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'viewChanged'
        QtMocHelpers::SignalData<void()>(7, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'reads'
        QtMocHelpers::MethodData<bool(const QString &)>(8, 2, QMC::AccessPublic, QMetaType::Bool, {{
            { QMetaType::QString, 9 },
        }}),
        // Method 'load'
        QtMocHelpers::MethodData<void(const QString &, const QString &, double)>(10, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 11 }, { QMetaType::QString, 9 }, { QMetaType::Double, 12 },
        }}),
        // Method 'close'
        QtMocHelpers::MethodData<void()>(13, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'retry'
        QtMocHelpers::MethodData<void()>(14, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'openLink'
        QtMocHelpers::MethodData<void(const QString &)>(15, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 16 },
        }}),
        // Method 'download'
        QtMocHelpers::MethodData<void()>(17, 2, QMC::AccessPublic, QMetaType::Void),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'slug'
        QtMocHelpers::PropertyData<QString>(18, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable, 0),
        // property 'state'
        QtMocHelpers::PropertyData<QString>(19, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'errorText'
        QtMocHelpers::PropertyData<QString>(20, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'name'
        QtMocHelpers::PropertyData<QString>(9, QMetaType::QString, QMC::DefaultPropertyFlags, 1),
        // property 'markdown'
        QtMocHelpers::PropertyData<bool>(21, QMetaType::Bool, QMC::DefaultPropertyFlags, 1),
        // property 'headings'
        QtMocHelpers::PropertyData<QVariantList>(22, 0x80000000 | 23, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 2),
        // property 'message'
        QtMocHelpers::PropertyData<QString>(24, QMetaType::QString, QMC::DefaultPropertyFlags, 3),
        // property 'saving'
        QtMocHelpers::PropertyData<bool>(25, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'colours'
        QtMocHelpers::PropertyData<QVariantMap>(26, 0x80000000 | 27, QMC::DefaultPropertyFlags | QMC::Writable | QMC::EnumOrFlag | QMC::StdCppSet, 4),
        // property 'monoFamily'
        QtMocHelpers::PropertyData<QString>(28, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable),
        // property 'view'
        QtMocHelpers::PropertyData<QQuickTextDocument*>(29, 0x80000000 | 30, QMC::DefaultPropertyFlags | QMC::Writable | QMC::EnumOrFlag | QMC::StdCppSet, 5),
        // property 'downloadDir'
        QtMocHelpers::PropertyData<QString>(31, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable),
        // property 'launcher'
        QtMocHelpers::PropertyData<QObject*>(32, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Writable),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<DocEngine, qt_meta_tag_ZN4Taos11ProjectsApp9DocEngineE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::ProjectsApp::DocEngine::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp9DocEngineE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp9DocEngineE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos11ProjectsApp9DocEngineE_t>.metaTypes,
    nullptr
} };

void Taos::ProjectsApp::DocEngine::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<DocEngine *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->slugChanged(); break;
        case 1: _t->stateChanged(); break;
        case 2: _t->rendered(); break;
        case 3: _t->messageChanged(); break;
        case 4: _t->coloursChanged(); break;
        case 5: _t->viewChanged(); break;
        case 6: { bool _r = _t->reads((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<bool*>(_a[0]) = std::move(_r); }  break;
        case 7: _t->load((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<double>>(_a[3]))); break;
        case 8: _t->close(); break;
        case 9: _t->retry(); break;
        case 10: _t->openLink((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 11: _t->download(); break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (DocEngine::*)()>(_a, &DocEngine::slugChanged, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (DocEngine::*)()>(_a, &DocEngine::stateChanged, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (DocEngine::*)()>(_a, &DocEngine::rendered, 2))
            return;
        if (QtMocHelpers::indexOfMethod<void (DocEngine::*)()>(_a, &DocEngine::messageChanged, 3))
            return;
        if (QtMocHelpers::indexOfMethod<void (DocEngine::*)()>(_a, &DocEngine::coloursChanged, 4))
            return;
        if (QtMocHelpers::indexOfMethod<void (DocEngine::*)()>(_a, &DocEngine::viewChanged, 5))
            return;
    }
    if (_c == QMetaObject::RegisterPropertyMetaType) {
        switch (_id) {
        default: *reinterpret_cast<int*>(_a[0]) = -1; break;
        case 10:
            *reinterpret_cast<int*>(_a[0]) = qRegisterMetaType< QQuickTextDocument* >(); break;
        }
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<QString*>(_v) = _t->m_slug; break;
        case 1: *reinterpret_cast<QString*>(_v) = _t->state(); break;
        case 2: *reinterpret_cast<QString*>(_v) = _t->errorText(); break;
        case 3: *reinterpret_cast<QString*>(_v) = _t->name(); break;
        case 4: *reinterpret_cast<bool*>(_v) = _t->markdown(); break;
        case 5: *reinterpret_cast<QVariantList*>(_v) = _t->headings(); break;
        case 6: *reinterpret_cast<QString*>(_v) = _t->message(); break;
        case 7: *reinterpret_cast<bool*>(_v) = _t->saving(); break;
        case 8: *reinterpret_cast<QVariantMap*>(_v) = _t->colours(); break;
        case 9: *reinterpret_cast<QString*>(_v) = _t->m_mono; break;
        case 10: *reinterpret_cast<QQuickTextDocument**>(_v) = _t->view(); break;
        case 11: *reinterpret_cast<QString*>(_v) = _t->m_downloadDir; break;
        case 12: *reinterpret_cast<QObject**>(_v) = _t->m_launcher; break;
        default: break;
        }
    }
    if (_c == QMetaObject::WriteProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0:
            if (QtMocHelpers::setProperty(_t->m_slug, *reinterpret_cast<QString*>(_v)))
                Q_EMIT _t->slugChanged();
            break;
        case 8: _t->setColours(*reinterpret_cast<QVariantMap*>(_v)); break;
        case 9: QtMocHelpers::setProperty(_t->m_mono, *reinterpret_cast<QString*>(_v)); break;
        case 10: _t->setView(*reinterpret_cast<QQuickTextDocument**>(_v)); break;
        case 11: QtMocHelpers::setProperty(_t->m_downloadDir, *reinterpret_cast<QString*>(_v)); break;
        case 12: QtMocHelpers::setProperty(_t->m_launcher, *reinterpret_cast<QObject**>(_v)); break;
        default: break;
        }
    }
}

const QMetaObject *Taos::ProjectsApp::DocEngine::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::ProjectsApp::DocEngine::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp9DocEngineE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Taos::ProjectsApp::DocEngine::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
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
        _id -= 13;
    }
    return _id;
}

// SIGNAL 0
void Taos::ProjectsApp::DocEngine::slugChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}

// SIGNAL 1
void Taos::ProjectsApp::DocEngine::stateChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void Taos::ProjectsApp::DocEngine::rendered()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}

// SIGNAL 3
void Taos::ProjectsApp::DocEngine::messageChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 3, nullptr);
}

// SIGNAL 4
void Taos::ProjectsApp::DocEngine::coloursChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 4, nullptr);
}

// SIGNAL 5
void Taos::ProjectsApp::DocEngine::viewChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 5, nullptr);
}
QT_WARNING_POP
