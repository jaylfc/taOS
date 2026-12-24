/****************************************************************************
** Meta object code from reading C++ file 'chatengine.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../native/apps/messages/chatengine.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'chatengine.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN4Taos8Messages10ChatEngineE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::Messages::ChatEngine::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos8Messages10ChatEngineE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::Messages::ChatEngine",
        "runningChanged",
        "",
        "windowActiveChanged",
        "selectedChanged",
        "channelsChanged",
        "messagesStateChanged",
        "liveChanged",
        "typingChanged",
        "sendErrorChanged",
        "userChanged",
        "stallChanged",
        "messageAppended",
        "own",
        "incomingMessage",
        "author",
        "text",
        "conversationLoaded",
        "olderLoaded",
        "count",
        "openChannel",
        "id",
        "openAgent",
        "name",
        "applyArguments",
        "args",
        "send",
        "retry",
        "localId",
        "discard",
        "loadOlder",
        "reloadMessages",
        "refresh",
        "markRead",
        "noteTyping",
        "toggleSection",
        "section",
        "mentionCandidates",
        "cursor",
        "mentionAtIndex",
        "insertMention",
        "slug",
        "searchChannels",
        "QVariantList",
        "query",
        "draft",
        "channelId",
        "setDraft",
        "copyText",
        "openLink",
        "url",
        "clearSendError",
        "running",
        "windowActive",
        "channels",
        "messages",
        "selectedId",
        "selectedName",
        "selectedType",
        "selectedTopic",
        "selectedMembers",
        "channelsLoaded",
        "channelsLoading",
        "channelsError",
        "messagesLoading",
        "messagesError",
        "hasOlder",
        "loadingOlder",
        "live",
        "typingText",
        "sendError",
        "totalUnread",
        "currentUserId",
        "stallText",
        "stalled"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'runningChanged'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'windowActiveChanged'
        QtMocHelpers::SignalData<void()>(3, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'selectedChanged'
        QtMocHelpers::SignalData<void()>(4, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'channelsChanged'
        QtMocHelpers::SignalData<void()>(5, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'messagesStateChanged'
        QtMocHelpers::SignalData<void()>(6, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'liveChanged'
        QtMocHelpers::SignalData<void()>(7, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'typingChanged'
        QtMocHelpers::SignalData<void()>(8, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'sendErrorChanged'
        QtMocHelpers::SignalData<void()>(9, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'userChanged'
        QtMocHelpers::SignalData<void()>(10, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'stallChanged'
        QtMocHelpers::SignalData<void()>(11, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'messageAppended'
        QtMocHelpers::SignalData<void(bool)>(12, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::Bool, 13 },
        }}),
        // Signal 'incomingMessage'
        QtMocHelpers::SignalData<void(const QString &, const QString &)>(14, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 15 }, { QMetaType::QString, 16 },
        }}),
        // Signal 'conversationLoaded'
        QtMocHelpers::SignalData<void()>(17, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'olderLoaded'
        QtMocHelpers::SignalData<void(int)>(18, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::Int, 19 },
        }}),
        // Method 'openChannel'
        QtMocHelpers::MethodData<void(const QString &)>(20, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 21 },
        }}),
        // Method 'openAgent'
        QtMocHelpers::MethodData<void(const QString &)>(22, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 23 },
        }}),
        // Method 'applyArguments'
        QtMocHelpers::MethodData<void(const QStringList &)>(24, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QStringList, 25 },
        }}),
        // Method 'send'
        QtMocHelpers::MethodData<void(const QString &)>(26, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 16 },
        }}),
        // Method 'retry'
        QtMocHelpers::MethodData<void(const QString &)>(27, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 28 },
        }}),
        // Method 'discard'
        QtMocHelpers::MethodData<void(const QString &)>(29, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 28 },
        }}),
        // Method 'loadOlder'
        QtMocHelpers::MethodData<void()>(30, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'reloadMessages'
        QtMocHelpers::MethodData<void()>(31, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'refresh'
        QtMocHelpers::MethodData<void()>(32, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'markRead'
        QtMocHelpers::MethodData<void()>(33, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'noteTyping'
        QtMocHelpers::MethodData<void()>(34, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'toggleSection'
        QtMocHelpers::MethodData<void(const QString &)>(35, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 36 },
        }}),
        // Method 'mentionCandidates'
        QtMocHelpers::MethodData<QStringList(const QString &, int) const>(37, 2, QMC::AccessPublic, QMetaType::QStringList, {{
            { QMetaType::QString, 16 }, { QMetaType::Int, 38 },
        }}),
        // Method 'mentionAtIndex'
        QtMocHelpers::MethodData<int(const QString &, int) const>(39, 2, QMC::AccessPublic, QMetaType::Int, {{
            { QMetaType::QString, 16 }, { QMetaType::Int, 38 },
        }}),
        // Method 'insertMention'
        QtMocHelpers::MethodData<QString(const QString &, int, const QString &) const>(40, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::QString, 16 }, { QMetaType::Int, 38 }, { QMetaType::QString, 41 },
        }}),
        // Method 'searchChannels'
        QtMocHelpers::MethodData<QVariantList(const QString &) const>(42, 2, QMC::AccessPublic, 0x80000000 | 43, {{
            { QMetaType::QString, 44 },
        }}),
        // Method 'draft'
        QtMocHelpers::MethodData<QString(const QString &) const>(45, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::QString, 46 },
        }}),
        // Method 'setDraft'
        QtMocHelpers::MethodData<void(const QString &, const QString &)>(47, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 46 }, { QMetaType::QString, 16 },
        }}),
        // Method 'copyText'
        QtMocHelpers::MethodData<void(const QString &) const>(48, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 16 },
        }}),
        // Method 'openLink'
        QtMocHelpers::MethodData<void(const QString &) const>(49, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 50 },
        }}),
        // Method 'clearSendError'
        QtMocHelpers::MethodData<void()>(51, 2, QMC::AccessPublic, QMetaType::Void),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'running'
        QtMocHelpers::PropertyData<bool>(52, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 0),
        // property 'windowActive'
        QtMocHelpers::PropertyData<bool>(53, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 1),
        // property 'channels'
        QtMocHelpers::PropertyData<QObject*>(54, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'messages'
        QtMocHelpers::PropertyData<QObject*>(55, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'selectedId'
        QtMocHelpers::PropertyData<QString>(56, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'selectedName'
        QtMocHelpers::PropertyData<QString>(57, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'selectedType'
        QtMocHelpers::PropertyData<QString>(58, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'selectedTopic'
        QtMocHelpers::PropertyData<QString>(59, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'selectedMembers'
        QtMocHelpers::PropertyData<QStringList>(60, QMetaType::QStringList, QMC::DefaultPropertyFlags, 2),
        // property 'channelsLoaded'
        QtMocHelpers::PropertyData<bool>(61, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'channelsLoading'
        QtMocHelpers::PropertyData<bool>(62, QMetaType::Bool, QMC::DefaultPropertyFlags, 3),
        // property 'channelsError'
        QtMocHelpers::PropertyData<QString>(63, QMetaType::QString, QMC::DefaultPropertyFlags, 3),
        // property 'messagesLoading'
        QtMocHelpers::PropertyData<bool>(64, QMetaType::Bool, QMC::DefaultPropertyFlags, 4),
        // property 'messagesError'
        QtMocHelpers::PropertyData<QString>(65, QMetaType::QString, QMC::DefaultPropertyFlags, 4),
        // property 'hasOlder'
        QtMocHelpers::PropertyData<bool>(66, QMetaType::Bool, QMC::DefaultPropertyFlags, 4),
        // property 'loadingOlder'
        QtMocHelpers::PropertyData<bool>(67, QMetaType::Bool, QMC::DefaultPropertyFlags, 4),
        // property 'live'
        QtMocHelpers::PropertyData<bool>(68, QMetaType::Bool, QMC::DefaultPropertyFlags, 5),
        // property 'typingText'
        QtMocHelpers::PropertyData<QString>(69, QMetaType::QString, QMC::DefaultPropertyFlags, 6),
        // property 'sendError'
        QtMocHelpers::PropertyData<QString>(70, QMetaType::QString, QMC::DefaultPropertyFlags, 7),
        // property 'totalUnread'
        QtMocHelpers::PropertyData<int>(71, QMetaType::Int, QMC::DefaultPropertyFlags, 3),
        // property 'currentUserId'
        QtMocHelpers::PropertyData<QString>(72, QMetaType::QString, QMC::DefaultPropertyFlags, 8),
        // property 'stallText'
        QtMocHelpers::PropertyData<QString>(73, QMetaType::QString, QMC::DefaultPropertyFlags, 9),
        // property 'stalled'
        QtMocHelpers::PropertyData<bool>(74, QMetaType::Bool, QMC::DefaultPropertyFlags, 9),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<ChatEngine, qt_meta_tag_ZN4Taos8Messages10ChatEngineE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::Messages::ChatEngine::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos8Messages10ChatEngineE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos8Messages10ChatEngineE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos8Messages10ChatEngineE_t>.metaTypes,
    nullptr
} };

void Taos::Messages::ChatEngine::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<ChatEngine *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->runningChanged(); break;
        case 1: _t->windowActiveChanged(); break;
        case 2: _t->selectedChanged(); break;
        case 3: _t->channelsChanged(); break;
        case 4: _t->messagesStateChanged(); break;
        case 5: _t->liveChanged(); break;
        case 6: _t->typingChanged(); break;
        case 7: _t->sendErrorChanged(); break;
        case 8: _t->userChanged(); break;
        case 9: _t->stallChanged(); break;
        case 10: _t->messageAppended((*reinterpret_cast<std::add_pointer_t<bool>>(_a[1]))); break;
        case 11: _t->incomingMessage((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        case 12: _t->conversationLoaded(); break;
        case 13: _t->olderLoaded((*reinterpret_cast<std::add_pointer_t<int>>(_a[1]))); break;
        case 14: _t->openChannel((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 15: _t->openAgent((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 16: _t->applyArguments((*reinterpret_cast<std::add_pointer_t<QStringList>>(_a[1]))); break;
        case 17: _t->send((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 18: _t->retry((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 19: _t->discard((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 20: _t->loadOlder(); break;
        case 21: _t->reloadMessages(); break;
        case 22: _t->refresh(); break;
        case 23: _t->markRead(); break;
        case 24: _t->noteTyping(); break;
        case 25: _t->toggleSection((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 26: { QStringList _r = _t->mentionCandidates((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<int>>(_a[2])));
            if (_a[0]) *reinterpret_cast<QStringList*>(_a[0]) = std::move(_r); }  break;
        case 27: { int _r = _t->mentionAtIndex((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<int>>(_a[2])));
            if (_a[0]) *reinterpret_cast<int*>(_a[0]) = std::move(_r); }  break;
        case 28: { QString _r = _t->insertMention((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<int>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[3])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 29: { QVariantList _r = _t->searchChannels((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 30: { QString _r = _t->draft((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 31: _t->setDraft((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        case 32: _t->copyText((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 33: _t->openLink((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 34: _t->clearSendError(); break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::runningChanged, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::windowActiveChanged, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::selectedChanged, 2))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::channelsChanged, 3))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::messagesStateChanged, 4))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::liveChanged, 5))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::typingChanged, 6))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::sendErrorChanged, 7))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::userChanged, 8))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::stallChanged, 9))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)(bool )>(_a, &ChatEngine::messageAppended, 10))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)(const QString & , const QString & )>(_a, &ChatEngine::incomingMessage, 11))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)()>(_a, &ChatEngine::conversationLoaded, 12))
            return;
        if (QtMocHelpers::indexOfMethod<void (ChatEngine::*)(int )>(_a, &ChatEngine::olderLoaded, 13))
            return;
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<bool*>(_v) = _t->running(); break;
        case 1: *reinterpret_cast<bool*>(_v) = _t->windowActive(); break;
        case 2: *reinterpret_cast<QObject**>(_v) = _t->channelsObject(); break;
        case 3: *reinterpret_cast<QObject**>(_v) = _t->messagesObject(); break;
        case 4: *reinterpret_cast<QString*>(_v) = _t->selectedId(); break;
        case 5: *reinterpret_cast<QString*>(_v) = _t->selectedName(); break;
        case 6: *reinterpret_cast<QString*>(_v) = _t->selectedType(); break;
        case 7: *reinterpret_cast<QString*>(_v) = _t->selectedTopic(); break;
        case 8: *reinterpret_cast<QStringList*>(_v) = _t->selectedMembers(); break;
        case 9: *reinterpret_cast<bool*>(_v) = _t->channelsLoaded(); break;
        case 10: *reinterpret_cast<bool*>(_v) = _t->channelsLoading(); break;
        case 11: *reinterpret_cast<QString*>(_v) = _t->channelsError(); break;
        case 12: *reinterpret_cast<bool*>(_v) = _t->messagesLoading(); break;
        case 13: *reinterpret_cast<QString*>(_v) = _t->messagesError(); break;
        case 14: *reinterpret_cast<bool*>(_v) = _t->hasOlder(); break;
        case 15: *reinterpret_cast<bool*>(_v) = _t->loadingOlder(); break;
        case 16: *reinterpret_cast<bool*>(_v) = _t->live(); break;
        case 17: *reinterpret_cast<QString*>(_v) = _t->typingText(); break;
        case 18: *reinterpret_cast<QString*>(_v) = _t->sendError(); break;
        case 19: *reinterpret_cast<int*>(_v) = _t->totalUnread(); break;
        case 20: *reinterpret_cast<QString*>(_v) = _t->currentUserId(); break;
        case 21: *reinterpret_cast<QString*>(_v) = _t->stallText(); break;
        case 22: *reinterpret_cast<bool*>(_v) = _t->stalled(); break;
        default: break;
        }
    }
    if (_c == QMetaObject::WriteProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: _t->setRunning(*reinterpret_cast<bool*>(_v)); break;
        case 1: _t->setWindowActive(*reinterpret_cast<bool*>(_v)); break;
        default: break;
        }
    }
}

const QMetaObject *Taos::Messages::ChatEngine::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::Messages::ChatEngine::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos8Messages10ChatEngineE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Taos::Messages::ChatEngine::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QObject::qt_metacall(_c, _id, _a);
    if (_id < 0)
        return _id;
    if (_c == QMetaObject::InvokeMetaMethod) {
        if (_id < 35)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 35;
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        if (_id < 35)
            *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType();
        _id -= 35;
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
void Taos::Messages::ChatEngine::runningChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}

// SIGNAL 1
void Taos::Messages::ChatEngine::windowActiveChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void Taos::Messages::ChatEngine::selectedChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}

// SIGNAL 3
void Taos::Messages::ChatEngine::channelsChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 3, nullptr);
}

// SIGNAL 4
void Taos::Messages::ChatEngine::messagesStateChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 4, nullptr);
}

// SIGNAL 5
void Taos::Messages::ChatEngine::liveChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 5, nullptr);
}

// SIGNAL 6
void Taos::Messages::ChatEngine::typingChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 6, nullptr);
}

// SIGNAL 7
void Taos::Messages::ChatEngine::sendErrorChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 7, nullptr);
}

// SIGNAL 8
void Taos::Messages::ChatEngine::userChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 8, nullptr);
}

// SIGNAL 9
void Taos::Messages::ChatEngine::stallChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 9, nullptr);
}

// SIGNAL 10
void Taos::Messages::ChatEngine::messageAppended(bool _t1)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 10, nullptr, _t1);
}

// SIGNAL 11
void Taos::Messages::ChatEngine::incomingMessage(const QString & _t1, const QString & _t2)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 11, nullptr, _t1, _t2);
}

// SIGNAL 12
void Taos::Messages::ChatEngine::conversationLoaded()
{
    QMetaObject::activate(this, &staticMetaObject, 12, nullptr);
}

// SIGNAL 13
void Taos::Messages::ChatEngine::olderLoaded(int _t1)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 13, nullptr, _t1);
}
QT_WARNING_POP
