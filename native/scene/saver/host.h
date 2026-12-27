// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include "scenedriver.h"
#include <QHash>
#include <QImage>
#include <QObject>
#include <QQmlEngine>
#include <QTimer>

class LockPermit;
class SaverWindow;
class QScreen;

// A window on every monitor, the line on stdout for every second in which all of them drew.
class Host : public QObject {
    Q_OBJECT
public:
    Host(LockPermit *permit, const QByteArray &feed, const Scene::Show &show, QObject *parent = nullptr);
    void start();
    // The feed can change while the picture plays: every window draws the new feed from its next frame on.
    void setFeed(const QByteArray &feed);
    // What this PC measures of itself, about once a second: the beams of every window.
    void setReadings(const QByteArray &readings);
    // What may be read, for every window at once. A lower level counts in the very next frame, and the text
    // of the level before is dropped from memory (the feed is replaced first, then drawn).
    void setShow(const Scene::Show &show);
    // The show in force, so a caller that changes one part of it can hand the whole thing back.
    const Scene::Show &show() const { return m_show; }
    // What the windows show now, each at the place of its monitor. Null while there is none.
    QImage still() const;

private:
    void add(QScreen *screen);
    void remove(QScreen *screen);
    void beat();

    LockPermit *m_permit;
    Scene::Worker m_worker;
    QQmlEngine m_engine;
    QHash<QScreen *, SaverWindow *> m_windows;
    QTimer m_beat;
    int m_seed = 7, m_silent = 0;
    Scene::Show m_show;
};
