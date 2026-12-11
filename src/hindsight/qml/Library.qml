// SPDX-License-Identifier: GPL-3.0-or-later
// The library window: a grid of clips, and the player.
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl
import QtQuick.Layouts

ApplicationWindow {
    id: win
    width: 1120
    height: 740
    minimumWidth: 640
    minimumHeight: 480
    visible: false
    title: showSettings ? "Settings – Hindsight"
         : currentClip >= 0 && player.clip.title ? player.clip.title + " – Hindsight" : "Hindsight"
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
    property bool showSettings: false
    property var actionClip: ({})   // the clip a menu or dialog acts on

    function openClip(id) {
        showSettings = false
        currentClip = id
        player.open(library.clip(id))
    }
    function closePlayer() {
        player.stop()
        currentClip = -1
        showSettings = false
        grid.forceActiveFocus()
    }
    function openSettings() {
        player.stop()
        currentClip = -1
        showSettings = true
        settingsPage.forceActiveFocus()
    }
    function askRename(id) {
        actionClip = library.clip(id)
        renameDialog.open()
    }
    function askDelete(id) {
        actionClip = library.clip(id)
        deleteDialog.open()
    }
    function askNote(id) {
        actionClip = library.clip(id)
        noteDialog.open()
    }
    function toggleFavourite(id) {
        const clip = library.clip(id)
        const err = library.setFavourite(id, !clip.favourite)
        if (err) { showToast("Couldn't change favourites", err); return }
        if (currentClip === id) player.clip = library.clip(id)
    }

    onClosing: player.stop()   // the window only hides; Hindsight keeps running in the tray

    function askShare(id, startMs, endMs) {
        shareDialog.clipId = id
        shareDialog.startMs = startMs
        shareDialog.endMs = endMs
        shareDialog.open()
    }
    function showToast(title, body) {
        toast.title = title
        toast.body = body
        toast.show()
    }

    Connections {
        target: library
        function onClipRemoved(id) { if (id === win.currentClip) win.closePlayer() }
        function onExportFinished(kind, path, url, size, newId) {
            if (kind === "trim") {
                win.openClip(newId)
                win.showToast("Trimmed clip saved", "The original is still in your library.")
            }
        }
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
                text: (library.filtered ? clips.count + " of " + library.totalCount
                                        : clips.count) + (library.totalCount === 1 ? " clip" : " clips")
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
            HButton {
                iconName: "settings"
                onClicked: win.showSettings ? win.closePlayer() : win.openSettings()
                Accessible.name: "Settings"
                ToolTip.visible: hovered
                ToolTip.text: "Settings"
            }
        }
    }

    StackLayout {
        anchors.fill: parent
        currentIndex: win.showSettings ? 2 : win.currentClip < 0 ? 0 : 1

        ColumnLayout {
          spacing: 0

          // Search, favourites, game and sort
          RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 24
            Layout.rightMargin: 24
            Layout.topMargin: 16
            visible: library.totalCount > 0
            spacing: 8

            TextField {
                id: searchField
                Layout.fillWidth: true
                Layout.maximumWidth: 360
                implicitHeight: 36
                leftPadding: 38
                placeholderText: "Search names, games and notes"
                color: theme.ink
                placeholderTextColor: theme.inkFaint
                selectionColor: theme.accent
                selectedTextColor: theme.onAccent
                onTextEdited: library.setQuery(text)
                Keys.onEscapePressed: {
                    if (text !== "") { text = ""; library.setQuery("") }
                    else grid.forceActiveFocus()
                }
                Keys.onDownPressed: grid.forceActiveFocus()
                Accessible.name: "Search clips"
                Connections {
                    target: library
                    function onFilterChanged() {
                        if (searchField.text !== library.query) searchField.text = library.query
                    }
                }
                ColorImage {
                    x: 12
                    anchors.verticalCenter: parent.verticalCenter
                    source: theme.brandDir + "/svg/ui/search.svg"
                    sourceSize.width: 18
                    sourceSize.height: 18
                    color: theme.inkMuted
                }
                background: Rectangle {
                    radius: 8
                    color: theme.surfaceSunken
                    border.width: searchField.activeFocus ? 2 : 1
                    border.color: searchField.activeFocus ? theme.focusRing : theme.lineStrong
                }
            }
            HButton {
                text: "Favourites"
                iconName: checked ? "star-filled" : "star"
                checkable: true
                checked: library.favouritesOnly
                onToggled: library.setFavouritesOnly(checked)
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: "Show only starred clips"
            }
            Item { Layout.fillWidth: true }
            HCombo {
                visible: library.games.length > 0
                implicitWidth: 200
                model: [{ "value": "", "label": "All games" }].concat(
                           library.games.map(g => ({ "value": g, "label": g })))
                current: library.gameFilter
                onPicked: (v) => library.setGameFilter(v)
                Accessible.name: "Show clips from"
            }
            HCombo {
                implicitWidth: 170
                model: library.sorts
                current: library.sort
                onPicked: (v) => library.setSort(v)
                Accessible.name: "Sort clips"
            }
          }

          Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // Empty library
            Column {
                anchors.centerIn: parent
                visible: library.totalCount === 0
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

            // Nothing matches the search or filters
            Column {
                anchors.centerIn: parent
                visible: library.totalCount > 0 && clips.count === 0
                spacing: 12
                width: Math.min(parent.width - 48, 420)
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "No matching clips"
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
                    text: library.favouritesOnly && library.query.trim() === "" && library.gameFilter === ""
                          ? "Star a clip to add it to your favourites."
                          : "Try another search, or show all clips."
                }
                HButton {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Show all clips"
                    onClicked: library.clearFilters()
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
                cellHeight: Math.round((cellWidth - 32) * 9 / 16) + 100
                model: clips
                delegate: ClipCard {
                    width: grid.cellWidth
                    height: grid.cellHeight
                    focus: GridView.isCurrentItem
                    onOpen: win.openClip(clipId)
                    onFavouriteToggled: win.toggleFavourite(clipId)
                    onMenuRequested: (x, y) => {
                        win.actionClip = library.clip(clipId)
                        clipMenu.popup(this, x, y)
                    }
                }
                ScrollBar.vertical: ScrollBar {}
            }
          }
        }

        Player {
            id: player
            onBack: win.closePlayer()
            onRenameRequested: win.askRename(player.clip.clipId)
            onDeleteRequested: win.askDelete(player.clip.clipId)
            onFavouriteRequested: win.toggleFavourite(player.clip.clipId)
            onNoteRequested: win.askNote(player.clip.clipId)
            onShareRequested: (startMs, endMs) => win.askShare(player.clip.clipId, startMs, endMs)
        }

        SettingsPage {
            id: settingsPage
            onBack: win.closePlayer()
        }
    }

    Menu {
        id: clipMenu
        MenuItem { text: "Play"; onTriggered: win.openClip(win.actionClip.clipId) }
        MenuItem {
            text: "Share…"
            enabled: !library.exporting && win.actionClip.durationSeconds > 0
            onTriggered: win.askShare(win.actionClip.clipId, 0, win.actionClip.durationSeconds * 1000)
        }
        MenuItem {
            text: "Trim…"
            onTriggered: { win.openClip(win.actionClip.clipId); player.startTrim() }
        }
        MenuItem {
            text: win.actionClip.favourite ? "Remove from favourites" : "Add to favourites"
            onTriggered: win.toggleFavourite(win.actionClip.clipId)
        }
        MenuItem {
            text: win.actionClip.note ? "Edit note…" : "Add note…"
            onTriggered: win.askNote(win.actionClip.clipId)
        }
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
        id: noteDialog
        title: "Note"
        property string error: ""
        onAboutToShow: {
            error = ""
            noteField.text = win.actionClip.note || ""
            noteField.selectAll()
            noteField.forceActiveFocus()
        }
        function accept_() {
            const err = library.setNote(win.actionClip.clipId, noteField.text)
            if (err) { error = err; return }
            if (win.currentClip === win.actionClip.clipId) player.clip = library.clip(win.currentClip)
            close()
        }

        contentItem: Column {
            spacing: 8
            TextField {
                id: noteField
                width: parent.width
                maximumLength: 200
                placeholderText: "What happened in this clip?"
                color: theme.ink
                placeholderTextColor: theme.inkFaint
                selectionColor: theme.accent
                selectedTextColor: theme.onAccent
                onAccepted: noteDialog.accept_()
                background: Rectangle {
                    implicitHeight: 40
                    radius: 8
                    color: theme.surfaceSunken
                    border.width: noteField.activeFocus ? 2 : 1
                    border.color: noteField.activeFocus ? theme.focusRing : theme.lineStrong
                }
            }
            Label {
                width: parent.width
                visible: noteDialog.error !== ""
                text: noteDialog.error
                wrapMode: Text.WordWrap
                color: theme.accentText
                font.pixelSize: 12
            }
            Label {
                width: parent.width
                text: "Search finds clips by their note too. Leave it empty to remove the note."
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
            HButton { text: "Save"; kind: "primary"; onClicked: noteDialog.accept_() }
            HButton { text: "Cancel"; onClicked: noteDialog.close() }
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

    HDialog {
        id: shareDialog
        title: state === "done" ? "Your copy is ready" : "Share a copy"
        closePolicy: state === "exporting" ? Popup.NoAutoClose : Popup.CloseOnEscape | Popup.CloseOnPressOutside
        property int clipId: -1
        property real startMs: 0
        property real endMs: 0
        property string presetId: "discord"
        property string state: "choose"   // choose, exporting, done, error
        property string resultPath: ""
        property string resultUrl: ""
        property string resultSize: ""
        property string error: ""
        readonly property var presets: library.sharePresets()
        readonly property bool whole: startMs <= 0 && Math.abs(endMs - (player.duration || endMs)) < 50

        onAboutToShow: { state = "choose"; error = "" }
        function start() {
            const err = library.share(clipId, presetId, Math.round(startMs), Math.round(endMs))
            if (err) { error = err; state = "error" } else state = "exporting"
        }

        Connections {
            target: library
            function onExportFinished(kind, path, url, size, newId) {
                if (kind !== "share") return
                shareDialog.resultPath = path
                shareDialog.resultUrl = url
                shareDialog.resultSize = size
                shareDialog.state = "done"
            }
            function onExportFailed(message) {
                if (shareDialog.state !== "exporting") return
                shareDialog.error = message
                shareDialog.state = "error"
            }
        }

        contentItem: Column {
            spacing: 12

            Label {
                width: parent.width
                visible: shareDialog.state === "choose"
                text: (shareDialog.whole ? "Whole clip" : "Your trim selection") + "  ·  "
                      + ((shareDialog.endMs - shareDialog.startMs) / 1000).toFixed(1) + " s"
                color: theme.inkMuted
                font.family: "JetBrains Mono"
                font.pixelSize: 12
            }

            Repeater {
                model: shareDialog.state === "choose" ? shareDialog.presets : []
                delegate: Rectangle {
                    id: option
                    required property var modelData
                    readonly property bool selected: shareDialog.presetId === modelData.id
                    width: parent.width
                    implicitHeight: optionText.implicitHeight + 20
                    radius: 8
                    color: selected ? theme.accentSoft : optionHover.hovered ? theme.surface : "transparent"
                    border.width: selected ? 2 : 1
                    border.color: selected ? theme.accent : theme.line
                    Column {
                        id: optionText
                        anchors.verticalCenter: parent.verticalCenter
                        x: 14
                        width: parent.width - 28
                        spacing: 2
                        Label { text: option.modelData.label; color: theme.ink; font.weight: Font.Medium }
                        Label {
                            width: parent.width
                            text: option.modelData.detail
                            wrapMode: Text.WordWrap
                            color: theme.inkMuted
                            font.pixelSize: 12
                        }
                    }
                    HoverHandler { id: optionHover; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: shareDialog.presetId = option.modelData.id }
                }
            }

            // Exporting
            Column {
                width: parent.width
                visible: shareDialog.state === "exporting"
                spacing: 8
                ProgressBar {
                    id: shareProgress
                    width: parent.width
                    value: library.exportProgress
                    background: Rectangle { implicitHeight: 6; radius: 3; color: theme.surfaceSunken }
                    contentItem: Item {
                        Rectangle {
                            width: shareProgress.visualPosition * parent.width
                            height: parent.height
                            radius: 3
                            color: theme.accent
                        }
                    }
                }
                Label {
                    text: "Exporting  " + Math.round(library.exportProgress * 100) + "%"
                    color: theme.inkMuted
                    font.family: "JetBrains Mono"
                    font.pixelSize: 12
                }
            }

            // Done: a file you can drag out
            Rectangle {
                id: fileChip
                width: parent.width
                visible: shareDialog.state === "done"
                implicitHeight: 56
                radius: 8
                color: theme.surfaceSunken
                border.width: 1
                border.color: chipHover.hovered ? theme.accent : theme.lineStrong

                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    x: 14
                    spacing: 12
                    ColorImage {
                        anchors.verticalCenter: parent.verticalCenter
                        source: theme.brandDir + "/svg/ui/share.svg"
                        sourceSize.width: 20
                        sourceSize.height: 20
                        color: theme.accent
                    }
                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        Label {
                            width: fileChip.width - 70
                            text: shareDialog.resultPath.split("/").pop()
                            elide: Text.ElideMiddle
                            color: theme.ink
                            font.weight: Font.Medium
                        }
                        Label {
                            text: shareDialog.resultSize + "  ·  drag me"
                            color: theme.inkMuted
                            font.family: "JetBrains Mono"
                            font.pixelSize: 12
                        }
                    }
                }

                HoverHandler { id: chipHover; cursorShape: Qt.OpenHandCursor }
                DragHandler { id: chipDrag; target: null }
                Drag.active: chipDrag.active
                Drag.dragType: Drag.Automatic
                Drag.supportedActions: Qt.CopyAction
                // file URL plus a portal transfer key, so Flatpak apps can read it
                Drag.mimeData: shareDialog.state === "done" ? library.dragData(shareDialog.resultPath) : ({})
            }
            Label {
                width: parent.width
                visible: shareDialog.state === "done"
                text: "Drag it into Discord or a browser, or copy it and paste it there. Copies are kept in Shared in your clips folder."
                wrapMode: Text.WordWrap
                color: theme.inkFaint
                font.pixelSize: 12
            }

            Label {
                width: parent.width
                visible: shareDialog.state === "error"
                text: shareDialog.error
                wrapMode: Text.WordWrap
                color: theme.ink
            }
        }

        footer: Row {
            layoutDirection: Qt.RightToLeft
            spacing: 8
            padding: 24
            topPadding: 0

            // choose
            HButton { visible: shareDialog.state === "choose"; text: "Export"; kind: "primary"; onClicked: shareDialog.start() }
            HButton { visible: shareDialog.state === "choose"; text: "Cancel"; onClicked: shareDialog.close() }
            // exporting
            HButton { visible: shareDialog.state === "exporting"; text: "Cancel"; onClicked: library.cancelExport() }
            // done
            HButton { visible: shareDialog.state === "done"; text: "Done"; kind: "primary"; onClicked: shareDialog.close() }
            HButton {
                id: copyButton
                visible: shareDialog.state === "done"
                property bool copied: false
                text: copied ? "Copied" : "Copy file"
                onClicked: copied = library.copyFile(shareDialog.resultPath) === ""
                Connections { target: shareDialog; function onAboutToShow() { copyButton.copied = false } }
            }
            HButton { visible: shareDialog.state === "done"; iconName: "folder"; text: "Show in folder"; onClicked: library.showFile(shareDialog.resultPath) }
            // error
            HButton { visible: shareDialog.state === "error"; text: "Close"; onClicked: shareDialog.close() }
        }
    }

    Shortcut {
        sequences: [StandardKey.Find]
        enabled: !win.showSettings && win.currentClip < 0 && library.totalCount > 0
        onActivated: { searchField.forceActiveFocus(); searchField.selectAll() }
    }

    // A short confirmation at the bottom of the window.
    Rectangle {
        id: toast
        property string title: ""
        property string body: ""
        function show() { opacity = 1; yOffset = 0; hideTimer.restart() }
        property real yOffset: 8
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height - height - 88 + yOffset   // above the player controls
        width: toastText.implicitWidth + 32
        height: toastText.implicitHeight + 24
        radius: 12
        color: theme.surfaceRaised
        border.width: 1
        border.color: Qt.rgba(1, 0.69, 0.125, 0.5)
        opacity: 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        Behavior on yOffset { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        Column {
            id: toastText
            anchors.centerIn: parent
            spacing: 2
            Label { text: toast.title; color: theme.ink; font.weight: Font.DemiBold }
            Label { text: toast.body; color: theme.inkMuted; font.pixelSize: 12 }
        }
        Timer { id: hideTimer; interval: 2500; onTriggered: { toast.opacity = 0; toast.yOffset = 8 } }
    }
}
