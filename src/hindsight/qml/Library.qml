// SPDX-License-Identifier: GPL-3.0-or-later
// The library window: a grid of clips, and the player.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ApplicationWindow {
    id: win
    width: 1120
    height: 740
    minimumWidth: 640
    minimumHeight: 480
    visible: false
    title: currentClip >= 0 && player.clip.title ? player.clip.title + " – Hindsight" : "Hindsight"
    color: theme.bg
    font.family: "Inter"
    font.pixelSize: 14

    palette {
        window: theme.bg
        windowText: theme.ink
        base: theme.surfaceSunken
        alternateBase: theme.surface
        text: theme.ink
        button: theme.surfaceRaised
        buttonText: theme.ink
        highlight: theme.accent
        highlightedText: theme.onAccent
        placeholderText: theme.inkFaint
        toolTipBase: theme.surfaceRaised
        toolTipText: theme.ink
        mid: theme.line
        dark: theme.lineStrong
    }

    property int currentClip: -1
    property var actionClip: ({})   // the clip a menu or dialog acts on

    function openClip(id) {
        currentClip = id
        player.open(library.clip(id))
    }
    function closePlayer() {
        player.stop()
        currentClip = -1
        grid.forceActiveFocus()
    }
    function askRename(id) {
        actionClip = library.clip(id)
        renameDialog.open()
    }
    function askDelete(id) {
        actionClip = library.clip(id)
        deleteDialog.open()
    }

    onClosing: player.stop()   // the window only hides; Hindsight keeps running in the tray

    Connections {
        target: library
        function onClipRemoved(id) { if (id === win.currentClip) win.closePlayer() }
    }

    header: Rectangle {
        implicitHeight: 64
        color: theme.surface
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: theme.line }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 24
            anchors.rightMargin: 16
            spacing: 12

            Image {
                source: theme.brandDir + "/svg/mark/hindsight-mark.svg"
                sourceSize.width: 32
                sourceSize.height: 32
            }
            Label {
                text: "Library"
                color: theme.ink
                font.family: "Space Grotesk"
                font.pixelSize: 24
                font.weight: Font.DemiBold
                font.variableAxes: { "wght": 600 }  // variable font
            }
            Label {
                text: clips.count === 1 ? "1 clip" : clips.count + " clips"
                color: theme.inkMuted
                font.family: "JetBrains Mono"
                font.pixelSize: 13
                Layout.alignment: Qt.AlignBaseline
            }
            Item { Layout.fillWidth: true }
            StatusPill {}
            HButton {
                text: "Open folder"
                iconName: "folder"
                onClicked: library.openFolder()
                ToolTip.visible: hovered
                ToolTip.text: library.clipsFolder
            }
        }
    }

    StackLayout {
        anchors.fill: parent
        currentIndex: win.currentClip < 0 ? 0 : 1

        Item {
            // Empty library
            Column {
                anchors.centerIn: parent
                visible: clips.count === 0
                spacing: 12
                width: Math.min(parent.width - 48, 420)

                Image {
                    anchors.horizontalCenter: parent.horizontalCenter
                    source: theme.brandDir + "/svg/mark/hindsight-mark.svg"
                    sourceSize.width: 72
                    sourceSize.height: 72
                }
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "No clips yet"
                    color: theme.ink
                    font.family: "Space Grotesk"
                    font.pixelSize: 24
                    font.weight: Font.DemiBold
                    font.variableAxes: { "wght": 600 }  // variable font
                }
                Label {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    color: theme.inkMuted
                    text: library.hotkey
                          ? "Press " + library.hotkey + " while you play to save the last " + library.bufferSeconds + " seconds."
                          : "Run hindsight save to save the last " + library.bufferSeconds + " seconds."
                }
            }

            GridView {
                id: grid
                anchors.fill: parent
                anchors.margins: 16
                visible: clips.count > 0
                clip: true
                focus: true
                keyNavigationEnabled: true
                boundsBehavior: Flickable.StopAtBounds
                readonly property int columns: Math.max(1, Math.floor(width / 280))
                cellWidth: Math.floor(width / columns)
                cellHeight: Math.round((cellWidth - 32) * 9 / 16) + 82
                model: clips
                delegate: ClipCard {
                    width: grid.cellWidth
                    height: grid.cellHeight
                    focus: GridView.isCurrentItem
                    onOpen: win.openClip(clipId)
                    onMenuRequested: (x, y) => {
                        win.actionClip = library.clip(clipId)
                        clipMenu.popup(this, x, y)
                    }
                }
                ScrollBar.vertical: ScrollBar {}
            }
        }

        Player {
            id: player
            onBack: win.closePlayer()
            onRenameRequested: win.askRename(player.clip.clipId)
            onDeleteRequested: win.askDelete(player.clip.clipId)
        }
    }

    Menu {
        id: clipMenu
        MenuItem { text: "Play"; onTriggered: win.openClip(win.actionClip.clipId) }
        MenuItem { text: "Rename…"; onTriggered: win.askRename(win.actionClip.clipId) }
        MenuItem { text: "Show in folder"; onTriggered: library.showInFolder(win.actionClip.clipId) }
        MenuSeparator {}
        MenuItem { text: "Delete…"; onTriggered: win.askDelete(win.actionClip.clipId) }
        background: Rectangle {
            implicitWidth: 200
            radius: 8
            color: theme.surfaceRaised
            border.color: theme.line
        }
    }

    component HDialog: Dialog {
        id: dialog
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(win.width - 48, 440)
        padding: 24
        topPadding: 8
        background: Rectangle { radius: 12; color: theme.surfaceRaised; border.color: theme.line }
        Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.5) }
        header: Label {
            text: dialog.title
            padding: 24
            bottomPadding: 8
            color: theme.ink
            font.family: "Space Grotesk"
            font.pixelSize: 20
            font.weight: Font.DemiBold
            font.variableAxes: { "wght": 600 }  // variable font
        }
    }

    HDialog {
        id: renameDialog
        title: "Rename clip"
        property string error: ""
        onAboutToShow: {
            error = ""
            nameField.text = win.actionClip.title || ""
            nameField.selectAll()
            nameField.forceActiveFocus()
        }
        function accept_() {
            const err = library.rename(win.actionClip.clipId, nameField.text)
            if (err) { error = err; return }
            if (win.currentClip === win.actionClip.clipId) player.clip = library.clip(win.currentClip)
            close()
        }

        contentItem: Column {
            spacing: 8
            TextField {
                id: nameField
                width: parent.width
                color: theme.ink
                selectionColor: theme.accent
                selectedTextColor: theme.onAccent
                onAccepted: renameDialog.accept_()
                background: Rectangle {
                    implicitHeight: 40
                    radius: 8
                    color: theme.surfaceSunken
                    border.width: nameField.activeFocus ? 2 : 1
                    border.color: nameField.activeFocus ? theme.focusRing : theme.lineStrong
                }
            }
            Label {
                width: parent.width
                visible: renameDialog.error !== ""
                text: renameDialog.error
                wrapMode: Text.WordWrap
                color: theme.accentText
                font.pixelSize: 12
            }
            Label {
                width: parent.width
                text: "This renames the file in " + library.clipsFolder + " too."
                wrapMode: Text.WordWrap
                color: theme.inkFaint
                font.pixelSize: 12
            }
        }
        footer: Row {
            layoutDirection: Qt.RightToLeft
            spacing: 8
            padding: 24
            topPadding: 0
            HButton { text: "Rename"; kind: "primary"; onClicked: renameDialog.accept_() }
            HButton { text: "Cancel"; onClicked: renameDialog.close() }
        }
    }

    HDialog {
        id: deleteDialog
        title: "Delete this clip?"
        property string error: ""
        onAboutToShow: error = ""

        contentItem: Column {
            spacing: 8
            Label {
                width: parent.width
                wrapMode: Text.WordWrap
                color: theme.inkMuted
                text: "“" + (win.actionClip.title || "") + "” goes to the trash. You can restore it from there."
            }
            Label {
                width: parent.width
                visible: deleteDialog.error !== ""
                text: deleteDialog.error
                wrapMode: Text.WordWrap
                color: theme.accentText
                font.pixelSize: 12
            }
        }
        footer: Row {
            layoutDirection: Qt.RightToLeft
            spacing: 8
            padding: 24
            topPadding: 0
            HButton {
                text: "Delete"
                kind: "danger"
                onClicked: {
                    const err = library.remove(win.actionClip.clipId)
                    if (err) deleteDialog.error = err
                    else deleteDialog.close()
                }
            }
            HButton { id: cancelDelete; text: "Cancel"; onClicked: deleteDialog.close() }
        }
        onOpened: cancelDelete.forceActiveFocus()
    }
}
