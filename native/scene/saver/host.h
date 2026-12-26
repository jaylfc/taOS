// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include "scenedriver.h"
#include <QHash>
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
