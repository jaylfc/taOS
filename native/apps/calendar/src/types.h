// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Calendar domain types shared between C++ and QML.

#include <QDateTime>
#include <QJsonArray>
#include <QJsonObject>
#include <QMetaType>
#include <QObject>
#include <QString>
#include <QVariantList>
#include <QVariantMap>

namespace Taos::Calendar {

struct Calendar {
    QString id;
    QString name;
    QString color;
    QString description;
    QDateTime createdAt;
    QDateTime updatedAt;

    static Calendar fromJson(const QJsonObject &o) {
        Calendar c;
        c.id = o.value(QStringLiteral("id")).toString();
        c.name = o.value(QStringLiteral("name")).toString();
        c.color = o.value(QStringLiteral("color")).toString();
        c.description = o.value(QStringLiteral("description")).toString();
        c.createdAt = QDateTime::fromString(o.value(QStringLiteral("created_at")).toString(), Qt::ISODate);
        c.updatedAt = QDateTime::fromString(o.value(QStringLiteral("updated_at")).toString(), Qt::ISODate);
        return c;
    }
    QJsonObject toJson() const {
        QJsonObject o;
        o[QStringLiteral("id")] = id;
        o[QStringLiteral("name")] = name;
        o[QStringLiteral("color")] = color;
        o[QStringLiteral("description")] = description;
        o[QStringLiteral("created_at")] = createdAt.toString(Qt::ISODate);
        o[QStringLiteral("updated_at")] = updatedAt.toString(Qt::ISODate);
        return o;
    }
};

struct Event {
    QString id;
    QString calendarId;
    QString title;
    QDateTime start;
    QDateTime end;
    bool allDay = false;
    QString description;
    QString location;
    QStringList attendees;
    QDateTime createdAt;
    QDateTime updatedAt;

    static Event fromJson(const QJsonObject &o) {
        Event e;
        e.id = o.value(QStringLiteral("id")).toString();
        e.calendarId = o.value(QStringLiteral("calendar_id")).toString();
        e.title = o.value(QStringLiteral("title")).toString();
        e.start = QDateTime::fromString(o.value(QStringLiteral("start")).toString(), Qt::ISODate);
        e.end = QDateTime::fromString(o.value(QStringLiteral("end")).toString(), Qt::ISODate);
        e.allDay = o.value(QStringLiteral("all_day")).toBool();
        e.description = o.value(QStringLiteral("description")).toString();
        e.location = o.value(QStringLiteral("location")).toString();
        const QJsonArray att = o.value(QStringLiteral("attendees")).toArray();
        for (const auto &a : att) e.attendees << a.toString();
        e.createdAt = QDateTime::fromString(o.value(QStringLiteral("created_at")).toString(), Qt::ISODate);
        e.updatedAt = QDateTime::fromString(o.value(QStringLiteral("updated_at")).toString(), Qt::ISODate);
        return e;
    }
    QJsonObject toJson() const {
        QJsonObject o;
        o[QStringLiteral("id")] = id;
        o[QStringLiteral("calendar_id")] = calendarId;
        o[QStringLiteral("title")] = title;
        o[QStringLiteral("start")] = start.toString(Qt::ISODate);
        o[QStringLiteral("end")] = end.toString(Qt::ISODate);
        o[QStringLiteral("all_day")] = allDay;
        o[QStringLiteral("description")] = description;
        o[QStringLiteral("location")] = location;
        QJsonArray att;
        for (const auto &a : attendees) att << a;
        o[QStringLiteral("attendees")] = att;
        o[QStringLiteral("created_at")] = createdAt.toString(Qt::ISODate);
        o[QStringLiteral("updated_at")] = updatedAt.toString(Qt::ISODate);
        return o;
    }

    // Duration in minutes
    int durationMinutes() const { return start.secsTo(end) / 60; }
};

inline QVariantMap eventToMap(const Event &e) {
    QVariantMap m;
    m[QStringLiteral("id")] = e.id;
    m[QStringLiteral("calendarId")] = e.calendarId;
    m[QStringLiteral("title")] = e.title;
    m[QStringLiteral("start")] = e.start.toString(Qt::ISODate);
    m[QStringLiteral("end")] = e.end.toString(Qt::ISODate);
    m[QStringLiteral("allDay")] = e.allDay;
    m[QStringLiteral("description")] = e.description;
    m[QStringLiteral("location")] = e.location;
    m[QStringLiteral("attendees")] = QVariant::fromValue(e.attendees);
    m[QStringLiteral("createdAt")] = e.createdAt.toString(Qt::ISODate);
    m[QStringLiteral("updatedAt")] = e.updatedAt.toString(Qt::ISODate);
    m[QStringLiteral("durationMinutes")] = e.durationMinutes();
    return m;
}

inline QVariantMap calendarToMap(const Calendar &c) {
    QVariantMap m;
    m[QStringLiteral("id")] = c.id;
    m[QStringLiteral("name")] = c.name;
    m[QStringLiteral("color")] = c.color;
    m[QStringLiteral("description")] = c.description;
    m[QStringLiteral("createdAt")] = c.createdAt.toString(Qt::ISODate);
    m[QStringLiteral("updatedAt")] = c.updatedAt.toString(Qt::ISODate);
    return m;
}

} // namespace Taos::Calendar

Q_DECLARE_METATYPE(Taos::Calendar::Calendar)
Q_DECLARE_METATYPE(Taos::Calendar::Event)
