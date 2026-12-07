// SPDX-License-Identifier: GPL-3.0-or-later
// Settings. Every change applies (and is saved) right away.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

FocusScope {
    id: page
    signal back()

    property string error: ""
    function apply(key, value) { page.error = settings.set(key, value) }

    Keys.onEscapePressed: page.back()
    onVisibleChanged: if (visible) { page.error = ""; settings.refreshDevices() }

    // One row: what it is on the left, the control on the right.
    component Row_: RowLayout {
        id: row
        property string title
        property string detail: ""
        default property alias control: holder.data
        Layout.fillWidth: true
        spacing: 24
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            // fillWidth on a child, or the column can't grow past its content
            Label { Layout.fillWidth: true; text: row.title; color: theme.ink; font.weight: Font.Medium }
            Label {
                Layout.fillWidth: true
                visible: row.detail !== ""
                text: row.detail
                wrapMode: Text.WordWrap
                color: theme.inkMuted
                font.pixelSize: 12
            }
        }
        Item {
            id: holder
            implicitWidth: childrenRect.width
            implicitHeight: childrenRect.height
        }
    }

    component Section: ColumnLayout {
        id: section
        property string title
        property string note: ""
        default property alias rows: body.data
        Layout.fillWidth: true
        spacing: 12
        Label {
            text: section.title
            color: theme.ink
            font.family: "Space Grotesk"
            font.pixelSize: 18
            font.weight: Font.DemiBold
            font.variableAxes: { "wght": 600 }  // variable font
        }
        Label {
            Layout.fillWidth: true
            visible: section.note !== ""
            text: section.note
            wrapMode: Text.WordWrap
            color: theme.inkFaint
            font.pixelSize: 12
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: body.implicitHeight + 32
            radius: 12
            color: theme.surface
            border.color: theme.line
            ColumnLayout {
                id: body
                x: 16
                y: 16
                width: parent.width - 32
                spacing: 16
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 16
            spacing: 8
            HButton { text: "Library"; iconName: "back"; onClicked: page.back() }
            Label {
                Layout.leftMargin: 8
                text: "Settings"
                color: theme.ink
                font.family: "Space Grotesk"
                font.pixelSize: 20
                font.weight: Font.DemiBold
                font.variableAxes: { "wght": 600 }  // variable font
            }
            Item { Layout.fillWidth: true }
            Label {
                text: "v" + settings.version
                color: theme.inkMuted
                font.family: "JetBrains Mono"
                font.pixelSize: 12
                Accessible.name: "Version " + settings.version
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.leftMargin: 16
            Layout.rightMargin: 16
            visible: page.error !== ""
            implicitHeight: errorText.implicitHeight + 20
            radius: 8
            color: theme.surfaceRaised
            border.color: theme.rec
            Label {
                id: errorText
                x: 12
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 24
                text: page.error
                wrapMode: Text.WordWrap
                color: theme.ink
            }
        }

        ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            clip: true

            ColumnLayout {
                x: Math.max(16, (scroll.availableWidth - width) / 2)
                width: Math.min(720, scroll.availableWidth - 32)
                spacing: 28

                Item { implicitHeight: 4 }

                Section {
                    title: "Replay buffer"
                    note: "Changing length, quality, frame rate or screen restarts the buffer, so what's in it now is lost."
                    Row_ {
                        title: "Only while gaming"
                        detail: "The buffer starts when a game gets focus and stops when it closes. Alt-tabbed parts of clips show \"Game not in focus\" instead of your screen. Needs KDE Plasma."
                        HSwitch {
                            checked: settings.values.onlyGames
                            onToggled: page.apply("onlyGames", checked)
                            Accessible.name: "Only run the buffer while gaming"
                        }
                    }
                    Row_ {
                        title: "Length"
                        detail: "How much is saved when you press " + (settings.hotkey || "the hotkey") + ". Longer buffers use more memory."
                        HCombo {
                            model: settings.bufferChoices
                            current: settings.values.bufferSeconds
                            onPicked: (v) => page.apply("bufferSeconds", v)
                        }
                    }
                    Row_ {
                        title: "Quality"
                        detail: "Higher quality makes bigger clips."
                        HCombo {
                            model: settings.qualityChoices
                            current: settings.values.quality
                            onPicked: (v) => page.apply("quality", v)
                        }
                    }
                    Row_ {
                        title: "Frame rate"
                        HCombo {
                            model: settings.fpsChoices
                            current: settings.values.fps
                            onPicked: (v) => page.apply("fps", v)
                        }
                    }
                    Row_ {
                        title: "Screen"
                        detail: "Automatic records your first monitor, or asks the desktop if Hindsight can't capture monitors directly."
                        HCombo {
                            model: settings.captures
                            current: settings.values.capture
                            onPicked: (v) => page.apply("capture", v)
                        }
                    }
                }

                Section {
                    title: "Audio"
                    note: "Both are mixed into one track."
                    Row_ {
                        title: "Desktop audio"
                        detail: "Game and app sound."
                        Row {
                            spacing: 12
                            HCombo {
                                enabled: settings.values.desktopAudio
                                model: settings.outputs
                                current: settings.values.desktopAudioDevice
                                onPicked: (v) => page.apply("desktopAudioDevice", v)
                            }
                            HSwitch {
                                anchors.verticalCenter: parent.verticalCenter
                                checked: settings.values.desktopAudio
                                onToggled: page.apply("desktopAudio", checked)
                                Accessible.name: "Record desktop audio"
                            }
                        }
                    }
                    Row_ {
                        title: "Microphone"
                        detail: "Your voice."
                        Row {
                            spacing: 12
                            HCombo {
                                enabled: settings.values.microphone
                                model: settings.inputs
                                current: settings.values.microphoneDevice
                                onPicked: (v) => page.apply("microphoneDevice", v)
                            }
                            HSwitch {
                                anchors.verticalCenter: parent.verticalCenter
                                checked: settings.values.microphone
                                onToggled: page.apply("microphone", checked)
                                Accessible.name: "Record the microphone"
                            }
                        }
                    }
                }

                Section {
                    title: "Clips"
                    Row_ {
                        title: "Save clips to"
                        detail: settings.values.saveDirShort
                        HButton {
                            text: "Change…"
                            iconName: "folder"
                            onClicked: page.error = settings.chooseFolder()
                        }
                    }
                    Row_ {
                        title: "A folder per game"
                        detail: "Clips from a game go into a folder named after it. Hindsight recognises Steam games, games started from Lutris, Heroic or Wine, and other full-screen games."
                        HSwitch {
                            checked: settings.values.gameFolders
                            onToggled: page.apply("gameFolders", checked)
                            Accessible.name: "Put clips in a folder per game"
                        }
                    }
                    Row_ {
                        title: "Save clip shortcut"
                        detail: settings.hotkey
                                ? "Your desktop owns this key. Change it in its keyboard shortcut settings."
                                : "No key is set. Set one in your desktop's keyboard shortcut settings, or bind hindsight save."
                        Row {
                            spacing: 12
                            Rectangle {
                                visible: settings.hotkey !== ""
                                anchors.verticalCenter: parent.verticalCenter
                                radius: 4
                                color: theme.surfaceSunken
                                border.color: theme.lineStrong
                                width: keyLabel.implicitWidth + 16
                                height: 28
                                Label {
                                    id: keyLabel
                                    anchors.centerIn: parent
                                    text: settings.hotkey
                                    color: theme.ink
                                    font.family: "JetBrains Mono"
                                    font.pixelSize: 13
                                    font.weight: Font.DemiBold
                                    font.variableAxes: { "wght": 600 }  // variable font
                                }
                            }
                            HButton {
                                visible: settings.canChangeShortcut
                                text: "Change…"
                                iconName: "hotkey"
                                onClicked: page.error = settings.changeShortcut()
                            }
                        }
                    }
                }

                Section {
                    title: "Sounds"
                    Row_ {
                        title: "Play a sound when a clip is saved"
                        detail: "A different sound plays if saving fails. You may hear it in later clips."
                        HSwitch {
                            checked: settings.values.soundEnabled
                            onToggled: page.apply("soundEnabled", checked)
                            Accessible.name: "Play a sound when a clip is saved"
                        }
                    }
                    Row_ {
                        title: "Volume"
                        Row {
                            spacing: 12
                            TimelineSlider {
                                id: volumeSlider
                                anchors.verticalCenter: parent.verticalCenter
                                implicitWidth: 180
                                from: 0
                                to: 100
                                stepSize: 5
                                enabled: settings.values.soundEnabled
                                value: settings.values.soundVolume
                                onMoved: volumeApply.restart()
                                Accessible.name: "Sound volume"
                                Timer {   // save once the slider settles, not on every pixel
                                    id: volumeApply
                                    interval: 250
                                    onTriggered: page.apply("soundVolume", Math.round(volumeSlider.value))
                                }
                            }
                            Label {
                                anchors.verticalCenter: parent.verticalCenter
                                width: 40
                                text: Math.round(volumeSlider.value) + "%"
                                color: theme.inkMuted
                                font.family: "JetBrains Mono"
                                font.pixelSize: 13
                            }
                            HButton {
                                text: "Test"
                                iconName: "play"
                                onClicked: settings.testSound(Math.round(volumeSlider.value))
                            }
                        }
                    }
                }

                Item { implicitHeight: 16 }
            }
        }
    }
}
