// SPDX-License-Identifier: GPL-3.0-or-later
// Plays one clip, and trims it.
// Space: play/pause, ←/→: 5 s back/forward, M: mute, Esc: back,
// T: trim, I/O: trim start/end at the playhead, F: favourite, N: note,
// F2: rename, Delete: delete.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl
import QtQuick.Layouts
import QtMultimedia

FocusScope {
    id: root
    property var clip: ({})
    readonly property bool playing: media.playbackState === MediaPlayer.PlayingState
    readonly property real duration: media.duration

    // Trim selection, in ms. Used by Save trimmed clip and by Share.
    property bool trimming: false
    property real trimStart: 0
    property real trimEnd: 0
    readonly property bool savingTrim: library.exporting && library.exportKind === "trim"

    signal back()
    signal renameRequested()
    signal deleteRequested()
    signal favouriteRequested()
    signal noteRequested()
    signal shareRequested(real startMs, real endMs)

    function open(c) {
        clip = c
        trimming = false
        errorLabel.text = ""
        trimError.text = ""
        media.source = c.fileUrl
        media.play()
        forceActiveFocus()
    }
    function stop() {
        media.stop()
        media.source = ""
        trimming = false
    }
    function toggle() { playing ? media.pause() : media.play() }
    function seekBy(ms) { media.position = Math.max(0, Math.min(media.duration, media.position + ms)) }
    function timecode(ms) {
        const s = Math.floor(ms / 1000)
        return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0")
    }
    function timecodeFine(ms) {
        const tenths = Math.floor(ms / 100) % 10
        return timecode(ms) + "." + tenths
    }
    function startTrim() {
        trimStart = 0
        trimEnd = media.duration
        trimError.text = ""
        trimming = true
    }
    function setTrimStart(ms) { trimStart = Math.max(0, Math.min(ms, trimEnd - 500)) }
    function setTrimEnd(ms) { trimEnd = Math.min(media.duration, Math.max(ms, trimStart + 500)) }
    function saveTrim() {
        const err = library.trim(clip.clipId, Math.round(trimStart), Math.round(trimEnd))
        trimError.text = err
    }
    function share() {
        if (trimming) root.shareRequested(trimStart, trimEnd)
        else root.shareRequested(0, media.duration)
    }

    Keys.onSpacePressed: toggle()
    Keys.onLeftPressed: seekBy(-5000)
    Keys.onRightPressed: seekBy(5000)
    Keys.onEscapePressed: trimming && !savingTrim ? trimming = false : root.back()
    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_M) audio.muted = !audio.muted
        else if (event.key === Qt.Key_Delete) root.deleteRequested()
        else if (event.key === Qt.Key_F2) root.renameRequested()
        else if (event.key === Qt.Key_F && event.modifiers === Qt.NoModifier) root.favouriteRequested()
        else if (event.key === Qt.Key_N && event.modifiers === Qt.NoModifier) root.noteRequested()
        else if (event.key === Qt.Key_T && !savingTrim) trimming ? trimming = false : startTrim()
        else if (event.key === Qt.Key_I && trimming) setTrimStart(media.position)
        else if (event.key === Qt.Key_O && trimming) setTrimEnd(media.position)
        else return
        event.accepted = true
    }

    MediaPlayer {
        id: media
        audioOutput: AudioOutput { id: audio; volume: volume.value }
        videoOutput: video
        onErrorOccurred: (error, errorString) => errorLabel.text = "Can't play this clip: " + errorString
        // While trimming, play the selection on a loop.
        onPositionChanged: {
            if (root.trimming && root.playing && root.trimEnd > 0 && position >= root.trimEnd)
                position = root.trimStart
        }
    }

    Connections {
        target: library
        function onExportFailed(message) { if (root.savingTrim || root.trimming) trimError.text = message }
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
            Column {
                Layout.fillWidth: true
                Layout.leftMargin: 8
                Label {
                    width: parent.width
                    text: root.clip.title || ""
                    elide: Text.ElideMiddle
                    color: theme.ink
                    font.family: "Space Grotesk"
                    font.pixelSize: 20
                    font.weight: Font.DemiBold
                    font.variableAxes: { "wght": 600 }  // variable font
                }
                Label {
                    width: parent.width
                    visible: text !== ""
                    text: root.clip.note || ""
                    elide: Text.ElideRight
                    color: theme.inkMuted
                    font.pixelSize: 13
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: root.noteRequested() }
                }
            }
            HButton {
                iconName: root.clip.favourite ? "star-filled" : "star"
                checked: !!root.clip.favourite
                onClicked: root.favouriteRequested()
                Accessible.name: root.clip.favourite ? "Remove from favourites" : "Add to favourites"
                ToolTip.visible: hovered
                ToolTip.text: (root.clip.favourite ? "Remove from favourites" : "Add to favourites") + " (F)"
            }
            HButton {
                text: root.clip.note ? "Edit note" : "Note"
                onClicked: root.noteRequested()
                ToolTip.visible: hovered
                ToolTip.text: "A short note search can find (N)"
            }
            HButton {
                text: "Trim"
                iconName: "trim"
                enabled: !root.savingTrim && root.duration > 0
                onClicked: root.trimming ? root.trimming = false : root.startTrim()
                ToolTip.visible: hovered
                ToolTip.text: "Trim (T)"
            }
            HButton {
                text: "Share"
                iconName: "share"
                kind: root.trimming ? "ghost" : "primary"   // one amber action per view
                enabled: !library.exporting && root.duration > 0
                onClicked: root.share()
                ToolTip.visible: hovered
                ToolTip.text: root.trimming ? "Share the selection" : "Share a copy"
            }
            HButton { text: "Rename"; onClicked: root.renameRequested() }
            HButton {
                iconName: "folder"
                onClicked: library.showInFolder(root.clip.clipId)
                Accessible.name: "Show in folder"
                ToolTip.visible: hovered
                ToolTip.text: "Show in folder"
            }
            HButton {
                iconName: "delete"
                kind: "danger"
                onClicked: root.deleteRequested()
                Accessible.name: "Delete"
                ToolTip.visible: hovered
                ToolTip.text: "Delete (Del)"
            }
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

        // Trim panel
        Rectangle {
            Layout.fillWidth: true
            visible: root.trimming
            implicitHeight: trimRow.implicitHeight + 24
            color: theme.surfaceRaised
            Rectangle { width: parent.width; height: 1; color: theme.line }

            RowLayout {
                id: trimRow
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: 16
                spacing: 12

                Label {
                    text: "TRIM"
                    color: theme.accentText
                    font.family: "JetBrains Mono"
                    font.pixelSize: 11
                    font.weight: Font.DemiBold
                    font.variableAxes: { "wght": 600 }  // variable font
                    font.letterSpacing: 1.3
                }
                Label {
                    text: root.timecodeFine(root.trimStart) + " – " + root.timecodeFine(root.trimEnd)
                          + "  ·  " + ((root.trimEnd - root.trimStart) / 1000).toFixed(1) + " s"
                    color: theme.ink
                    font.family: "JetBrains Mono"
                    font.pixelSize: 13
                    font.weight: Font.Medium
                    font.variableAxes: { "wght": 500 }  // variable font
                    font.features: { "tnum": 1 }
                }
                Label {
                    id: trimError
                    Layout.fillWidth: true
                    visible: text !== ""
                    text: ""
                    elide: Text.ElideRight
                    color: theme.accentText
                    font.pixelSize: 12
                }
                Item { Layout.fillWidth: true; visible: !trimError.visible }

                // While saving: progress instead of the buttons
                ProgressBar {
                    id: trimProgress
                    visible: root.savingTrim
                    implicitWidth: 160
                    value: library.exportProgress
                    background: Rectangle { implicitHeight: 6; radius: 3; color: theme.surfaceSunken }
                    contentItem: Item {
                        Rectangle {
                            width: trimProgress.visualPosition * parent.width
                            height: parent.height
                            radius: 3
                            color: theme.accent
                        }
                    }
                }
                Label {
                    visible: root.savingTrim
                    text: "Saving " + Math.round(library.exportProgress * 100) + "%"
                    color: theme.inkMuted
                    font.family: "JetBrains Mono"
                    font.pixelSize: 12
                }

                HButton {
                    visible: !root.savingTrim
                    text: "Set start"
                    onClicked: root.setTrimStart(media.position)
                    ToolTip.visible: hovered
                    ToolTip.text: "Start at the playhead (I)"
                }
                HButton {
                    visible: !root.savingTrim
                    text: "Set end"
                    onClicked: root.setTrimEnd(media.position)
                    ToolTip.visible: hovered
                    ToolTip.text: "End at the playhead (O)"
                }
                HButton {
                    text: "Cancel"
                    onClicked: root.savingTrim ? library.cancelExport() : root.trimming = false
                }
                HButton {
                    visible: !root.savingTrim
                    text: "Save trimmed clip"
                    kind: "primary"
                    enabled: !library.exporting
                    onClicked: root.saveTrim()
                    ToolTip.visible: hovered
                    ToolTip.text: "Saves a new clip; the original stays as it is."
                }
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

                Item {
                    Layout.fillWidth: true
                    implicitHeight: 32

                    TimelineSlider {
                        id: timeline
                        anchors.fill: parent
                        from: 0
                        to: Math.max(1, media.duration)
                        enabled: media.seekable
                        onMoved: media.position = value
                        Binding on value {
                            value: media.position
                            when: !timeline.pressed
                        }
                    }
                    TrimBar {
                        visible: root.trimming
                        x: timeline.leftPadding
                        width: timeline.availableWidth
                        y: (parent.height - height) / 2
                        height: 14
                        duration: Math.max(1, media.duration)
                        start: root.trimStart
                        end: root.trimEnd
                        enabled: !root.savingTrim
                        onStartMoved: (ms) => { root.trimStart = ms; media.position = ms }
                        onEndMoved: (ms) => { root.trimEnd = ms; media.position = ms }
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
