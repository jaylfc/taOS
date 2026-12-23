// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Projects 1.0
import Taos.Apps 1.0
import Taos.Style 1.0

// The Activity tab: shows the project's history in plain words, grouped by day,
// newest first. Filters by person and by kind; load more steps the limit up to
// 500. A refetch (board events, polled at most every two seconds) keeps the
// scroll position. The engine does no work while `active` is false.
Item {
    id: root
    objectName: "activityTab"

    required property var context   // ProjectContext: the project this page is about
    required property var board     // BoardEngine: selectCard(id) opens a card
    required property bool narrow   // phone layout
    required property bool mid      // middle-width window
    required property bool active   // false while another tab shows: stop polling then
    required property var startupArgs

    Accessible.role: Accessible.Page
    Accessible.name: qsTr("Project activity tab")

    // ---- Engine -----------------------------------------------------------
    ActivityEngine {
        id: engine
        active: active
    }

    // ---- Title ------------------------------------------------------------
    TaosText {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.leftMargin: narrow ? Look.space2 : Look.space3
        anchors.right: parent.right
        anchors.rightMargin: narrow ? Look.space2 : Look.space3
        text: qsTr("Activity")
        font.pixelSize: Look.pageTitle
        font.weight: Font.DemiBold
        color: Look.text
        Accessible.ignored: true
    }

    // ---- Filters: by person and by kind -----------------------------------
    RowLayout {
        id: filterBar
        anchors.top: title.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: narrow ? Look.space2 : Look.space3
        anchors.rightMargin: narrow ? Look.space2 : Look.space3
        spacing: Look.space3

        TaosText {
            text: qsTr("Person")
            font.pixelSize: Look.caption
            color: Look.textSecondary
            visible: !narrow
        }
        TaosCombo {
            id: personFilter
            model: engine.personModel
            textRole: "name"
            Accessible.name: qsTr("Filter activity by person")
            Layout.fillWidth: true
            onCurrentIndexChanged: engine.setFilterPerson(currentValue !== null ? currentValue.id : "")
        }
        TaosText {
            text: qsTr("Kind")
            font.pixelSize: Look.caption
            color: Look.textSecondary
            visible: !narrow
        }
        TaosCombo {
            id: kindFilter
            model: engine.kindModel
            textRole: "word"
            Accessible.name: qsTr("Filter activity by kind")
            Layout.fillWidth: true
            onCurrentIndexChanged: engine.setFilterKind(currentValue !== null ? currentValue.kind : "")
        }
    }

    // ---- Content: loading / empty / error / list --------------------------
    // Skeleton while the first page or a load more is in flight.
    Skeleton {
        id: skeleton
        anchors.fill: parent
        visible: engine.loading && engine.rows.isEmpty()
    }

    // Empty state: nothing to show (and no error).
    EmptyState {
        id: emptyState
        anchors.centerIn: parent
        glyph: "history"
        title: qsTr("No activity yet")
        detail: qsTr("Activity for this project will appear here.")
        visible: !engine.loading && engine.empty && engine.errorText === ""
        Accessible.name: qsTr("No activity yet")
    }

    // Error / refused / offline state: plain words, one clear action.
    ColumnLayout {
        id: errorState
        anchors.centerIn: parent
        visible: !engine.loading && engine.empty && engine.errorText !== ""
        spacing: Look.space3

        EmptyState {
            glyph: "alert"
            title: qsTr("Could not load activity")
            detail: engine.errorText
        }
        TaosButton {
            text: qsTr("Try again")
            variant: "default"
            onClicked: engine.fetch()
            Accessible.name: qsTr("Try again loading the activity")
        }
    }

    // The day-grouped list: a separator per day, then one row per event.
    ListView {
        id: activityList
        anchors.top: filterBar.bottom
        anchors.bottom: loadMoreBar.top
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: 0
        clip: true
        model: engine.rows
        delegate: ActivityRow {
            model: modelData
            board: board
            narrow: narrow
            mid: mid
        }
        visible: !engine.loading && !engine.empty
    }

    // ---- Load more --------------------------------------------------------
    RowLayout {
        id: loadMoreBar
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: narrow ? Look.space2 : Look.space3
        anchors.rightMargin: narrow ? Look.space2 : Look.space3
        spacing: Look.space3

        TaosButton {
            id: loadMore
            text: qsTr("Load more")
            enabled: engine.limit < engine.maxLimit && !engine.loading
            visible: engine.limit < engine.maxLimit
            onClicked: engine.loadMore()
            Accessible.name: qsTr("Load more activity")
        }
        TaosText {
            visible: engine.limit >= engine.maxLimit && engine.rows.length > 0
            text: qsTr("No more activity -- reached the limit of %1.").arg(engine.limit)
            font.pixelSize: Look.small
            color: Look.textTertiary
            Layout.alignment: Qt.AlignVCenter
        }
    }

    // ---- Scroll position: preserved on refetch ----------------------------
    property real savedScrollY: -1

    Component.onCompleted: {
        engine.setProjectId(context.projectId);
        // remember where the list was whenever a fetch starts, and put it back
        // once the grouped model lands (the separators stay in the same places)
        engine.loadingChanged.connect(function () {
            if (engine.loading) {
                root.savedScrollY = activityList.contentY;
            } else if (root.savedScrollY >= 0) {
                Qt.callLater(function () {
                    activityList.contentY = root.savedScrollY;
                    root.savedScrollY = -1;
                });
            }
        });
    }
}
