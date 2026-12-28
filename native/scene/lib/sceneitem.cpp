// SPDX-License-Identifier: AGPL-3.0-or-later
#include "sceneitem.h"
#include "scenerenderer.h"

namespace Scene {
namespace {

class ItemRenderer : public QQuickRhiItemRenderer {
    void initialize(QRhiCommandBuffer *) override {
        m_renderer.initialize(rhi(), renderTarget()->renderPassDescriptor(), renderTarget()->sampleCount());
    }
    void synchronize(QQuickRhiItem *item) override { m_frame = static_cast<Item *>(item)->frame(); }
    void render(QRhiCommandBuffer *cb) override { m_renderer.render(cb, renderTarget(), m_frame); }
    Renderer m_renderer;
    Frame m_frame;
};

}

Item::Item(QQuickItem *parent) : QQuickRhiItem(parent) {
    setAlphaBlending(false);
    setObjectName(QStringLiteral("scenePicture"));
}

void Item::setFrame(const Frame &frame) {
    m_last = frame;
    update();
}

QQuickRhiItemRenderer *Item::createRenderer() { return new ItemRenderer; }

}
