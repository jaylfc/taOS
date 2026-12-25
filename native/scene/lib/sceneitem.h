// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include "scenecore.h"
#include <QQuickRhiItem>

namespace Scene {

// The one item that draws the picture. It shows the last frame it was given.
class Item : public QQuickRhiItem {
    Q_OBJECT
public:
    explicit Item(QQuickItem *parent = nullptr);
    void setFrame(const Frame &frame);
    const Frame &frame() const { return m_last; }

protected:
    QQuickRhiItemRenderer *createRenderer() override;

private:
    Frame m_last;
};

}
