// SPDX-License-Identifier: GPL-3.0-or-later
// Scrub bar: sunken track, amber for what has played.
import QtQuick
import QtQuick.Controls.Basic

Slider {
    id: control
    implicitHeight: 24
    hoverEnabled: true

    background: Rectangle {
        x: control.leftPadding
        y: control.topPadding + control.availableHeight / 2 - height / 2
        width: control.availableWidth
        height: control.hovered || control.pressed ? 6 : 4
        radius: 3
        color: theme.surfaceSunken
        border.width: 1
        border.color: theme.line

        Rectangle {
            width: control.visualPosition * parent.width
            height: parent.height
            radius: 3
            color: theme.accent
        }
    }

    handle: Rectangle {
        x: control.leftPadding + control.visualPosition * (control.availableWidth - width)
        y: control.topPadding + control.availableHeight / 2 - height / 2
        width: 14
        height: 14
        radius: 7
        color: control.pressed ? theme.accentHover : theme.accent
        border.width: control.visualFocus ? 2 : 0
        border.color: theme.focusRing
        visible: control.hovered || control.pressed || control.visualFocus
    }
}
