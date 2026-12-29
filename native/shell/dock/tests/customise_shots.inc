// The Customise screen for dockshot: `--scene customise` puts the dock in edit mode under its panel,
// `--drag <section> [--drag-by px]` leaves that section in the hand, part way along the row.
static QQuickItem *shotItem(QQuickItem *i, const QString &name) {
    if (i->objectName() == name && i->isVisible()) return i;
    for (QQuickItem *c : i->childItems())
        if (QQuickItem *f = shotItem(c, name)) return f;
    return nullptr;
}

static void shotDrag(QQuickView *v, const QString &section, int by, bool vertical) {
    QQuickItem *mark = shotItem(v->rootObject(), QStringLiteral("dock-section:") + section);
    if (!mark) { fprintf(stderr, "no section %s in the dock\n", qPrintable(section)); return; }
    const QPointF at = mark->mapToScene(QPointF(mark->width() / 2, mark->height() / 2));
    auto send = [v](QEvent::Type type, const QPointF &p, Qt::MouseButton button) {
        QMouseEvent e(type, p, p, button, type == QEvent::MouseButtonRelease ? Qt::NoButton : Qt::LeftButton, Qt::NoModifier);
        QCoreApplication::sendEvent(v, &e);
    };
    send(QEvent::MouseButtonPress, at, Qt::LeftButton);
    for (int step = 1; step <= 6; ++step) {
        const qreal d = by * step / 6.0;
        send(QEvent::MouseMove, at + (vertical ? QPointF(0, d) : QPointF(d, 0)), Qt::NoButton);
    }
}
