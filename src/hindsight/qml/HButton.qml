// SPDX-License-Identifier: GPL-3.0-or-later
// Hindsight's button: "ghost" (default), "primary" (amber) or "danger" (red, destructive only).
// A checkable ghost button shows its checked state with an amber icon and outline.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl

Button {
    id: control
    property string iconName: ""
    property string kind: "ghost"
    readonly property color fg: kind === "primary" ? theme.onAccent
                              : kind === "danger" ? theme.onAccent
                              : theme.ink
    readonly property color fill: kind === "primary" ? (control.down || control.hovered ? theme.accentHover : theme.accent)
                                : kind === "danger" ? theme.rec
                                : control.checked ? theme.accentSoft
                                : (control.down ? theme.line : control.hovered ? theme.surfaceRaised : "transparent")

    implicitHeight: 36
    leftPadding: 12
    rightPadding: 12
    spacing: 8
    font.family: "Inter"
    font.pixelSize: 14
    font.weight: Font.Medium
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus

    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
        opacity: control.enabled ? 1 : 0.4
        Row {
            id: row
            anchors.centerIn: parent
            spacing: control.spacing
            ColorImage {
                visible: control.iconName !== ""
                anchors.verticalCenter: parent.verticalCenter
                source: control.iconName ? theme.brandDir + "/svg/ui/" + control.iconName + ".svg" : ""
                sourceSize.width: 20
                sourceSize.height: 20
                color: control.kind === "ghost" && control.checked ? theme.accent : control.fg
            }
            Label {
                visible: control.text !== ""
                anchors.verticalCenter: parent.verticalCenter
                text: control.text
                font: control.font
                color: control.fg
            }
        }
    }

    background: Rectangle {
        radius: 8
        color: control.fill
        opacity: control.enabled ? 1 : 0.4
        border.width: control.visualFocus ? 2 : (control.kind === "ghost" && control.text !== "" && !control.flat ? 1 : 0)
        border.color: control.visualFocus ? theme.focusRing : control.checked ? theme.accent : theme.lineStrong
    }
}
