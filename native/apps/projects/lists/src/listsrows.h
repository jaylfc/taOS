// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Small helpers shared by listsengine.cpp and listschanges.cpp: row shapes, path encoding, the log line for a
// failed call, and the plain words for a refused change.
#include <QCoreApplication>
#include <QJsonObject>
#include <QUrl>
#include <QVariantMap>

#include "taosqt/client.h"

namespace Taos::ProjectsApp::ListsRows {

using namespace Qt::StringLiterals;

inline QString enc(const QString &s) { return QString::fromLatin1(QUrl::toPercentEncoding(s)); }

enum class Change { CreateList, DeleteList, AddEntry, Tick, RemoveEntry, EditEntry, RenameList, Reorder };

// textBack: a refused add whose text went back into the quick add. False when another list is chosen now.
inline QString changeWords(Change what, const Taos::Error &e, bool textBack = true)
{
    const bool offline = e.kind() == Taos::Error::Network;
    const bool gone = e.kind() == Taos::Error::NotFound;
    switch (what) {
    case Change::CreateList:
        return offline ? QCoreApplication::translate("ListsEngine", "The list was not created: the controller cannot be reached.")
                       : QCoreApplication::translate("ListsEngine", "The list was not created. Try again.");
    case Change::DeleteList:
        if (gone)
            return QCoreApplication::translate("ListsEngine", "The list was not deleted: it is no longer there.");
        return offline ? QCoreApplication::translate("ListsEngine", "The list was not deleted: the controller cannot be reached.")
                       : QCoreApplication::translate("ListsEngine", "The list was not deleted. Try again.");
    case Change::AddEntry:
        if (!textBack)
            return offline ? QCoreApplication::translate("ListsEngine", "The entry was not added: the controller cannot be reached.")
                           : QCoreApplication::translate("ListsEngine", "The entry was not added. Try again.");
        return offline ? QCoreApplication::translate("ListsEngine", "The entry was not added: the controller cannot be reached. Your text is back in the box.")
                       : QCoreApplication::translate("ListsEngine", "The entry was not added. Your text is back in the box.");
    case Change::Tick:
        return offline ? QCoreApplication::translate("ListsEngine", "The change was not saved: the controller cannot be reached. The entry is as it was.")
                       : QCoreApplication::translate("ListsEngine", "The change was not saved. The entry is as it was.");
    case Change::EditEntry:
        return offline ? QCoreApplication::translate("ListsEngine", "The entry was not saved: the controller cannot be reached. It is as it was.")
                       : QCoreApplication::translate("ListsEngine", "The entry was not saved. It is as it was.");
    case Change::RenameList:
        if (gone)
            return QCoreApplication::translate("ListsEngine", "The list was not renamed: it is no longer there.");
        return offline ? QCoreApplication::translate("ListsEngine", "The list was not renamed: the controller cannot be reached.")
                       : QCoreApplication::translate("ListsEngine", "The list was not renamed. Try again.");
    case Change::Reorder:
        return offline ? QCoreApplication::translate("ListsEngine", "The order was not saved: the controller cannot be reached. The entries are as they were.")
                       : QCoreApplication::translate("ListsEngine", "The order was not saved. The entries are as they were.");
    case Change::RemoveEntry:
        break;
    }
    if (gone)
        return QCoreApplication::translate("ListsEngine", "The entry was not removed: it is no longer there.");
    return offline ? QCoreApplication::translate("ListsEngine", "The entry was not removed: the controller cannot be reached.")
                   : QCoreApplication::translate("ListsEngine", "The entry was not removed. Try again.");
}

inline void logFailure(const char *what, const Taos::Result &r)
{
    qWarning().noquote() << "lists:" << what << "failed:" << r.error.httpStatus() << r.error.message();
}

inline QVariantMap listRow(const QJsonObject &o)
{
    return {{u"id"_s, o.value(u"id"_s).toString()},
            {u"title"_s, o.value(u"title"_s).toString()},
            {u"description"_s, o.value(u"description"_s).toString()},
            {u"status"_s, o.value(u"status"_s).toString()},
            {u"openCount"_s, -1},
            {u"entryCount"_s, -1},
            {u"countsKnown"_s, false},
            {u"countText"_s, QString()}};
}

inline QVariantMap entryRow(const QJsonObject &o)
{
    const QJsonValue d = o.value(u"done"_s);
    return {{u"id"_s, o.value(u"id"_s).toString()},
            {u"listId"_s, o.value(u"list_id"_s).toString()},
            {u"text"_s, o.value(u"text"_s).toString()},
            {u"originalText"_s, o.value(u"original_text"_s).toString()},
            {u"done"_s, d.isBool() ? d.toBool() : d.toInt() != 0},
            {u"status"_s, o.value(u"status"_s).toString()},
            {u"category"_s, o.value(u"category"_s).toString()},
            {u"position"_s, o.value(u"position"_s).toInt()},
            {u"pending"_s, false}};
}

} // namespace Taos::ProjectsApp::ListsRows
