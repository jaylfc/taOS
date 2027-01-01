// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// In-conversation search bar and scrollable match list (Messages S3).
Item {
    id: root
    required property var engine
    readonly property bool phone: Look.phoneRoom(Window.width) || Look.isCompact(Window.width)
    readonly property int hitCount: engine.searchResults.length
    property int currentHit: 0
    property bool jumpedCurrent: false
    property bool resultsExpanded: true
    signal closedByUser()

    visible: engine.searchOpen || engine.jumpNotice !== ""
    implicitHeight: visible ? col.implicitHeight : 0
    height: implicitHeight
    objectName: "convSearchBar"

    function focusField() {
        resultsExpanded = true
        searchField.forceActiveFocus()
        searchField.selectAll()
    }

    function stepHit(delta) {
        if (hitCount <= 0)
            return
        currentHit = (currentHit + delta + hitCount) % hitCount
        jumpedCurrent = true
        const hit = engine.searchResults[currentHit]
        if (hit && hit.id)
            engine.jumpToMessage(hit.id)
    }

    Connections {
        target: root.engine
        function onSearchChanged() {
            if (!root.engine.searchOpen) {
                searchField.text = ""
                root.currentHit = 0
                root.jumpedCurrent = false
                root.resultsExpanded = true
            } else {
                if (searchField.text !== root.engine.searchQuery && !searchField.activeFocus)
                    searchField.text = root.engine.searchQuery
                if (root.currentHit >= root.hitCount) {
                    root.currentHit = 0
                    root.jumpedCurrent = false
                }
            }
        }
    }

    Timer {
        id: debounce
        interval: 180
        onTriggered: {
            root.currentHit = 0
            root.jumpedCurrent = false
            root.resultsExpanded = true
            root.engine.runSearch(searchField.text)
        }
    }

    ColumnLayout {
        id: col
        anchors.left: parent.left; anchors.right: parent.right
        anchors.leftMargin: root.phone ? 12 : 36
        anchors.rightMargin: root.phone ? 12 : 28
        spacing: 6

        Rectangle {
            visible: root.engine.searchOpen
            Layout.fillWidth: true
            implicitHeight: root.phone ? Look.minHit : 38
            radius: 10
            color: Look.field
            border.width: searchField.activeFocus ? 2 : 1
            border.color: searchField.activeFocus ? Look.focusRing : Look.hairline

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10; anchors.rightMargin: 4
                spacing: 6

                MIcon { name: "search"; size: 15; color: Look.textTertiary }

                C.TextField {
                    id: searchField
                    objectName: "convSearchField"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    placeholderText: qsTr("Search messages...")
                    placeholderTextColor: Look.textTertiary
                    color: Look.text
                    font.pixelSize: Look.line
                    verticalAlignment: TextInput.AlignVCenter
                    background: Item {}
                    selectByMouse: true
                    Accessible.role: Accessible.EditableText
                    Accessible.name: qsTr("Search messages in conversation")
                    onTextChanged: {
                        if (text !== root.engine.searchQuery)
                            debounce.restart()
                    }
                    onPressed: root.resultsExpanded = true
                    onActiveFocusChanged: if (activeFocus) root.resultsExpanded = true
                    Keys.onEscapePressed: {
                        root.engine.closeSearch()
                        root.closedByUser()
                    }
                    Keys.onReturnPressed: (event) => {
                        debounce.stop()
                        if (text !== root.engine.searchQuery) {
                            root.currentHit = 0
                            root.jumpedCurrent = false
                            root.resultsExpanded = true
                            root.engine.runSearch(text)
                        } else if (root.hitCount > 0) {
                            if (event.modifiers & Qt.ShiftModifier)
                                root.stepHit(-1)
                            else if (!root.jumpedCurrent)
                                root.stepHit(0)
                            else
                                root.stepHit(1)
                        }
                    }
                }

                Item {
                    visible: root.engine.searchQuery.trim().length >= 2 && root.engine.searchError === "" && (!root.engine.searchLoading || root.hitCount > 0)
                    implicitWidth: countLabel.implicitWidth + 8
                    implicitHeight: root.phone ? Look.minHit : 28
                    TaosText {
                        id: countLabel
                        objectName: "convSearchCount"
                        anchors.centerIn: parent
                        text: root.hitCount === 0
                            ? qsTr("0 matches")
                            : (root.hitCount >= 50
                                ? qsTr("%1 / 50+").arg(root.currentHit + 1)
                                : qsTr("%1 / %2").arg(root.currentHit + 1).arg(root.hitCount))
                        font.pixelSize: Look.small
                        color: Look.textSecondary
                        font.features: { "tnum": 1 }
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.resultsExpanded = true
                    }
                }

                C.AbstractButton {
                    id: prevHitBtn
                    objectName: "convSearchPrev"
                    visible: root.hitCount > 1
                    implicitWidth: root.phone ? Look.minHit : 28
                    implicitHeight: root.phone ? Look.minHit : 28
                    focusPolicy: Qt.StrongFocus
                    hoverEnabled: true
                    Accessible.role: Accessible.Button
                    Accessible.name: qsTr("Previous match")
                    onClicked: root.stepHit(-1)
                    background: Rectangle { radius: 6; color: prevHitBtn.hovered ? Look.hover : "transparent" }
                    contentItem: MIcon { name: "chevron-up"; size: 15; color: Look.textSecondary }
                }

                C.AbstractButton {
                    id: nextHitBtn
                    objectName: "convSearchNext"
                    visible: root.hitCount > 1
                    implicitWidth: root.phone ? Look.minHit : 28
                    implicitHeight: root.phone ? Look.minHit : 28
                    focusPolicy: Qt.StrongFocus
                    hoverEnabled: true
                    Accessible.role: Accessible.Button
                    Accessible.name: qsTr("Next match")
                    onClicked: root.stepHit(1)
                    background: Rectangle { radius: 6; color: nextHitBtn.hovered ? Look.hover : "transparent" }
                    contentItem: MIcon { name: "chevron-down"; size: 15; color: Look.textSecondary }
                }

                C.AbstractButton {
                    id: closeBtn
                    objectName: "closeSearchBtn"
                    implicitWidth: root.phone ? Look.minHit : 28
                    implicitHeight: root.phone ? Look.minHit : 28
                    focusPolicy: Qt.StrongFocus
                    hoverEnabled: true
                    Accessible.role: Accessible.Button
                    Accessible.name: qsTr("Close search")
                    onClicked: {
                        root.engine.closeSearch()
                        root.closedByUser()
                    }
                    background: Rectangle { radius: 6; color: closeBtn.hovered ? Look.hover : "transparent" }
                    contentItem: MIcon { name: "x"; size: 15; color: Look.textSecondary }
                }
            }
        }

        // Jump progress / unreachable status line (also shown without the search bar for --message)
        TaosText {
            id: jumpNoticeLabel
            objectName: "convJumpNotice"
            visible: root.engine.jumpNotice !== ""
            Layout.fillWidth: true
            Layout.leftMargin: 4
            text: root.engine.jumpNotice
            font.pixelSize: Look.small
            color: root.engine.hasPendingJump ? Look.textSecondary : Look.warning
            elide: Text.ElideRight
        }

        // Results drawer (keeps previous matches visible while typing/loading)
        Rectangle {
            id: resultsCard
            objectName: "convSearchResults"
            readonly property bool hasQuery: root.engine.searchQuery.trim().length >= 2
            readonly property bool showExisting: root.hitCount > 0 && root.engine.searchError === ""
            visible: root.engine.searchOpen && hasQuery && root.resultsExpanded
            Layout.fillWidth: true
            implicitHeight: {
                if (!visible) return 0
                if (showExisting)
                    return Math.min(220, resultsList.contentHeight + 8)
                return 42
            }
            radius: 10
            color: Look.card
            border.width: 1
            border.color: Look.hairline
            clip: true

            TaosText {
                anchors.centerIn: parent
                visible: root.engine.searchLoading && !resultsCard.showExisting
                text: qsTr("Searching...")
                font.pixelSize: Look.small
                color: Look.textTertiary
            }

            TaosText {
                anchors.centerIn: parent
                visible: !root.engine.searchLoading && root.engine.searchError !== ""
                text: root.engine.searchError
                font.pixelSize: Look.small
                color: Look.danger
            }

            TaosText {
                objectName: "convSearchEmpty"
                anchors.centerIn: parent
                visible: !root.engine.searchLoading && root.engine.searchError === "" && root.hitCount === 0
                text: qsTr("No matching messages")
                font.pixelSize: Look.small
                color: Look.textTertiary
            }

            ListView {
                id: resultsList
                anchors.fill: parent
                anchors.margins: 4
                visible: resultsCard.showExisting
                model: root.engine.searchResults
                clip: true
                spacing: 2
                boundsBehavior: Flickable.StopAtBounds
                C.ScrollBar.vertical: C.ScrollBar { policy: C.ScrollBar.AsNeeded }
                delegate: C.AbstractButton {
                    id: hitRow
                    objectName: "convSearchHit_" + index
                    required property var modelData
                    required property int index
                    width: resultsList.width
                    implicitHeight: Math.max(root.phone ? Look.minHit : 42, hitCol.implicitHeight + 12)
                    padding: 0
                    leftPadding: 10
                    rightPadding: 10
                    topPadding: 6
                    bottomPadding: 6
                    hoverEnabled: true
                    focusPolicy: Qt.StrongFocus
                    Accessible.role: Accessible.Button
                    Accessible.name: modelData.author + ": " + modelData.preview
                    onClicked: {
                        root.currentHit = index
                        root.jumpedCurrent = true
                        root.engine.jumpToMessage(modelData.id)
                        if (root.phone)
                            root.resultsExpanded = false
                    }
                    background: Rectangle {
                        radius: 7
                        color: hitRow.hovered || root.currentHit === hitRow.index
                            ? Look.hover : "transparent"
                    }
                    contentItem: ColumnLayout {
                        id: hitCol
                        width: hitRow.availableWidth
                        spacing: 1
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            TaosText {
                                Layout.fillWidth: true
                                text: hitRow.modelData.author
                                font.pixelSize: Look.small
                                font.weight: Font.DemiBold
                                color: Look.text
                                elide: Text.ElideRight
                            }
                            TaosText {
                                Layout.alignment: Qt.AlignRight | Qt.AlignVCenter
                                text: hitRow.modelData.timeText
                                font.pixelSize: Look.caption
                                color: Look.textTertiary
                                font.features: { "tnum": 1 }
                            }
                        }
                        TaosText {
                            Layout.fillWidth: true
                            text: hitRow.modelData.preview
                            font.pixelSize: Look.small
                            color: Look.textSecondary
                            elide: Text.ElideRight
                        }
                    }
                }
            }
        }

        Item { Layout.fillWidth: true; implicitHeight: 4 }
    }
}
