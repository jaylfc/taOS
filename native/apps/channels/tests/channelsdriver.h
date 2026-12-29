// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Opens the Channels window against the fake controller and works it as a person does: a press goes to the
// place where the item is drawn, and only once nothing else would take it. The first cause that stops a step
// is kept in `why`, for QVERIFY2(d.click(...), qPrintable(d.why)). It never holds what was typed.
#include <QAccessible>

#include "apphost.h"
#include "touchwalk.h"

using namespace Qt::StringLiterals;

struct ChannelsDriver
{
    FakeHost fake;
    std::unique_ptr<AppHost> host;
    QQuickWindow *win = nullptr;
    QString why;

    bool open(int w, int h, const QJsonObject &config = {})
    {
        host.reset();
        fake.config({{u"reset"_s, true}});
        fake.config({{u"member"_s, false}, {u"fail"_s, QJsonValue()}, {u"delay_ms"_s, 0}, {u"delay_path"_s, u"/"_s}});
        if (!config.isEmpty())
            fake.config(config);
        host = std::make_unique<AppHost>(fake.url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.channels"_s);
        if (!host->waitSignedIn())
            return no(u"not signed in"_s);
        win = host->load(u"qrc:/my.taos.channels/Main.qml"_s);
        if (!win)
            return no(u"no window"_s);
        win->resize(w, h);
        win->requestActivate();
        return waitFor([&] { return win->width() == w; }) || no(u"the window kept its size"_s);
    }
    bool openList(int w = 1240, int h = 800, const QJsonObject &config = {})
    {
        return open(w, h, config) && shown(u"channel_1"_s);
    }
    QObject *engine() const { return win->findChild<QObject *>(u"channels"_s); }

    QQuickItem *visible(const QString &name) const
    {
        return findItem(win->contentItem(),
                        [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); });
    }
    /// All of them, to tell a state that is drawn twice.
    int countOf(const QString &name) const
    {
        return int(findItems(win->contentItem(),
                             [&](QQuickItem *i) { return i->objectName() == name && i->isVisible(); }).size());
    }
    bool shown(const QString &name)
    {
        return waitFor([&] { auto *i = visible(name); return i && i->height() > 0; }) || no(name + u" is not shown"_s);
    }
    bool gone(const QString &name)
    {
        return waitFor([&] { return visible(name) == nullptr; }) || no(name + u" is still shown"_s);
    }
    QString textOf(const QString &name) const
    {
        auto *i = visible(name);
        return i ? i->property("text").toString() : QString();
    }
    bool click(const QString &name)
    {
        if (!shown(name))
            return false;
        QPointF last(-1, -1);
        const bool ready = waitFor([&] {
            win->grabWindow(); // runs the layout that is still waiting for a frame
            QQuickItem *i = visible(name);
            if (!i || !i->isEnabled())
                return false;
            bring(i);
            const QPointF now = i->mapToScene(QPointF(i->width() / 2, i->height() / 2));
            const bool still = now == last;
            last = now;
            const QQuickItem *hit = still ? touch::topAt(win->contentItem(), now) : nullptr;
            return hit && (hit == i || i->isAncestorOf(hit));
        }, 15000);
        if (!ready)
            return no(name + u" cannot be pressed"_s);
        QTest::mouseClick(win, Qt::LeftButton, {}, last.toPoint());
        return true;
    }
    /// Key by key, into the field that was pressed.
    bool type(const QString &name, const QString &text)
    {
        if (!click(name))
            return false;
        for (const QChar c : text)
            QTest::keyClick(win, c.toLatin1());
        return waitFor([&] { return textOf(name).endsWith(text); }) || no(name + u" did not take the keys"_s);
    }
    bool choose(const QString &name, const QString &value)
    {
        if (!shown(name))
            return false;
        auto *i = visible(name);
        int index = -1;
        if (!waitFor([&] {
                return QMetaObject::invokeMethod(i, "indexOfValue", Q_RETURN_ARG(int, index), Q_ARG(QVariant, value))
                       && index >= 0;
            }))
            return no(value + u" is not offered"_s);
        i->setProperty("currentIndex", index);
        return true;
    }
    /// What a screen reader can say, and what is drawn (a hidden field draws dots).
    QString spoken() const
    {
        QString out;
        findItem(win->contentItem(), [&](QQuickItem *i) {
            if (QAccessibleInterface *a = QAccessible::queryAccessibleInterface(i)) {
                for (const auto what : {QAccessible::Name, QAccessible::Description, QAccessible::Value})
                    out += a->text(what) + u'\n';
                if (auto *t = a->textInterface())
                    out += t->text(0, t->characterCount()) + u'\n';
            }
            if (i->isVisible() && i->property("echoMode").toInt() == 0)
                out += i->property("text").toString() + u'\n';
            return false;
        });
        return out;
    }
    QJsonObject stored(const QString &agent, const QString &type)
    {
        for (const QJsonValue &v : QJsonDocument::fromJson(fake.get("/__fake/rows")).array()) {
            const QJsonObject o = v.toObject();
            if (o.value(u"agent_name"_s) == agent && o.value(u"type"_s) == type)
                return o;
        }
        return {};
    }

private:
    bool no(const QString &cause)
    {
        why = cause;
        return false;
    }
    /// Scrolls whatever holds the item until its middle is in view.
    static void bring(QQuickItem *i)
    {
        for (QQuickItem *f = i->parentItem(); f; f = f->parentItem()) {
            if (!f->inherits("QQuickFlickable"))
                continue;
            const qreal y = i->mapToItem(f, QPointF(0, i->height() / 2)).y();
            const qreal end = qMax(0.0, f->property("contentHeight").toReal() - f->height());
            if (y < 0 || y > f->height())
                f->setProperty("contentY", qBound(0.0, f->property("contentY").toReal() + y - f->height() / 2, end));
        }
    }
};
