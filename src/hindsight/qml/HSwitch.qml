// SPDX-License-Identifier: GPL-3.0-or-later
// On/off toggle: amber pill when on.
import QtQuick
import QtQuick.Controls.Basic

Switch {
    id: control
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    padding: 0
    spacing: 0
    implicitWidth: indicator.implicitWidth
    implicitHeight: indicator.implicitHeight

    indicator: Rectangle {
        x: 0
        y: 0
        implicitWidth: 40
        implicitHeight: 22
        radius: height / 2
        color: control.checked ? theme.accent : theme.surfaceSunken
        border.width: control.visualFocus ? 2 : 1
        border.color: control.visualFocus ? theme.focusRing : control.checked ? theme.accent : theme.lineStrong
        opacity: control.enabled ? 1 : 0.4

        Rectangle {
            width: 16
            height: 16
            radius: 8
            y: 3
            x: control.checked ? parent.width - width - 3 : 3
            color: control.checked ? theme.onAccent : theme.inkMuted
            Behavior on x { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
        }
    }
    contentItem: Item {}
}
