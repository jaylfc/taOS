// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The outline model: every canvas element as one row - kind, label and author
// in z order - for a ListView. The engine owns the data; this model only
// presents it and diffs by id so a refetch moves, adds and removes rows in
// place instead of resetting the view.
#pragma once

#include <QVariantList>

#include "taosqt/jsonmodel.h"

namespace Taos::ProjectsApp {

class CanvasModel : public Taos::JsonListModel
{
    Q_OBJECT
public:
    explicit CanvasModel(QObject *parent = nullptr);
    /// Replace the rows, in z order, diffing by element id.
    Q_INVOKABLE void setElements(const QVariantList &elements);
};

} // namespace Taos::ProjectsApp
