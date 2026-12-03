// SPDX-License-Identifier: GPL-3.0-or-later
// Trim selection drawn over the timeline: the kept range in soft amber, the
// rest dimmed, and two amber-300 handles to drag.
import QtQuick

Item {
    id: bar
    property real duration: 1      // ms
    property real start: 0         // ms
    property real end: duration    // ms
    readonly property real minLength: 500

    signal startMoved(real ms)
    signal endMoved(real ms)

    function xOf(ms) { return duration > 0 ? ms / duration * width : 0 }
    function msOf(x) { return Math.max(0, Math.min(duration, x / width * duration)) }

    // dimmed outside the selection
    Rectangle {
        x: 0; width: bar.xOf(bar.start); height: parent.height
        color: Qt.rgba(0.031, 0.035, 0.043, 0.6)
    }
    Rectangle {
        x: bar.xOf(bar.end); width: parent.width - x; height: parent.height
        color: Qt.rgba(0.031, 0.035, 0.043, 0.6)
    }
    // the kept range
    Rectangle {
        x: bar.xOf(bar.start)
        width: bar.xOf(bar.end) - x
        height: parent.height
        color: theme.accentSoft
        border.width: 2
        border.color: theme.amber300
        radius: 4
    }

    component Handle: Rectangle {
        id: handle
        property bool isStart: true
        width: 12
        height: bar.height + 8
        y: -4
        radius: 4
        color: drag.active || hover.hovered ? theme.accentHover : theme.amber300
        Rectangle {  // grip line
            anchors.centerIn: parent
            width: 2; height: 12; radius: 1
            color: theme.onAccent
            opacity: 0.6
        }
        HoverHandler { id: hover; cursorShape: Qt.SizeHorCursor }
        DragHandler {
            id: drag
            target: null
            yAxis.enabled: false
            property real startX: 0
            onActiveChanged: if (active) startX = handle.x + handle.width / 2
            onTranslationChanged: {
                const ms = bar.msOf(startX + translation.x)
                if (handle.isStart) bar.startMoved(Math.min(ms, bar.end - bar.minLength))
                else bar.endMoved(Math.max(ms, bar.start + bar.minLength))
            }
        }
    }

    Handle { isStart: true; x: bar.xOf(bar.start) - width / 2 }
    Handle { isStart: false; x: bar.xOf(bar.end) - width / 2 }
}
