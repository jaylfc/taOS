/****************************************************************************
** Meta object code from reading C++ file 'boardengine.h'
**
** Created by: The Qt Meta Object Compiler version 69 (Qt 6.12.0)
**
** WARNING! All changes made in this file will be lost!
*****************************************************************************/

#include "../../../../native/apps/projects/src/boardengine.h"
#include <QtCore/qmetatype.h>

#include <QtCore/qtmochelpers.h>

#include <memory>


#include <QtCore/qxptype_traits.h>
#if !defined(Q_MOC_OUTPUT_REVISION)
#error "The header file 'boardengine.h' doesn't include <QObject>."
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
struct qt_meta_tag_ZN4Taos11ProjectsApp11BoardEngineE_t {};
} // unnamed namespace

template <> constexpr inline auto Taos::ProjectsApp::BoardEngine::qt_create_metaobjectdata<qt_meta_tag_ZN4Taos11ProjectsApp11BoardEngineE_t>()
{
    namespace QMC = QtMocConstants;
    QtMocHelpers::StringRefStorage qt_stringData {
        "Taos::ProjectsApp::BoardEngine",
        "runningChanged",
        "",
        "windowActiveChanged",
        "projectChanged",
        "selectedChanged",
        "viewChanged",
        "stateChanged",
        "liveChanged",
        "changedAwayChanged",
        "countsChanged",
        "filtersChanged",
        "choicesChanged",
        "userChanged",
        "detailChanged",
        "actionErrorChanged",
        "editingChanged",
        "cardCreated",
        "id",
        "actionRefused",
        "text",
        "editedElsewhere",
        "title",
        "body",
        "announce",
        "selectProject",
        "selectCard",
        "clearSelection",
        "refresh",
        "adoptProject",
        "QVariantMap",
        "project",
        "loadMoreDone",
        "neighbor",
        "direction",
        "firstCardId",
        "columnList",
        "QVariantList",
        "modelFor",
        "columnId",
        "countFor",
        "moveOptionsFor",
        "cardInfo",
        "jumpMatches",
        "query",
        "markdownHtml",
        "md",
        "claim",
        "release",
        "close",
        "reopen",
        "moveCard",
        "createCard",
        "labels",
        "priority",
        "updateCard",
        "patch",
        "addComment",
        "addChecklistItem",
        "clearActionError",
        "dismissChangedAway",
        "clearCache",
        "applyArguments",
        "args",
        "takeStartupFlags",
        "setSearch",
        "toggleAssignee",
        "toggleLabel",
        "togglePriority",
        "p",
        "clearFilters",
        "running",
        "windowActive",
        "projects",
        "readyModel",
        "progressModel",
        "doneModel",
        "trayModel",
        "lanes",
        "selectedProjectId",
        "selectedProjectName",
        "myWork",
        "selectedCardId",
        "selected",
        "viewMode",
        "groupBy",
        "state",
        "loading",
        "live",
        "reconnecting",
        "stale",
        "staleSince",
        "errorText",
        "actionsEnabled",
        "changedAway",
        "readyCount",
        "progressCount",
        "doneCount",
        "doneShown",
        "trayCount",
        "quarantinedCount",
        "parkedCount",
        "totalCount",
        "filterSearch",
        "activeFilterCount",
        "filterAssignees",
        "filterLabels",
        "filterPriorities",
        "assigneeChoices",
        "labelChoices",
        "currentUserId",
        "detailLoading",
        "comments",
        "checklist",
        "activity",
        "ancestry",
        "children",
        "actionError",
        "editingCardId"
    };

    QtMocHelpers::UintData qt_methods {
        // Signal 'runningChanged'
        QtMocHelpers::SignalData<void()>(1, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'windowActiveChanged'
        QtMocHelpers::SignalData<void()>(3, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'projectChanged'
        QtMocHelpers::SignalData<void()>(4, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'selectedChanged'
        QtMocHelpers::SignalData<void()>(5, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'viewChanged'
        QtMocHelpers::SignalData<void()>(6, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'stateChanged'
        QtMocHelpers::SignalData<void()>(7, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'liveChanged'
        QtMocHelpers::SignalData<void()>(8, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'changedAwayChanged'
        QtMocHelpers::SignalData<void()>(9, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'countsChanged'
        QtMocHelpers::SignalData<void()>(10, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'filtersChanged'
        QtMocHelpers::SignalData<void()>(11, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'choicesChanged'
        QtMocHelpers::SignalData<void()>(12, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'userChanged'
        QtMocHelpers::SignalData<void()>(13, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'detailChanged'
        QtMocHelpers::SignalData<void()>(14, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'actionErrorChanged'
        QtMocHelpers::SignalData<void()>(15, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'editingChanged'
        QtMocHelpers::SignalData<void()>(16, 2, QMC::AccessPublic, QMetaType::Void),
        // Signal 'cardCreated'
        QtMocHelpers::SignalData<void(const QString &)>(17, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Signal 'actionRefused'
        QtMocHelpers::SignalData<void(const QString &, const QString &)>(19, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 }, { QMetaType::QString, 20 },
        }}),
        // Signal 'editedElsewhere'
        QtMocHelpers::SignalData<void(const QString &, const QString &, const QString &)>(21, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 }, { QMetaType::QString, 22 }, { QMetaType::QString, 23 },
        }}),
        // Signal 'announce'
        QtMocHelpers::SignalData<void(const QString &)>(24, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 20 },
        }}),
        // Method 'selectProject'
        QtMocHelpers::MethodData<void(const QString &)>(25, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'selectCard'
        QtMocHelpers::MethodData<void(const QString &)>(26, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'clearSelection'
        QtMocHelpers::MethodData<void()>(27, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'refresh'
        QtMocHelpers::MethodData<void()>(28, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'adoptProject'
        QtMocHelpers::MethodData<void(const QVariantMap &)>(29, 2, QMC::AccessPublic, QMetaType::Void, {{
            { 0x80000000 | 30, 31 },
        }}),
        // Method 'loadMoreDone'
        QtMocHelpers::MethodData<void()>(32, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'neighbor'
        QtMocHelpers::MethodData<QString(const QString &, const QString &) const>(33, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::QString, 18 }, { QMetaType::QString, 34 },
        }}),
        // Method 'firstCardId'
        QtMocHelpers::MethodData<QString() const>(35, 2, QMC::AccessPublic, QMetaType::QString),
        // Method 'columnList'
        QtMocHelpers::MethodData<QVariantList() const>(36, 2, QMC::AccessPublic, 0x80000000 | 37),
        // Method 'modelFor'
        QtMocHelpers::MethodData<QObject *(const QString &)>(38, 2, QMC::AccessPublic, QMetaType::QObjectStar, {{
            { QMetaType::QString, 39 },
        }}),
        // Method 'countFor'
        QtMocHelpers::MethodData<int(const QString &) const>(40, 2, QMC::AccessPublic, QMetaType::Int, {{
            { QMetaType::QString, 39 },
        }}),
        // Method 'moveOptionsFor'
        QtMocHelpers::MethodData<QVariantList(const QString &) const>(41, 2, QMC::AccessPublic, 0x80000000 | 37, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'cardInfo'
        QtMocHelpers::MethodData<QVariantMap(const QString &) const>(42, 2, QMC::AccessPublic, 0x80000000 | 30, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'jumpMatches'
        QtMocHelpers::MethodData<QVariantList(const QString &) const>(43, 2, QMC::AccessPublic, 0x80000000 | 37, {{
            { QMetaType::QString, 44 },
        }}),
        // Method 'markdownHtml'
        QtMocHelpers::MethodData<QString(const QString &) const>(45, 2, QMC::AccessPublic, QMetaType::QString, {{
            { QMetaType::QString, 46 },
        }}),
        // Method 'claim'
        QtMocHelpers::MethodData<void(const QString &)>(47, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'release'
        QtMocHelpers::MethodData<void(const QString &)>(48, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'close'
        QtMocHelpers::MethodData<void(const QString &)>(49, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'reopen'
        QtMocHelpers::MethodData<void(const QString &)>(50, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'moveCard'
        QtMocHelpers::MethodData<void(const QString &, const QString &)>(51, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 }, { QMetaType::QString, 39 },
        }}),
        // Method 'createCard'
        QtMocHelpers::MethodData<void(const QString &, const QString &, const QStringList &, int)>(52, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 22 }, { QMetaType::QString, 23 }, { QMetaType::QStringList, 53 }, { QMetaType::Int, 54 },
        }}),
        // Method 'createCard'
        QtMocHelpers::MethodData<void(const QString &, const QString &, const QStringList &)>(52, 2, QMC::AccessPublic | QMC::MethodCloned, QMetaType::Void, {{
            { QMetaType::QString, 22 }, { QMetaType::QString, 23 }, { QMetaType::QStringList, 53 },
        }}),
        // Method 'createCard'
        QtMocHelpers::MethodData<void(const QString &, const QString &)>(52, 2, QMC::AccessPublic | QMC::MethodCloned, QMetaType::Void, {{
            { QMetaType::QString, 22 }, { QMetaType::QString, 23 },
        }}),
        // Method 'createCard'
        QtMocHelpers::MethodData<void(const QString &)>(52, 2, QMC::AccessPublic | QMC::MethodCloned, QMetaType::Void, {{
            { QMetaType::QString, 22 },
        }}),
        // Method 'updateCard'
        QtMocHelpers::MethodData<void(const QString &, const QVariantMap &)>(55, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 }, { 0x80000000 | 30, 56 },
        }}),
        // Method 'addComment'
        QtMocHelpers::MethodData<void(const QString &)>(57, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 20 },
        }}),
        // Method 'addChecklistItem'
        QtMocHelpers::MethodData<void(const QString &)>(58, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 20 },
        }}),
        // Method 'clearActionError'
        QtMocHelpers::MethodData<void()>(59, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'dismissChangedAway'
        QtMocHelpers::MethodData<void()>(60, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'clearCache'
        QtMocHelpers::MethodData<void()>(61, 2, QMC::AccessPublic, QMetaType::Void),
        // Method 'applyArguments'
        QtMocHelpers::MethodData<void(const QStringList &)>(62, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QStringList, 63 },
        }}),
        // Method 'takeStartupFlags'
        QtMocHelpers::MethodData<QStringList()>(64, 2, QMC::AccessPublic, QMetaType::QStringList),
        // Method 'setSearch'
        QtMocHelpers::MethodData<void(const QString &)>(65, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 20 },
        }}),
        // Method 'toggleAssignee'
        QtMocHelpers::MethodData<void(const QString &)>(66, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'toggleLabel'
        QtMocHelpers::MethodData<void(const QString &)>(67, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::QString, 18 },
        }}),
        // Method 'togglePriority'
        QtMocHelpers::MethodData<void(int)>(68, 2, QMC::AccessPublic, QMetaType::Void, {{
            { QMetaType::Int, 69 },
        }}),
        // Method 'clearFilters'
        QtMocHelpers::MethodData<void()>(70, 2, QMC::AccessPublic, QMetaType::Void),
    };
    QtMocHelpers::UintData qt_properties {
        // property 'running'
        QtMocHelpers::PropertyData<bool>(71, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 0),
        // property 'windowActive'
        QtMocHelpers::PropertyData<bool>(72, QMetaType::Bool, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 1),
        // property 'projects'
        QtMocHelpers::PropertyData<QObject*>(73, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'readyModel'
        QtMocHelpers::PropertyData<QObject*>(74, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'progressModel'
        QtMocHelpers::PropertyData<QObject*>(75, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'doneModel'
        QtMocHelpers::PropertyData<QObject*>(76, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'trayModel'
        QtMocHelpers::PropertyData<QObject*>(77, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'lanes'
        QtMocHelpers::PropertyData<QObject*>(78, QMetaType::QObjectStar, QMC::DefaultPropertyFlags | QMC::Constant),
        // property 'selectedProjectId'
        QtMocHelpers::PropertyData<QString>(79, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'selectedProjectName'
        QtMocHelpers::PropertyData<QString>(80, QMetaType::QString, QMC::DefaultPropertyFlags, 2),
        // property 'myWork'
        QtMocHelpers::PropertyData<bool>(81, QMetaType::Bool, QMC::DefaultPropertyFlags, 2),
        // property 'selectedCardId'
        QtMocHelpers::PropertyData<QString>(82, QMetaType::QString, QMC::DefaultPropertyFlags, 3),
        // property 'selected'
        QtMocHelpers::PropertyData<QVariantMap>(83, 0x80000000 | 30, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 3),
        // property 'viewMode'
        QtMocHelpers::PropertyData<QString>(84, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 4),
        // property 'groupBy'
        QtMocHelpers::PropertyData<QString>(85, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 4),
        // property 'state'
        QtMocHelpers::PropertyData<QString>(86, QMetaType::QString, QMC::DefaultPropertyFlags, 5),
        // property 'loading'
        QtMocHelpers::PropertyData<bool>(87, QMetaType::Bool, QMC::DefaultPropertyFlags, 5),
        // property 'live'
        QtMocHelpers::PropertyData<bool>(88, QMetaType::Bool, QMC::DefaultPropertyFlags, 6),
        // property 'reconnecting'
        QtMocHelpers::PropertyData<bool>(89, QMetaType::Bool, QMC::DefaultPropertyFlags, 6),
        // property 'stale'
        QtMocHelpers::PropertyData<bool>(90, QMetaType::Bool, QMC::DefaultPropertyFlags, 5),
        // property 'staleSince'
        QtMocHelpers::PropertyData<QString>(91, QMetaType::QString, QMC::DefaultPropertyFlags, 5),
        // property 'errorText'
        QtMocHelpers::PropertyData<QString>(92, QMetaType::QString, QMC::DefaultPropertyFlags, 5),
        // property 'actionsEnabled'
        QtMocHelpers::PropertyData<bool>(93, QMetaType::Bool, QMC::DefaultPropertyFlags, 5),
        // property 'changedAway'
        QtMocHelpers::PropertyData<int>(94, QMetaType::Int, QMC::DefaultPropertyFlags, 7),
        // property 'readyCount'
        QtMocHelpers::PropertyData<int>(95, QMetaType::Int, QMC::DefaultPropertyFlags, 8),
        // property 'progressCount'
        QtMocHelpers::PropertyData<int>(96, QMetaType::Int, QMC::DefaultPropertyFlags, 8),
        // property 'doneCount'
        QtMocHelpers::PropertyData<int>(97, QMetaType::Int, QMC::DefaultPropertyFlags, 8),
        // property 'doneShown'
        QtMocHelpers::PropertyData<int>(98, QMetaType::Int, QMC::DefaultPropertyFlags, 8),
        // property 'trayCount'
        QtMocHelpers::PropertyData<int>(99, QMetaType::Int, QMC::DefaultPropertyFlags, 8),
        // property 'quarantinedCount'
        QtMocHelpers::PropertyData<int>(100, QMetaType::Int, QMC::DefaultPropertyFlags, 8),
        // property 'parkedCount'
        QtMocHelpers::PropertyData<int>(101, QMetaType::Int, QMC::DefaultPropertyFlags, 8),
        // property 'totalCount'
        QtMocHelpers::PropertyData<int>(102, QMetaType::Int, QMC::DefaultPropertyFlags, 8),
        // property 'filterSearch'
        QtMocHelpers::PropertyData<QString>(103, QMetaType::QString, QMC::DefaultPropertyFlags, 9),
        // property 'activeFilterCount'
        QtMocHelpers::PropertyData<int>(104, QMetaType::Int, QMC::DefaultPropertyFlags, 9),
        // property 'filterAssignees'
        QtMocHelpers::PropertyData<QStringList>(105, QMetaType::QStringList, QMC::DefaultPropertyFlags, 9),
        // property 'filterLabels'
        QtMocHelpers::PropertyData<QStringList>(106, QMetaType::QStringList, QMC::DefaultPropertyFlags, 9),
        // property 'filterPriorities'
        QtMocHelpers::PropertyData<QVariantList>(107, 0x80000000 | 37, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 9),
        // property 'assigneeChoices'
        QtMocHelpers::PropertyData<QVariantList>(108, 0x80000000 | 37, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 10),
        // property 'labelChoices'
        QtMocHelpers::PropertyData<QVariantList>(109, 0x80000000 | 37, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 10),
        // property 'currentUserId'
        QtMocHelpers::PropertyData<QString>(110, QMetaType::QString, QMC::DefaultPropertyFlags, 11),
        // property 'detailLoading'
        QtMocHelpers::PropertyData<bool>(111, QMetaType::Bool, QMC::DefaultPropertyFlags, 12),
        // property 'comments'
        QtMocHelpers::PropertyData<QVariantList>(112, 0x80000000 | 37, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 12),
        // property 'checklist'
        QtMocHelpers::PropertyData<QVariantList>(113, 0x80000000 | 37, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 12),
        // property 'activity'
        QtMocHelpers::PropertyData<QVariantList>(114, 0x80000000 | 37, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 12),
        // property 'ancestry'
        QtMocHelpers::PropertyData<QVariantList>(115, 0x80000000 | 37, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 12),
        // property 'children'
        QtMocHelpers::PropertyData<QVariantList>(116, 0x80000000 | 37, QMC::DefaultPropertyFlags | QMC::EnumOrFlag, 12),
        // property 'actionError'
        QtMocHelpers::PropertyData<QString>(117, QMetaType::QString, QMC::DefaultPropertyFlags, 13),
        // property 'editingCardId'
        QtMocHelpers::PropertyData<QString>(118, QMetaType::QString, QMC::DefaultPropertyFlags | QMC::Writable | QMC::StdCppSet, 14),
    };
    QtMocHelpers::UintData qt_enums {
    };
    return QtMocHelpers::metaObjectData<BoardEngine, qt_meta_tag_ZN4Taos11ProjectsApp11BoardEngineE_t>(QMC::MetaObjectFlag{}, qt_stringData,
            qt_methods, qt_properties, qt_enums);
}
Q_CONSTINIT const QMetaObject Taos::ProjectsApp::BoardEngine::staticMetaObject = { {
    QMetaObject::SuperData::link<QObject::staticMetaObject>(),
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp11BoardEngineE_t>.stringdata,
    qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp11BoardEngineE_t>.data,
    qt_static_metacall,
    nullptr,
    qt_staticMetaObjectRelocatingContent<qt_meta_tag_ZN4Taos11ProjectsApp11BoardEngineE_t>.metaTypes,
    nullptr
} };

void Taos::ProjectsApp::BoardEngine::qt_static_metacall(QObject *_o, QMetaObject::Call _c, int _id, void **_a)
{
    auto *_t = static_cast<BoardEngine *>(_o);
    if (_c == QMetaObject::InvokeMetaMethod) {
        switch (_id) {
        case 0: _t->runningChanged(); break;
        case 1: _t->windowActiveChanged(); break;
        case 2: _t->projectChanged(); break;
        case 3: _t->selectedChanged(); break;
        case 4: _t->viewChanged(); break;
        case 5: _t->stateChanged(); break;
        case 6: _t->liveChanged(); break;
        case 7: _t->changedAwayChanged(); break;
        case 8: _t->countsChanged(); break;
        case 9: _t->filtersChanged(); break;
        case 10: _t->choicesChanged(); break;
        case 11: _t->userChanged(); break;
        case 12: _t->detailChanged(); break;
        case 13: _t->actionErrorChanged(); break;
        case 14: _t->editingChanged(); break;
        case 15: _t->cardCreated((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 16: _t->actionRefused((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        case 17: _t->editedElsewhere((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[3]))); break;
        case 18: _t->announce((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 19: _t->selectProject((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 20: _t->selectCard((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 21: _t->clearSelection(); break;
        case 22: _t->refresh(); break;
        case 23: _t->adoptProject((*reinterpret_cast<std::add_pointer_t<QVariantMap>>(_a[1]))); break;
        case 24: _t->loadMoreDone(); break;
        case 25: { QString _r = _t->neighbor((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 26: { QString _r = _t->firstCardId();
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 27: { QVariantList _r = _t->columnList();
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 28: { QObject* _r = _t->modelFor((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QObject**>(_a[0]) = std::move(_r); }  break;
        case 29: { int _r = _t->countFor((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<int*>(_a[0]) = std::move(_r); }  break;
        case 30: { QVariantList _r = _t->moveOptionsFor((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 31: { QVariantMap _r = _t->cardInfo((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantMap*>(_a[0]) = std::move(_r); }  break;
        case 32: { QVariantList _r = _t->jumpMatches((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QVariantList*>(_a[0]) = std::move(_r); }  break;
        case 33: { QString _r = _t->markdownHtml((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])));
            if (_a[0]) *reinterpret_cast<QString*>(_a[0]) = std::move(_r); }  break;
        case 34: _t->claim((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 35: _t->release((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 36: _t->close((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 37: _t->reopen((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 38: _t->moveCard((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        case 39: _t->createCard((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<QStringList>>(_a[3])),(*reinterpret_cast<std::add_pointer_t<int>>(_a[4]))); break;
        case 40: _t->createCard((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2])),(*reinterpret_cast<std::add_pointer_t<QStringList>>(_a[3]))); break;
        case 41: _t->createCard((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QString>>(_a[2]))); break;
        case 42: _t->createCard((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 43: _t->updateCard((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1])),(*reinterpret_cast<std::add_pointer_t<QVariantMap>>(_a[2]))); break;
        case 44: _t->addComment((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 45: _t->addChecklistItem((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 46: _t->clearActionError(); break;
        case 47: _t->dismissChangedAway(); break;
        case 48: _t->clearCache(); break;
        case 49: _t->applyArguments((*reinterpret_cast<std::add_pointer_t<QStringList>>(_a[1]))); break;
        case 50: { QStringList _r = _t->takeStartupFlags();
            if (_a[0]) *reinterpret_cast<QStringList*>(_a[0]) = std::move(_r); }  break;
        case 51: _t->setSearch((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 52: _t->toggleAssignee((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 53: _t->toggleLabel((*reinterpret_cast<std::add_pointer_t<QString>>(_a[1]))); break;
        case 54: _t->togglePriority((*reinterpret_cast<std::add_pointer_t<int>>(_a[1]))); break;
        case 55: _t->clearFilters(); break;
        default: ;
        }
    }
    if (_c == QMetaObject::IndexOfMethod) {
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::runningChanged, 0))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::windowActiveChanged, 1))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::projectChanged, 2))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::selectedChanged, 3))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::viewChanged, 4))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::stateChanged, 5))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::liveChanged, 6))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::changedAwayChanged, 7))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::countsChanged, 8))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::filtersChanged, 9))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::choicesChanged, 10))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::userChanged, 11))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::detailChanged, 12))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::actionErrorChanged, 13))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)()>(_a, &BoardEngine::editingChanged, 14))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)(const QString & )>(_a, &BoardEngine::cardCreated, 15))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)(const QString & , const QString & )>(_a, &BoardEngine::actionRefused, 16))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)(const QString & , const QString & , const QString & )>(_a, &BoardEngine::editedElsewhere, 17))
            return;
        if (QtMocHelpers::indexOfMethod<void (BoardEngine::*)(const QString & )>(_a, &BoardEngine::announce, 18))
            return;
    }
    if (_c == QMetaObject::ReadProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: *reinterpret_cast<bool*>(_v) = _t->running(); break;
        case 1: *reinterpret_cast<bool*>(_v) = _t->windowActive(); break;
        case 2: *reinterpret_cast<QObject**>(_v) = _t->projectsObject(); break;
        case 3: *reinterpret_cast<QObject**>(_v) = _t->readyObject(); break;
        case 4: *reinterpret_cast<QObject**>(_v) = _t->progressObject(); break;
        case 5: *reinterpret_cast<QObject**>(_v) = _t->doneObject(); break;
        case 6: *reinterpret_cast<QObject**>(_v) = _t->trayObject(); break;
        case 7: *reinterpret_cast<QObject**>(_v) = _t->lanesObject(); break;
        case 8: *reinterpret_cast<QString*>(_v) = _t->selectedProjectId(); break;
        case 9: *reinterpret_cast<QString*>(_v) = _t->selectedProjectName(); break;
        case 10: *reinterpret_cast<bool*>(_v) = _t->myWork(); break;
        case 11: *reinterpret_cast<QString*>(_v) = _t->selectedCardId(); break;
        case 12: *reinterpret_cast<QVariantMap*>(_v) = _t->selected(); break;
        case 13: *reinterpret_cast<QString*>(_v) = _t->viewMode(); break;
        case 14: *reinterpret_cast<QString*>(_v) = _t->groupBy(); break;
        case 15: *reinterpret_cast<QString*>(_v) = _t->state(); break;
        case 16: *reinterpret_cast<bool*>(_v) = _t->loading(); break;
        case 17: *reinterpret_cast<bool*>(_v) = _t->live(); break;
        case 18: *reinterpret_cast<bool*>(_v) = _t->reconnecting(); break;
        case 19: *reinterpret_cast<bool*>(_v) = _t->stale(); break;
        case 20: *reinterpret_cast<QString*>(_v) = _t->staleSince(); break;
        case 21: *reinterpret_cast<QString*>(_v) = _t->errorText(); break;
        case 22: *reinterpret_cast<bool*>(_v) = _t->actionsEnabled(); break;
        case 23: *reinterpret_cast<int*>(_v) = _t->changedAway(); break;
        case 24: *reinterpret_cast<int*>(_v) = _t->readyCount(); break;
        case 25: *reinterpret_cast<int*>(_v) = _t->progressCount(); break;
        case 26: *reinterpret_cast<int*>(_v) = _t->doneCount(); break;
        case 27: *reinterpret_cast<int*>(_v) = _t->doneShown(); break;
        case 28: *reinterpret_cast<int*>(_v) = _t->trayCount(); break;
        case 29: *reinterpret_cast<int*>(_v) = _t->quarantinedCount(); break;
        case 30: *reinterpret_cast<int*>(_v) = _t->parkedCount(); break;
        case 31: *reinterpret_cast<int*>(_v) = _t->totalCount(); break;
        case 32: *reinterpret_cast<QString*>(_v) = _t->filterSearch(); break;
        case 33: *reinterpret_cast<int*>(_v) = _t->activeFilterCount(); break;
        case 34: *reinterpret_cast<QStringList*>(_v) = _t->filterAssignees(); break;
        case 35: *reinterpret_cast<QStringList*>(_v) = _t->filterLabels(); break;
        case 36: *reinterpret_cast<QVariantList*>(_v) = _t->filterPriorities(); break;
        case 37: *reinterpret_cast<QVariantList*>(_v) = _t->assigneeChoices(); break;
        case 38: *reinterpret_cast<QVariantList*>(_v) = _t->labelChoices(); break;
        case 39: *reinterpret_cast<QString*>(_v) = _t->currentUserId(); break;
        case 40: *reinterpret_cast<bool*>(_v) = _t->detailLoading(); break;
        case 41: *reinterpret_cast<QVariantList*>(_v) = _t->comments(); break;
        case 42: *reinterpret_cast<QVariantList*>(_v) = _t->checklist(); break;
        case 43: *reinterpret_cast<QVariantList*>(_v) = _t->activity(); break;
        case 44: *reinterpret_cast<QVariantList*>(_v) = _t->ancestry(); break;
        case 45: *reinterpret_cast<QVariantList*>(_v) = _t->children(); break;
        case 46: *reinterpret_cast<QString*>(_v) = _t->actionError(); break;
        case 47: *reinterpret_cast<QString*>(_v) = _t->editingCardId(); break;
        default: break;
        }
    }
    if (_c == QMetaObject::WriteProperty) {
        void *_v = _a[0];
        switch (_id) {
        case 0: _t->setRunning(*reinterpret_cast<bool*>(_v)); break;
        case 1: _t->setWindowActive(*reinterpret_cast<bool*>(_v)); break;
        case 13: _t->setViewMode(*reinterpret_cast<QString*>(_v)); break;
        case 14: _t->setGroupBy(*reinterpret_cast<QString*>(_v)); break;
        case 47: _t->setEditingCardId(*reinterpret_cast<QString*>(_v)); break;
        default: break;
        }
    }
}

const QMetaObject *Taos::ProjectsApp::BoardEngine::metaObject() const
{
    return QObject::d_ptr->metaObject ? QObject::d_ptr->dynamicMetaObject() : &staticMetaObject;
}

void *Taos::ProjectsApp::BoardEngine::qt_metacast(const char *_clname)
{
    if (!_clname) return nullptr;
    if (!strcmp(_clname, qt_staticMetaObjectStaticContent<qt_meta_tag_ZN4Taos11ProjectsApp11BoardEngineE_t>.strings))
        return static_cast<void*>(this);
    return QObject::qt_metacast(_clname);
}

int Taos::ProjectsApp::BoardEngine::qt_metacall(QMetaObject::Call _c, int _id, void **_a)
{
    _id = QObject::qt_metacall(_c, _id, _a);
    if (_id < 0)
        return _id;
    if (_c == QMetaObject::InvokeMetaMethod) {
        if (_id < 56)
            qt_static_metacall(this, _c, _id, _a);
        _id -= 56;
    }
    if (_c == QMetaObject::RegisterMethodArgumentMetaType) {
        if (_id < 56)
            *reinterpret_cast<QMetaType *>(_a[0]) = QMetaType();
        _id -= 56;
    }
    if (_c == QMetaObject::ReadProperty || _c == QMetaObject::WriteProperty
            || _c == QMetaObject::ResetProperty || _c == QMetaObject::BindableProperty
            || _c == QMetaObject::RegisterPropertyMetaType) {
        qt_static_metacall(this, _c, _id, _a);
        _id -= 48;
    }
    return _id;
}

// SIGNAL 0
void Taos::ProjectsApp::BoardEngine::runningChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 0, nullptr);
}

// SIGNAL 1
void Taos::ProjectsApp::BoardEngine::windowActiveChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 1, nullptr);
}

// SIGNAL 2
void Taos::ProjectsApp::BoardEngine::projectChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 2, nullptr);
}

// SIGNAL 3
void Taos::ProjectsApp::BoardEngine::selectedChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 3, nullptr);
}

// SIGNAL 4
void Taos::ProjectsApp::BoardEngine::viewChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 4, nullptr);
}

// SIGNAL 5
void Taos::ProjectsApp::BoardEngine::stateChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 5, nullptr);
}

// SIGNAL 6
void Taos::ProjectsApp::BoardEngine::liveChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 6, nullptr);
}

// SIGNAL 7
void Taos::ProjectsApp::BoardEngine::changedAwayChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 7, nullptr);
}

// SIGNAL 8
void Taos::ProjectsApp::BoardEngine::countsChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 8, nullptr);
}

// SIGNAL 9
void Taos::ProjectsApp::BoardEngine::filtersChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 9, nullptr);
}

// SIGNAL 10
void Taos::ProjectsApp::BoardEngine::choicesChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 10, nullptr);
}

// SIGNAL 11
void Taos::ProjectsApp::BoardEngine::userChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 11, nullptr);
}

// SIGNAL 12
void Taos::ProjectsApp::BoardEngine::detailChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 12, nullptr);
}

// SIGNAL 13
void Taos::ProjectsApp::BoardEngine::actionErrorChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 13, nullptr);
}

// SIGNAL 14
void Taos::ProjectsApp::BoardEngine::editingChanged()
{
    QMetaObject::activate(this, &staticMetaObject, 14, nullptr);
}

// SIGNAL 15
void Taos::ProjectsApp::BoardEngine::cardCreated(const QString & _t1)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 15, nullptr, _t1);
}

// SIGNAL 16
void Taos::ProjectsApp::BoardEngine::actionRefused(const QString & _t1, const QString & _t2)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 16, nullptr, _t1, _t2);
}

// SIGNAL 17
void Taos::ProjectsApp::BoardEngine::editedElsewhere(const QString & _t1, const QString & _t2, const QString & _t3)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 17, nullptr, _t1, _t2, _t3);
}

// SIGNAL 18
void Taos::ProjectsApp::BoardEngine::announce(const QString & _t1)
{
    QMetaObject::activate<void>(this, &staticMetaObject, 18, nullptr, _t1);
}
QT_WARNING_POP
