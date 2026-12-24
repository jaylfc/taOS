/****************************************************************************
** Meta object code from reading C++ file 'error.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../../native/qt/taosqt/error.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'error.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN4Taos5ErrorE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::Error::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos5ErrorE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::Error",
        "kind",
        "Kind",
        "httpStatus",
        "message",
        "userMessage",
        "isError",
        "None",
        "Unauthenticated",
        "Forbidden",
        "NotFound",
        "Conflict",
        "RateLimited",
        "Validation",
        "BadRequest",
        "Http",
        "Server",
        "Network",
        "Decode",
        "Stream",
        "Cancelled",
        "Internal"
    };

    QtMocHelpers::UintData qt_methods {
    };
    QtMocHelpers::UintData qt_properties {
        // property 'kind'
        QtMocHelpers::PropertyData<enum Kind>(1, 0x80000000 | 2, QMC::DefaultPropertyFlags | QMC::EnumOrFlag),
        // property 'httpStatus'
        QtMocHelpers::PropertyData<int>(3, QMetaType::Int, QMC::DefaultPropertyFlags),
        // property 'message'
        QtMocHelpers::PropertyData<QString>(4, QMetaType::QString, QMC::DefaultPropertyFlags),
        // property 'userMessage'
        QtMocHelpers::PropertyData<QString>(5, QMetaType::QString, QMC::DefaultPropertyFlags),
        // property 'isError'
        QtMocHelpers::PropertyData<bool>(6, QMetaType::Bool, QMC::DefaultPropertyFlags),
    };
    QtMocHelpers::UintData qt_enums {
        // enum 'Kind'
        QtMocHelpers::EnumData<enum Kind>(2, 2, QMC::EnumFlags{}).add({
            {    7, Kind::None },
            {    8, Kind::Unauthenticated },
            {    9, Kind::Forbidden },
            {   10, Kind::NotFound },
            {   11, Kind::Conflict },
            {   12, Kind::RateLimited },
            {   13, Kind::Validation },
            {   14, Kind::BadRequest },
            {   15, Kind::Http },
            {   16, Kind::Server },
            {   17, Kind::Network },
            {   18, Kind::Decode },
            {   19, Kind::Stream },
            {   20, Kind::Cancelled },
            {   21, Kind::Internal },
        }),
    };
    return QtMocHelpers::metaObjectData<Error, qt_meta_tag_ZN4Taos5ErrorE_t>(QMC::PropertyAccessInStaticMetaCall, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::Error::staticMetaObject = { {
    nullptr,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos5ErrorE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos5ErrorE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos5ErrorE_t>.metaTypes,
    nullptr
} };

void Taos::Error::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = reinterpret_cast<Error *>(_o);
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<enum Kind*>(_v) = _t->kind(); break;
        case 1: *reinterpret_cast<int*>(_v) = _t->httpStatus(); break;
        case 2: *reinterpret_cast<QString*>(_v) = _t->message(); break;
        case 3: *reinterpret_cast<QString*>(_v) = _t->userMessage(); break;
        case 4: *reinterpret_cast<bool*>(_v) = _t->isError(); break;
        default: break;
        }
    }
}
QT_WARNING_POP
