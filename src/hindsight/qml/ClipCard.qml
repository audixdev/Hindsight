// SPDX-License-Identifier: GPL-3.0-or-later
// One clip in the library grid.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl

FocusScope {
    id: card
    required property int clipId
    required property string title
    required property string thumbnail
    required property string duration
    required property string when
    required property string size
    required property string resolution
    required property string game
    required property bool favourite
    required property string note

    signal open()
    signal menuRequested(real x, real y)
    signal favouriteToggled()

    activeFocusOnTab: true
    Keys.onReturnPressed: card.open()
    Keys.onEnterPressed: card.open()
    Keys.onSpacePressed: card.open()
    Keys.onMenuPressed: card.menuRequested(body.width / 2, body.height / 2)
    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_F && event.modifiers === Qt.NoModifier) {
            card.favouriteToggled()
            event.accepted = true
        }
    }

    Rectangle {
        id: body
        anchors.fill: parent
        anchors.margins: 8
        radius: 12
        color: theme.surfaceRaised
        border.width: card.activeFocus ? 2 : 1
        border.color: card.activeFocus ? theme.focusRing : hover.hovered ? theme.lineStrong : theme.line

        Rectangle {
            id: thumbBox
            x: 8
            y: 8
            width: body.width - 16
            height: Math.round(width * 9 / 16)
            radius: 8
            color: theme.surfaceSunken
            clip: true

            Image {
                id: thumb
                anchors.fill: parent
                source: card.thumbnail
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                cache: false
                sourceSize.width: 480
            }

            Image {
                anchors.centerIn: parent
                visible: thumb.status !== Image.Ready
                source: theme.brandDir + "/svg/mark/hindsight-mark-mono-white.svg"
                sourceSize.width: 48
                sourceSize.height: 48
                opacity: 0.25
            }

            // Play hint on hover
            Rectangle {
                anchors.centerIn: parent
                width: 48
                height: 48
                radius: 24
                color: theme.accent
                visible: hover.hovered
                ColorImage {
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: 2
                    source: theme.brandDir + "/svg/ui/play.svg"
                    sourceSize.width: 22
                    sourceSize.height: 22
                    color: theme.onAccent
                }
            }

            // Game badge
            Rectangle {
                visible: card.game !== ""
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.margins: 8
                radius: 4
                color: Qt.rgba(0.043, 0.047, 0.059, 0.8)
                width: Math.min(gameRow.implicitWidth + 12, parent.width - 16)
                height: gameRow.implicitHeight + 6
                clip: true
                Row {
                    id: gameRow
                    x: 6
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 4
                    ColorImage {
                        anchors.verticalCenter: parent.verticalCenter
                        source: theme.brandDir + "/svg/ui/gamepad.svg"
                        sourceSize.width: 14
                        sourceSize.height: 14
                        color: theme.accentText
                    }
                    Label {
                        anchors.verticalCenter: parent.verticalCenter
                        text: card.game
                        color: theme.ink
                        font.pixelSize: 12
                        font.weight: Font.Medium
                    }
                }
            }

            // Favourite star: always shown when starred, on hover otherwise.
            // Taps on it are routed by the card's TapHandler (see below).
            Rectangle {
                id: star
                visible: card.favourite || hover.hovered
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 8
                width: 28
                height: 28
                radius: 6
                color: starHover.hovered ? Qt.rgba(0.102, 0.11, 0.137, 0.95) : Qt.rgba(0.043, 0.047, 0.059, 0.8)
                ColorImage {
                    anchors.centerIn: parent
                    source: theme.brandDir + "/svg/ui/" + (card.favourite ? "star-filled" : "star") + ".svg"
                    sourceSize.width: 16
                    sourceSize.height: 16
                    color: card.favourite ? theme.accent : theme.ink
                }
                HoverHandler { id: starHover }
                ToolTip.visible: starHover.hovered
                ToolTip.delay: 500
                ToolTip.text: card.favourite ? "Remove from favourites (F)" : "Add to favourites (F)"
            }

            Rectangle {
                visible: card.duration !== ""
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: 8
                radius: 4
                color: Qt.rgba(0.043, 0.047, 0.059, 0.8)
                width: durationLabel.implicitWidth + 12
                height: durationLabel.implicitHeight + 4
                Label {
                    id: durationLabel
                    anchors.centerIn: parent
                    text: card.duration
                    color: theme.ink
                    font.family: "JetBrains Mono"
                    font.pixelSize: 12
                    font.weight: Font.Medium
                    font.variableAxes: { "wght": 500 }  // variable font
                }
            }
        }

        Label {
            id: titleLabel
            anchors.top: thumbBox.bottom
            anchors.topMargin: 10
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            text: card.title
            elide: Text.ElideMiddle
            color: theme.ink
            font.pixelSize: 14
            font.weight: Font.Medium
        }

        Label {
            id: metaLabel
            anchors.top: titleLabel.bottom
            anchors.topMargin: 2
            anchors.left: titleLabel.left
            anchors.right: titleLabel.right
            text: [card.when, card.size, card.resolution].filter(s => s !== "").join("  ·  ")
            elide: Text.ElideRight
            color: theme.inkMuted
            font.pixelSize: 12
            font.weight: Font.Medium
        }

        Label {
            id: noteLabel
            anchors.top: metaLabel.bottom
            anchors.topMargin: 2
            anchors.left: titleLabel.left
            anchors.right: titleLabel.right
            text: card.note
            elide: Text.ElideRight
            color: theme.inkFaint
            font.pixelSize: 12
        }
    }

    HoverHandler {
        id: hover
        cursorShape: Qt.PointingHandCursor
    }
    TapHandler {
        acceptedButtons: Qt.LeftButton
        onTapped: (eventPoint) => {
            card.forceActiveFocus()
            const p = star.mapFromItem(card, eventPoint.position)
            if (star.visible && star.contains(p)) card.favouriteToggled()
            else card.open()
        }
    }
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: (eventPoint) => card.menuRequested(eventPoint.position.x, eventPoint.position.y)
    }
}
