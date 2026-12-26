// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QHash>
#include <QImage>
#include <QJSValue>
#include <QList>
#include <QString>

namespace Scene {

// One painted picture of letters (a name, the clock, a whole card) and where it goes, in picture pixels.
struct Sprite {
    QString key;     // what was painted: the same key is the same picture
    QImage image;    // RGBA8888, premultiplied
    float x = 0, y = 0, alpha = 1;
};

// Turns the scene's "text" list into pictures. Everything written here is somebody else's plain text: it is never
// read as markup. A picture is painted once and kept while it is on the screen.
class Painter {
public:
    QList<Sprite> paint(const QJSValue &items);

private:
    QHash<QString, QImage> m_kept;
};

}
