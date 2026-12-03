// SPDX-License-Identifier: GPL-3.0-or-later
// "BUFFER 30S" while the replay buffer runs; the state in words otherwise.
import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: pill
    property bool live: library.live
    property string text: live ? "Buffer " + library.bufferSeconds + "s" : library.status

    implicitWidth: row.implicitWidth + 20
    implicitHeight: 24
    radius: height / 2
    color: live ? theme.accentSoft : theme.surfaceRaised
    border.width: 1
    border.color: live ? Qt.rgba(1, 0.69, 0.125, 0.5) : theme.line

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 8

        Rectangle {
            id: dot
            width: 8
            height: 8
            radius: 4
            anchors.verticalCenter: parent.verticalCenter
            color: pill.live ? theme.accent : theme.inkFaint
            // The one looping animation: a slow 2 s breath while the buffer runs.
            SequentialAnimation on opacity {
                running: pill.live && pill.visible
                loops: Animation.Infinite
                NumberAnimation { to: 0.35; duration: 1000; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1; duration: 1000; easing.type: Easing.InOutSine }
                onRunningChanged: if (!running) dot.opacity = 1
            }
        }

        Label {
            text: pill.text.toUpperCase()
            color: pill.live ? theme.accentText : theme.inkMuted
            font.family: "JetBrains Mono"
            font.pixelSize: 11
            font.weight: Font.DemiBold
            font.variableAxes: { "wght": 600 }  // variable font
            font.letterSpacing: 1.3
            anchors.verticalCenter: parent.verticalCenter
        }
    }
}
