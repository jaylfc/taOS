// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the history tests share: the fake controller, a signed-in host, and the steps
// that open the long conversation and page back through it.
#include "apphost.h"
#include "chatengine.h"

#include <QSet>

using namespace Qt::StringLiterals;
using namespace Taos::Messages;

class HistoryFixture : public QObject
{
protected:
    FakeHost *m_fake = nullptr;
    AppHost *m_host = nullptr;

    void control(const QJsonObject &o) { m_fake->post("/__fake/chat", o); }
    bool startHost()
    {
        m_fake = new FakeHost;
        if (!m_fake->ok())
            return false;
        m_host = new AppHost(m_fake->url(), u"alex"_s, u"hunter2-secret-pw"_s, u"my.taos.messages"_s);
        return m_host->waitSignedIn();
    }
    void stopHost()
    {
        delete m_host;
        delete m_fake;
    }
    static bool settled(const ChatEngine &e) { return !e.messagesLoading() && !e.loadingOlder(); }
    /// The long history, opened, with the socket up and whatever that reloads finished.
    static bool openHistory(ChatEngine &e)
    {
        e.setRunning(true);
        if (!waitFor([&] { return e.channelsLoaded(); }))
            return false;
        e.openChannel(u"ch-build"_s);
        return waitFor([&] { return e.live() && settled(e) && e.messageModel()->count() == 50; });
    }
    static bool pageToStart(ChatEngine &e)
    {
        // bounded: a history that never ends is a failure, not a hang
        for (int page = 0; e.hasOlder() && page < 20; ++page) {
            e.loadOlder();
            if (!waitFor([&] { return settled(e); }))
                return false;
        }
        return !e.hasOlder();
    }
    static bool olderShown(ChatEngine &e)
    {
        e.loadOlder();
        return waitFor([&] { return settled(e) && e.messageModel()->count() == 100; });
    }
    /// No optimistic row is left: the send's own reply is in. The broadcast alone is not
    /// that, it adds the stored row next to the optimistic one until the reply lands.
    static bool confirmed(ChatEngine &e)
    {
        return waitFor([&] {
            for (const Msg &m : e.messageModel()->msgs())
                if (!m.localId.isEmpty())
                    return false;
            return true;
        });
    }
};
