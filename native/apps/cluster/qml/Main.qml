// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0
import Taos.Layout 1.0
import Taos.Cluster 1.0

// Cluster: the home cluster - where machines, apps and groups live, and how to
// move them. Read-only shell for C02: sidebar, bottom tabs, PaneLayout, Overview
// and Machines in every state, three layouts. Data comes from ClusterEngine, a
// stub over `GET /api/cluster/workers` until the typed cluster client (C01)
// lands.
TaosWindow {
    id: win
    width: 1180; height: 780
    minimumWidth: 360; minimumHeight: 560
    title: qsTr("Cluster")
    objectName: "clusterWindow"

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property bool seen: visible && visibility !== Window.Minimized && visibility !== Window.Hidden
    property string widthClass: wc.widthClass
    property string section: "overview"
    property string tab: "overview"
    property var selectedMachine: ""
    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    palette.window: TaosStyle.ground
    palette.windowText: TaosStyle.text
    palette.text: TaosStyle.text
    palette.base: TaosStyle.surface

    WidthClass { id: wc; width: win.width }
    ClusterEngine { id: engine; objectName: "engine"; running: signedIn && seen }

    // Refresh when the window becomes the active one (on show and on focus).
    onActiveChanged: if (active && signedIn) engine.refresh()

    Rectangle { anchors.fill: parent; color: TaosStyle.ground }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        spacing: 0
        visible: signedIn

        // Header
        Item {
            Layout.fillWidth: true
            implicitHeight: wc.compact ? 56 : 72
            RowLayout {
                anchors { fill: parent; leftMargin: wc.compact ? 10 : 22; rightMargin: wc.compact ? 10 : 18 }
                spacing: 10
                TaosText {
                    text: qsTr("Cluster"); font.pixelSize: wc.compact ? Look.pageTitle : Look.pageTitle
                    font.weight: Font.DemiBold; Accessible.role: Accessible.Heading
                    Accessible.name: qsTr("Cluster")
                }
                Item { Layout.fillWidth: true }
                TaosButton {
                    objectName: "refreshButton"
                    text: qsTr("Refresh"); compact: true; variant: "ghost"
                    accessibleName: qsTr("Refresh the cluster")
                    onClicked: engine.refresh()
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }

        // Panes: sidebar | list | detail | inspector, arranged by width class.
        PaneLayout {
            id: panes
            objectName: "paneLayout"
            Layout.fillWidth: true
            Layout.fillHeight: true
            widthClass: win.widthClass
            sidebar: sidebar
            list: listPane
            detail: detailPane
            inspector: inspectorPane
        }

        // Phone bar: Overview, Machines, Apps, Data, More.
        BottomTabBar {
            id: bottomTabs
            objectName: "bottomTabs"
            visible: wc.compact
            Layout.fillWidth: true
            model: [
                { id: "overview", text: qsTr("Overview"), glyph: "home" },
                { id: "machines", text: qsTr("Machines"), glyph: "server" },
                { id: "apps", text: qsTr("Apps"), glyph: "grid" },
                { id: "data", text: qsTr("Data"), glyph: "hard-drive" },
                { id: "more", text: qsTr("More"), glyph: "users" }
            ]
            currentId: win.tab
            onActivated: win.tab = id
        }
    }

    // ---- panes -----------------------------------------------------------------
    Component {
        id: sidebar
        Item {
            objectName: "sidebar"
            Layout.fillHeight: true
            width: 240
            ColumnLayout { spacing: 0; anchors.fill: parent
                SectionHeader { title: qsTr("Cluster"); Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; Layout.topMargin: 12; Layout.bottomMargin: 12; showAction: false }
                SidebarItem { objectName: "navOverview"; text: qsTr("Overview"); glyph: "home"; current: win.section === "overview"; onClicked: { win.section = "overview"; win.selectedMachine = "" } }
                SidebarItem { objectName: "navMachines"; text: qsTr("Machines"); glyph: "server"; current: win.section === "machines"; onClicked: { win.section = "machines"; win.selectedMachine = "" } }
                SidebarItem { objectName: "navApps"; text: qsTr("Apps and groups"); glyph: "grid"; current: win.section === "apps"; enabled: false; onClicked: { win.section = "apps"; win.selectedMachine = "" } }
                SidebarItem { objectName: "navGuests"; text: qsTr("Containers and VMs"); glyph: "bot"; current: win.section === "guests"; enabled: false; onClicked: { win.section = "guests"; win.selectedMachine = "" } }
                SidebarItem { objectName: "navHomes"; text: qsTr("Homes"); glyph: "home"; current: win.section === "homes"; enabled: false; onClicked: { win.section = "homes"; win.selectedMachine = "" } }
                SidebarItem { objectName: "navStorage"; text: qsTr("Storage"); glyph: "hard-drive"; current: win.section === "storage"; enabled: false; onClicked: { win.section = "storage"; win.selectedMachine = "" } }
                SidebarItem { objectName: "navDevices"; text: qsTr("Devices"); glyph: "usb"; current: win.section === "devices"; enabled: false; onClicked: { win.section = "devices"; win.selectedMachine = "" } }
                SidebarItem { objectName: "navCapabilities"; text: qsTr("Capabilities"); glyph: "globe"; current: win.section === "capabilities"; enabled: false; onClicked: { win.section = "capabilities"; win.selectedMachine = "" } }
                SidebarItem { objectName: "navRunning"; text: qsTr("Everything running"); glyph: "sparkles"; current: win.section === "running"; enabled: false; onClicked: { win.section = "running"; win.selectedMachine = "" } }
                SidebarItem { objectName: "navHistory"; text: qsTr("History"); glyph: "history"; current: win.section === "history"; enabled: false; onClicked: { win.section = "history"; win.selectedMachine = "" } }
                Item { Layout.fillHeight: true }
            }
        }
    }
    Component {
        id: listPane
        Item {
            objectName: "listPane"
            ColumnLayout { anchors.fill: parent; spacing: 0
                Overview { objectName: "overviewPane"; visible: win.section === "overview"; engine: engine; compact: wc.compact }
                Machines { objectName: "machinesPane"; visible: win.section === "machines"; engine: engine; compact: wc.compact; selectedName: win.selectedMachine; onMachineChosen: (name, item) => { win.selectedMachine = name } }
                NotBuilt { objectName: "notBuiltPane"; visible: win.section !== "overview" && win.section !== "machines"; section: win.section }
            }
        }
    }
    Component {
        id: detailPane
        Item {
            objectName: "detailPane"
            visible: (win.widthClass === "wide" || win.widthClass === "xwide") && win.selectedMachine !== ""
            Layout.fillWidth: true; Layout.fillHeight: true
            MachineDetail { anchors.fill: parent; engine: engine; machineName: win.selectedMachine; onBack: () => win.selectedMachine = "" }
        }
    }
    Component {
        id: inspectorPane
        Item {
            objectName: "inspectorPane"
            visible: win.widthClass === "xwide"
            Layout.fillWidth: true; Layout.fillHeight: true; width: 400
            ColumnLayout { anchors.fill: parent; spacing: 8; Layout.leftMargin: 12; Layout.rightMargin: 12; Layout.topMargin: 12
                TaosText { text: qsTr("What lives here"); font.pixelSize: Look.cardTitle; font.weight: Font.DemiBold; color: Look.textSecondary; Layout.alignment: Qt.AlignHCenter }
                MachineDetail { objectName: "inspectorDetail"; Layout.fillHeight: true; engine: engine; machineName: win.selectedMachine; onBack: () => {} }
            }
        }
    }

    SignIn {
        anchors.fill: parent
        visible: !win.signedIn
    }
}
