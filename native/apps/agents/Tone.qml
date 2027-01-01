// SPDX-License-Identifier: AGPL-3.0-or-later
pragma Singleton
import QtQuick

// Words for agent state, device reachability, activity and the lifecycle actions. Every
// state has its own word, so colour never carries the meaning alone.
QtObject {
    function stateLabel(s) {
        switch (s) {
        case "running": return qsTr("Running")
        case "online": return qsTr("Online")
        case "idle": return qsTr("Idle")
        case "offline": return qsTr("Offline")
        case "paused": return qsTr("Paused")
        case "stopped": return qsTr("Stopped")
        case "error": return qsTr("Error")
        case "deploying": return qsTr("Deploying")
        default: return qsTr("Unknown")
        }
    }
    // lower case: it always follows other words
    function reachWord(r) {
        return r === "online" ? qsTr("online") : r === "offline" ? qsTr("offline") : qsTr("status unknown")
    }
    // one line of activity: the kinds the controller records (VALID_KINDS in trace_store.py)
    function activityLabel(kind) {
        switch (kind) {
        case "message_in": return qsTr("Received a message")
        case "message_out": return qsTr("Sent a message")
        case "llm_call": return qsTr("Asked the model")
        case "tool_call": return qsTr("Used a tool")
        case "tool_result": return qsTr("Got a tool's result")
        case "reasoning": return qsTr("Thought it through")
        case "error": return qsTr("Something went wrong")
        case "lifecycle": return qsTr("Started, stopped or changed state")
        case "reasoning_audit": return qsTr("Had its reasoning checked")
        case "governance": return qsTr("Had its registration changed")
        case "gpu_op": return qsTr("Had work on the graphics processor")
        case "external_write": return qsTr("Handled a change outside taOS")
        case "local_fix": return qsTr("Made a fix that can be undone")
        case "task_report": return qsTr("Had an outside job reported")
        default: return kind
        }
    }
    function deviceKindLabel(kind) {
        switch (kind) {
        case "phone": case "mobile": return qsTr("Phone")
        case "controller": return qsTr("Controller")
        case "": return qsTr("Device")
        default: return kind.charAt(0).toUpperCase() + kind.slice(1)
        }
    }
    function needsConfirm(a) { return a === "stop" || a === "restart" }
    function actionLabel(a) {
        switch (a) {
        case "start": return qsTr("Start")
        case "stop": return qsTr("Stop")
        case "restart": return qsTr("Restart")
        case "pause": return qsTr("Pause")
        case "resume": return qsTr("Resume")
        default: return a
        }
    }
    function actionGlyph(a) {
        switch (a) {
        case "start": case "resume": return "play"
        case "stop": return "stop"
        case "restart": return "restart"
        default: return "pause"
        }
    }
}
