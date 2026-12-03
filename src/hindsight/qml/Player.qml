// SPDX-License-Identifier: GPL-3.0-or-later
// Plays one clip. Space: play/pause, ←/→: 5 s back/forward, M: mute, Esc: back.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl
import QtQuick.Layouts
import QtMultimedia

FocusScope {
    id: root
    property var clip: ({})
    readonly property bool playing: media.playbackState === MediaPlayer.PlayingState

    signal back()
    signal renameRequested()
    signal deleteRequested()

    function open(c) {
        clip = c
        errorLabel.text = ""
        media.source = c.fileUrl
        media.play()
        forceActiveFocus()
    }
    function stop() {
        media.stop()
        media.source = ""
    }
    function toggle() { playing ? media.pause() : media.play() }
    function seekBy(ms) { media.position = Math.max(0, Math.min(media.duration, media.position + ms)) }
    function timecode(ms) {
        const s = Math.floor(ms / 1000)
        return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0")
    }

    Keys.onSpacePressed: toggle()
    Keys.onLeftPressed: seekBy(-5000)
    Keys.onRightPressed: seekBy(5000)
    Keys.onEscapePressed: root.back()
    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_M) { audio.muted = !audio.muted; event.accepted = true }
        else if (event.key === Qt.Key_Delete) { root.deleteRequested(); event.accepted = true }
        else if (event.key === Qt.Key_F2) { root.renameRequested(); event.accepted = true }
    }

    MediaPlayer {
        id: media
        audioOutput: AudioOutput { id: audio; volume: volume.value }
        videoOutput: video
        onErrorOccurred: (error, errorString) => errorLabel.text = "Can't play this clip: " + errorString
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            spacing: 8

            HButton {
                text: "Library"
                iconName: "back"
                onClicked: root.back()
            }
            Label {
                Layout.fillWidth: true
                Layout.leftMargin: 8
                text: root.clip.title || ""
                elide: Text.ElideMiddle
                color: theme.ink
                font.family: "Space Grotesk"
                font.pixelSize: 20
                font.weight: Font.DemiBold
                font.variableAxes: { "wght": 600 }  // variable font
            }
            HButton { text: "Rename"; onClicked: root.renameRequested() }
            HButton { text: "Show in folder"; iconName: "folder"; onClicked: library.showInFolder(root.clip.clipId) }
            HButton { text: "Delete"; iconName: "delete"; kind: "danger"; onClicked: root.deleteRequested() }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: theme.surfaceSunken

            VideoOutput {
                id: video
                anchors.fill: parent
            }
            TapHandler { onTapped: { root.forceActiveFocus(); root.toggle() } }

            Label {
                id: errorLabel
                anchors.centerIn: parent
                width: Math.min(parent.width - 48, 520)
                visible: text !== ""
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
                color: theme.ink
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 64
            color: theme.surface

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 16
                spacing: 16

                // Play / pause
                RoundButton {
                    id: playButton
                    implicitWidth: 40
                    implicitHeight: 40
                    focusPolicy: Qt.StrongFocus
                    onClicked: root.toggle()
                    Accessible.name: root.playing ? "Pause" : "Play"
                    background: Rectangle {
                        radius: 20
                        color: playButton.down || playButton.hovered ? theme.accentHover : theme.accent
                        border.width: playButton.visualFocus ? 2 : 0
                        border.color: theme.focusRing
                    }
                    contentItem: Item {
                        ColorImage {
                            anchors.centerIn: parent
                            anchors.horizontalCenterOffset: root.playing ? 0 : 1  // optical centre of the triangle
                            source: theme.brandDir + "/svg/ui/" + (root.playing ? "pause" : "play") + ".svg"
                            sourceSize.width: 20
                            sourceSize.height: 20
                            color: theme.onAccent
                        }
                    }
                }

                Label {
                    text: root.timecode(media.position) + " / " + root.timecode(media.duration)
                    color: theme.inkMuted
                    font.family: "JetBrains Mono"
                    font.pixelSize: 13
                    font.weight: Font.Medium
                    font.variableAxes: { "wght": 500 }  // variable font
                    font.features: { "tnum": 1 }
                }

                TimelineSlider {
                    id: timeline
                    Layout.fillWidth: true
                    from: 0
                    to: Math.max(1, media.duration)
                    enabled: media.seekable
                    onMoved: media.position = value
                    Binding on value {
                        value: media.position
                        when: !timeline.pressed
                    }
                }

                HButton {
                    id: muteButton
                    iconName: audio.muted || volume.value === 0 ? "volume-muted" : "volume"
                    implicitWidth: 36
                    leftPadding: 8
                    rightPadding: 8
                    onClicked: audio.muted = !audio.muted
                    Accessible.name: audio.muted ? "Unmute" : "Mute"
                    ToolTip.visible: hovered
                    ToolTip.text: audio.muted ? "Unmute (M)" : "Mute (M)"
                }
                TimelineSlider {
                    id: volume
                    implicitWidth: 96
                    from: 0
                    to: 1
                    value: 1
                    opacity: audio.muted ? 0.4 : 1
                }
            }
        }
    }
}
