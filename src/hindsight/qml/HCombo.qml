// SPDX-License-Identifier: GPL-3.0-or-later
// Drop-down for a list of {value, label} choices.
import QtQuick
import QtQuick.Controls.Basic

ComboBox {
    id: control
    property var current        // the selected value
    signal picked(var value)

    textRole: "label"
    valueRole: "value"
    implicitWidth: 240
    implicitHeight: 36
    hoverEnabled: true
    font.pixelSize: 14
    // Re-select whenever the list or the stored value changes, including after
    // a change was refused (the stored value stays and the box goes back to it).
    function sync() { currentIndex = indexOfValue(current) }
    Component.onCompleted: sync()
    onModelChanged: Qt.callLater(sync)
    onCurrentChanged: Qt.callLater(sync)
    Connections { target: settings; function onChanged() { Qt.callLater(control.sync) } }
    Connections { target: library; function onGamesChanged() { Qt.callLater(control.sync) } }
    onActivated: (index) => control.picked(control.valueAt(index))

    contentItem: Label {
        leftPadding: 12
        rightPadding: 32
        text: control.displayText
        font: control.font
        color: theme.ink
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    indicator: Canvas {
        x: control.width - width - 12
        y: (control.height - height) / 2
        width: 10
        height: 6
        contextType: "2d"
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            ctx.strokeStyle = theme.inkMuted
            ctx.lineWidth = 1.75
            ctx.lineCap = "round"
            ctx.lineJoin = "round"
            ctx.beginPath()
            ctx.moveTo(1, 1)
            ctx.lineTo(5, 5)
            ctx.lineTo(9, 1)
            ctx.stroke()
        }
    }

    background: Rectangle {
        radius: 8
        color: control.hovered ? theme.surfaceRaised : theme.surfaceSunken
        border.width: control.visualFocus ? 2 : 1
        border.color: control.visualFocus ? theme.focusRing : theme.lineStrong
        opacity: control.enabled ? 1 : 0.4
    }

    delegate: ItemDelegate {
        id: item
        required property var modelData
        required property int index
        width: ListView.view ? ListView.view.width : control.width
        height: 36
        highlighted: control.highlightedIndex === index
        contentItem: Label {
            text: item.modelData.label
            color: control.currentIndex === item.index ? theme.accentText : theme.ink
            font.pixelSize: 14
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 6
            color: item.highlighted ? theme.surface : "transparent"
        }
    }

    popup: Popup {
        y: control.height + 4
        width: control.width
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 320)
        padding: 4
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            ScrollIndicator.vertical: ScrollIndicator {}
        }
        background: Rectangle {
            radius: 8
            color: theme.surfaceRaised
            border.color: theme.line
        }
    }
}
