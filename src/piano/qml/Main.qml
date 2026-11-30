import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Particles

ApplicationWindow {
    id: window
    width: 1500; height: 850; minimumWidth: 960; minimumHeight: 600
    visible: true
    title: "Piano Tutor — Clair de lune"
    color: "#090b10"
    property var s: tutor.state
    property var cfg: tutor.config
    property int sheetPage: 0
    property real sheetZoom: 1
    property string pointsText: ""
    property real pointOpacity: 0
    property bool settingsOpen: false
    function focusPractice() { practice.forceActiveFocus(); }

    Shortcut { sequence: "F11"; onActivated: window.visibility = window.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen; }
    Shortcut { sequence: "Escape"; onActivated: { window.visibility = Window.Windowed; settingsOpen = false; } }
    Shortcut { sequence: "Ctrl+O"; onActivated: scoreDialog.open(); }
    Shortcut { sequence: "Ctrl+P"; onActivated: { tutor.panic(); focusPractice(); } }
    FileDialog { id: scoreDialog; title: "Open MIDI or MusicXML"; nameFilters: ["Scores (*.mid *.midi *.mxl *.xml *.musicxml)"]; onAccepted: { tutor.load( selectedFile.toString() ); focusPractice(); } }
    FileDialog { id: pdfDialog; title: "Open reference PDF"; nameFilters: ["PDF (*.pdf)"]; onAccepted: { tutor.setPdf( selectedFile.toString() ); sheetPage = 0; } }
    FileDialog { id: soundfontDialog; title: "Choose SF2 piano soundfont"; nameFilters: ["Soundfont (*.sf2)"]; onAccepted: tutor.setSoundfont( selectedFile.toString() ); }
    ColorDialog { id: colorDialog; title: "Note and required-key colour"; selectedColor: cfg.noteColor; onAccepted: tutor.configure( "noteColor", selectedColor.toString() ); }

    Connections {
        target: tutor
        function onPopup( text ) { window.pointsText = text; window.pointOpacity = 1; popupFade.restart(); }
    }
    NumberAnimation { id: popupFade; target: window; property: "pointOpacity"; from: 1; to: 0; duration: 1300; }

    ColumnLayout {
        anchors.fill: parent; spacing: 0
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: 74; color: "#141821"
            RowLayout {
                anchors.fill: parent; anchors.margins: 14; spacing: 14
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    Label { text: s.title; color: "#f3eee6"; font.pixelSize: 22; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                    Label { text: "CLAIR DE LUNE  /  " + ( s.waiting ? "WAITING FOR YOU" : s.playing ? "PRACTISING" : "READY" ); color: s.waiting ? cfg.noteColor : "#86929f"; font.pixelSize: 11; font.letterSpacing: 1.5 }
                }
                ColumnLayout {
                    spacing: 0
                    Label { objectName: "streakLabel"; text: s.streak + " streak  " + s.multiplier + "×"; font.pixelSize: 16; font.weight: s.multiplier > 1 ? Font.Bold : Font.Normal; color: s.multiplier >= 4 ? "#ffd166" : s.multiplier > 1 ? cfg.noteColor : s.streak > 0 ? cfg.correctColor : "#86929f" }
                    Label { objectName: "bestStreakLabel"; text: "BEST " + s.bestStreak; font.pixelSize: 10; font.letterSpacing: 1; color: "#86929f" }
                }
                Label { text: s.points + " pts"; font.pixelSize: 20; color: cfg.correctColor }
                Button { text: "Open score"; onClicked: scoreDialog.open(); }
                Button { text: "Display / settings"; onClicked: settingsOpen = !settingsOpen; }
                Button { text: "Fullscreen"; onClicked: { window.visibility = window.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen; focusPractice(); } }
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: 52; color: "#10141c"
            Flickable {
                id: controlsFlick
                anchors.fill: parent; anchors.margins: 8; clip: true
                contentWidth: controls.width; contentHeight: controls.height
                ScrollBar.horizontal: ScrollBar {}
                RowLayout {
                id: controls; width: Math.max( controlsFlick.width, 1360 ); height: controlsFlick.height; spacing: 8
                Button { objectName: "playButton"; text: s.playing ? "Pause" : "Play"; enabled: s.loaded; highlighted: true; onClicked: { tutor.playPause(); focusPractice(); } }
                Button { text: "Restart"; onClicked: { tutor.restart(); focusPractice(); } }
                ComboBox { model: ["Wait", "Continuous"]; currentIndex: cfg.mode === "Wait" ? 0 : 1; onActivated: { tutor.configure( "mode", currentText ); focusPractice(); } }
                ComboBox { model: ["Easy", "Medium", "Hard"]; currentIndex: model.indexOf( cfg.difficulty ); onActivated: { tutor.configure( "difficulty", currentText ); focusPractice(); } }
                Label { text: Math.round( cfg.speed * 100 ) + "%"; color: "#ccd3dd" }
                Slider { from: 0.1; to: 2; value: cfg.speed; stepSize: 0.05; Layout.preferredWidth: 120; onMoved: tutor.configure( "speed", value ); ToolTip.text: "Practice speed"; ToolTip.visible: hovered }
                Item { Layout.fillWidth: true }
                ComboBox { id: inputChoice; objectName: "inputChoice"; model: ["Debug", "BLE"].concat( s.ports ); currentIndex: Math.max( 0, model.indexOf( s.inputSelection ) ); onActivated: tutor.selectInput( currentText ); Layout.preferredWidth: 240; ToolTip.text: "Select one input: debug keyboard, GZUT BLE, or USB MIDI"; ToolTip.visible: hovered }
                Button { objectName: "connectButton"; text: "Connect"; enabled: !s.inputBusy && !s.connected; onClicked: { tutor.connectInput( inputChoice.currentText ); focusPractice(); } }
                Button { objectName: "disconnectButton"; text: s.inputBusy && s.inputMode === "Debug" ? "Closing…" : s.inputBusy && !s.connected ? "Cancel" : "Disconnect"; enabled: ( s.connected || s.inputBusy ) && s.inputMode !== "Debug"; onClicked: { tutor.disconnectInput(); focusPractice(); } }
                Button { text: "↻"; onClicked: tutor.refreshPorts(); ToolTip.text: "Refresh MIDI ports"; ToolTip.visible: hovered }
                CheckBox { text: "Sound"; checked: s.sound; onClicked: { tutor.setSound( checked ); focusPractice(); } }
                Button { text: "Silence"; onClicked: { tutor.panic(); focusPractice(); } }
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: 30; color: "#151921"
            Label { anchors.fill: parent; anchors.leftMargin: 14; verticalAlignment: Text.AlignVCenter; text: s.difficultyText; color: "#aab5c1"; font.pixelSize: 12; elide: Text.ElideRight }
        }
        Rectangle {
            visible: cfg.sheet; Layout.fillWidth: true; Layout.preferredHeight: cfg.sheetHeight
            color: cfg.sheetInvert ? "black" : "white"
            ColumnLayout {
                anchors.fill: parent; spacing: 0
                RowLayout {
                    Layout.fillWidth: true; Layout.preferredHeight: 34
                    Button { text: "‹"; enabled: sheetPage > 0; onClicked: sheetPage--; }
                    Label { text: "Reference page " + ( sheetPage + 1 ); color: cfg.sheetInvert ? "white" : "black" }
                    Button { text: "›"; enabled: sheetPage < tutor.pdfPages - 1; onClicked: sheetPage++; }
                    Button { text: "PDF…"; onClicked: pdfDialog.open(); }
                    Label { text: "Zoom"; color: cfg.sheetInvert ? "white" : "black" }
                    Slider { from: 0.5; to: 3; value: sheetZoom; Layout.preferredWidth: 160; onMoved: sheetZoom = value; }
                    Label { text: "Manual reference; scroll to see the staves"; color: "#84919e"; Layout.fillWidth: true }
                }
                Flickable {
                    id: sheetFlick; Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    contentWidth: scoreImage.width; contentHeight: scoreImage.height
                    Image {
                        id: scoreImage
                        width: sheetFlick.width * sheetZoom
                        height: sourceSize.width > 0 ? width * sourceSize.height / sourceSize.width : sheetFlick.height
                        source: cfg.sheet ? "image://sheet/" + encodeURIComponent( tutor.pdf ) + "/" + sheetPage + "/" + ( cfg.sheetInvert ? "1" : "0" ) : ""
                        fillMode: Image.PreserveAspectFit
                        cache: true
                    }
                    ScrollBar.vertical: ScrollBar {}
                    ScrollBar.horizontal: ScrollBar {}
                }
            }
        }
        Item {
            id: practice; objectName: "practice"
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; focus: true
            property real whiteWidth: width * cfg.widthScale / 52
            property real origin: ( width - width * cfg.widthScale ) / 2 + cfg.offset
            property real strike: height - cfg.keyHeight
            property real travel: Math.max( 80, strike ) / ( cfg.lookahead * cfg.speed )
            Keys.onPressed: ( event ) => {
                if ( !event.isAutoRepeat && event.key >= Qt.Key_A && event.key <= Qt.Key_G ) {
                    tutor.debugKey( event.key, true, event.modifiers & Qt.ShiftModifier ? 1 : event.modifiers & Qt.AltModifier ? -1 : 0 );
                    event.accepted = true;
                }
                if ( event.key === Qt.Key_Space && !event.isAutoRepeat ) { tutor.playPause(); event.accepted = true; }
            }
            Keys.onReleased: ( event ) => {
                if ( !event.isAutoRepeat && event.key >= Qt.Key_A && event.key <= Qt.Key_G ) { tutor.debugKey( event.key, false, 0 ); event.accepted = true; }
            }
            MouseArea { anchors.fill: parent; onClicked: practice.forceActiveFocus(); }
            Rectangle { anchors.fill: parent; z: -1; gradient: Gradient { GradientStop { position: 0; color: "#0a0c13" } GradientStop { position: 1; color: "#171019" } } }
            Repeater {
                model: tutor.keys
                Rectangle {
                    required property var modelData
                    x: practice.origin + ( modelData.x + modelData.width / 2 ) * practice.whiteWidth
                    width: 1; height: practice.strike; color: modelData.pitch % 12 === 0 ? "#263140" : "#131b26"; opacity: 0.6
                }
            }
            Item {
                width: practice.width; height: practice.strike; clip: true
                Repeater {
                    model: tutor.notes
                    Rectangle {
                        required property var modelData
                        property real leadingEdge: practice.strike - ( modelData.start - s.position ) * practice.travel
                        x: practice.origin + modelData.x * practice.whiteWidth + 2
                        y: leadingEdge - height
                        width: Math.max( 4, modelData.width * practice.whiteWidth - 4 )
                        height: Math.max( 8, ( modelData.end - modelData.start ) * practice.travel )
                        visible: leadingEdge >= 0 && y <= practice.strike && modelData.end >= s.position
                        radius: Math.min( 5, width / 4 )
                        opacity: modelData.black ? 0.98 : 0.87
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.darker( cfg.noteColor, 1.6 ) }
                            GradientStop { position: 1; color: cfg.noteColor }
                        }
                        border.width: 1; border.color: Qt.lighter( cfg.noteColor, 1.55 )
                        Label {
                            anchors.bottom: parent.bottom; anchors.bottomMargin: 4; anchors.horizontalCenter: parent.horizontalCenter
                            visible: cfg.labels && parent.height >= 22; color: "#fff0f5"; font.pixelSize: Math.max( 8, Math.min( 13, parent.width * 0.6 ) )
                            textFormat: Text.RichText
                            text: cfg.raisedAccidentals ? modelData.label.replace( /([♯♭𝄪𝄫])/g, "<sup>$1</sup>" ) : modelData.label
                        }
                    }
                }
            }
            Rectangle { y: practice.strike - 3; width: parent.width; height: 3; color: cfg.noteColor; opacity: 0.8 }
            Rectangle { y: practice.strike - 15; width: parent.width; height: 12; color: cfg.noteColor; opacity: 0.035 }
            Repeater {
                model: tutor.keys
                Rectangle {
                    required property var modelData
                    property string keyState: s.keys[ String( modelData.pitch ) ] || "idle"
                    x: practice.origin + modelData.x * practice.whiteWidth + 0.5
                    y: practice.strike
                    width: modelData.width * practice.whiteWidth - 1
                    height: cfg.keyHeight * ( modelData.black ? 0.64 : 1 )
                    z: modelData.black ? 4 : 2
                    radius: modelData.black ? 3 : 2
                    gradient: Gradient {
                        GradientStop { position: 0; color: keyState === "correct" ? cfg.correctColor : keyState === "wrong" ? "#efb96e" : keyState === "required" ? Qt.lighter( cfg.noteColor, 1.7 ) : modelData.black ? "#33363f" : "#eeefef" }
                        GradientStop { position: 0.8; color: keyState === "correct" ? Qt.darker( cfg.correctColor, 1.3 ) : keyState === "wrong" ? "#b87637" : keyState === "required" ? cfg.noteColor : modelData.black ? "#07090f" : "#dedddd" }
                        GradientStop { position: 1; color: modelData.black ? "#3a3e48" : "#a7a9af" }
                    }
                    border.width: keyState === "idle" ? 1 : 2
                    border.color: keyState === "correct" ? Qt.lighter( cfg.correctColor ) : keyState === "required" ? Qt.lighter( cfg.noteColor ) : modelData.black ? "#05070a" : "#5d6570"
                    Label {
                        anchors.bottom: parent.bottom; anchors.bottomMargin: 12; anchors.horizontalCenter: parent.horizontalCenter
                        text: modelData.label; visible: cfg.labels && ( !modelData.black && ( modelData.pitch % 12 === 0 || practice.whiteWidth >= 26 ) )
                        color: "#555e68"; font.pixelSize: Math.max( 8, Math.min( 12, practice.whiteWidth * 0.42 ) )
                    }
                    Rectangle { anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter; width: 2; height: 8; color: "#e45579"; visible: modelData.pitch === 60 }
                    MouseArea {
                        anchors.fill: parent
                        onPressed: { tutor.pointerKey( modelData.pitch, true ); practice.forceActiveFocus(); }
                        onReleased: tutor.pointerKey( modelData.pitch, false )
                        onCanceled: tutor.pointerKey( modelData.pitch, false )
                    }
                }
            }
            ParticleSystem {
                id: fire; z: 6; anchors.fill: parent; running: cfg.flames && s.playing
                ImageParticle { source: "../../../assets/visuals/ember.svg"; color: cfg.noteColor; colorVariation: 0.3; alpha: 0.75 }
                Repeater {
                    model: tutor.keys
                    Emitter {
                        required property var modelData
                        system: fire
                        x: practice.origin + ( modelData.x + modelData.width * 0.2 ) * practice.whiteWidth
                        y: practice.strike - 7; width: modelData.width * practice.whiteWidth * 0.6; height: 4
                        emitRate: cfg.flames && s.keys[ String( modelData.pitch ) ] === "correct" ? 45 : 0
                        lifeSpan: 650; lifeSpanVariation: 220; size: 22; sizeVariation: 9; endSize: 2
                        velocity: AngleDirection { angle: 270; angleVariation: 12; magnitude: 75; magnitudeVariation: 25 }
                        acceleration: PointDirection { y: -35 }
                    }
                }
            }
            Label { anchors.top: parent.top; anchors.left: parent.left; anchors.margins: 18; text: s.feedback; color: s.waiting ? Qt.lighter( cfg.noteColor ) : "#d1d6dd"; font.pixelSize: 17; z: 8; width: parent.width - 36; wrapMode: Text.WordWrap }
            Label { anchors.horizontalCenter: parent.horizontalCenter; y: practice.strike - 95; text: window.pointsText; color: cfg.correctColor; font.pixelSize: 28; opacity: window.pointOpacity; z: 8; padding: 8; background: Rectangle { radius: 8; color: "#6620252d" } }
            Label {
                anchors.horizontalCenter: parent.horizontalCenter; y: practice.strike - 28
                text: "A0  ←  ALIGN WITH YOUR PIANO  ·  MIDDLE C MARKED BELOW  →  C8"; color: "#7d8694"; font.pixelSize: 10; font.letterSpacing: 1; z: 8
            }
            Label {
                anchors.bottom: parent.bottom; anchors.horizontalCenter: parent.horizontalCenter; z: 9
                text: "Calibration crops keys — use Fit all or reduce width/offset"
                visible: practice.origin < -1 || practice.origin + practice.width * cfg.widthScale > practice.width + 1
                color: "#fff4d2"; padding: 5; background: Rectangle { color: "#c048291d"; radius: 3 }
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: 66; color: "#10141c"
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 7; spacing: 1
                RowLayout {
                    Layout.fillWidth: true
                    Label { text: Math.max( 0, s.position ).toFixed( 1 ) + " / " + s.length.toFixed( 1 ) + " s"; color: "#aab5c1"; Layout.preferredWidth: 155 }
                    Slider { id: positionSlider; objectName: "seekSlider"; Layout.fillWidth: true; from: 0; to: Math.max( 1, s.length ); value: s.position; onMoved: tutor.seek( value ); }
                    Button { text: "A"; onClicked: tutor.loopAction( "A" ); ToolTip.text: "Set passage start here"; ToolTip.visible: hovered }
                    Button { text: "B"; onClicked: tutor.loopAction( "B" ); ToolTip.text: "Set passage end here"; ToolTip.visible: hovered }
                    Button { text: s.loop ? "Loop on" : "Loop off"; onClicked: tutor.loopAction( "toggle" ); }
                }
                Label { text: s.inputStatus; color: s.connected ? cfg.correctColor : "#8b98a7"; font.pixelSize: 11; elide: Text.ElideRight; Layout.fillWidth: true }
            }
        }
    }

    Drawer {
        id: settingsDrawer; edge: Qt.RightEdge; width: Math.min( 490, window.width * 0.6 ); height: window.height
        visible: settingsOpen; onClosed: { settingsOpen = false; focusPractice(); }
        background: Rectangle { color: "#1b202a" }
        ScrollView {
            anchors.fill: parent; anchors.margins: 20; clip: true
            ColumnLayout {
                width: settingsDrawer.width - 40; spacing: 12
                Label { text: "Display & calibration"; font.pixelSize: 24; color: "#f2eee8" }
                Label { text: "Align A0, middle C and C8 against the real keyboard.\nSettings are saved locally; sound always starts off."; color: "#9ca9b8"; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                Label { text: "Keyboard width  " + Math.round( cfg.widthScale * 100 ) + "%"; color: "#ddd" }
                Slider { Layout.fillWidth: true; from: 0.5; to: 2.5; value: cfg.widthScale; onMoved: tutor.configure( "widthScale", value ); }
                Label { text: "Horizontal offset  " + Math.round( cfg.offset ) + " px"; color: "#ddd" }
                Slider { Layout.fillWidth: true; from: -1500; to: 1500; value: cfg.offset; onMoved: tutor.configure( "offset", value ); }
                Button { text: "Fit all 88 keys / reset alignment"; onClicked: { tutor.configure( "widthScale", 1 ); tutor.configure( "offset", 0 ); } }
                Label { text: "Key height"; color: "#ddd" }
                Slider { Layout.fillWidth: true; from: 90; to: 260; value: cfg.keyHeight; onMoved: tutor.configure( "keyHeight", value ); }
                Label { text: "Falling-note look-ahead  " + cfg.lookahead.toFixed( 1 ) + " s"; color: "#ddd" }
                Slider { Layout.fillWidth: true; from: 2; to: 16; value: cfg.lookahead; onMoved: tutor.configure( "lookahead", value ); }
                CheckBox { text: "Note / key labels"; checked: cfg.labels; onClicked: tutor.configure( "labels", checked ); }
                CheckBox { text: "Small raised accidentals"; checked: cfg.raisedAccidentals; onClicked: tutor.configure( "raisedAccidentals", checked ); }
                CheckBox { text: "Flame / ember effects"; checked: cfg.flames; onClicked: tutor.configure( "flames", checked ); }
                Button { text: "Choose note / highlight colour"; onClicked: colorDialog.open(); }
                CheckBox { text: "Sheet-music strip"; checked: cfg.sheet; onClicked: tutor.configure( "sheet", checked ); }
                CheckBox { text: "Invert PDF (white on black)"; checked: cfg.sheetInvert; onClicked: tutor.configure( "sheetInvert", checked ); }
                Label { text: "Sheet strip height"; color: "#ddd" }
                Slider { Layout.fillWidth: true; from: 100; to: 400; value: cfg.sheetHeight; onMoved: tutor.configure( "sheetHeight", value ); }
                CheckBox { objectName: "loopOnError"; text: "Loop on error"; checked: cfg.loopOnError; onClicked: tutor.configure( "loopOnError", checked ); ToolTip.text: "On a wrong key, back up and replay until the passage is correct"; ToolTip.visible: hovered }
                RowLayout {
                    enabled: cfg.loopOnError
                    Label { text: "Number of notes to reverse"; color: "#ddd" }
                    SpinBox { objectName: "reverseNotes"; from: 1; to: 20; value: cfg.reverseNotes; onValueModified: tutor.configure( "reverseNotes", value ); }
                }
                Label { text: "Input timing allowance  " + Math.round( cfg.tolerance * 1000 ) + " ms"; color: "#ddd" }
                Slider { Layout.fillWidth: true; from: 0.04; to: 1; value: cfg.tolerance; onMoved: tutor.configure( "tolerance", value ); }
                Label { text: "MIDI channel"; color: "#ddd" }
                ComboBox { model: ["All", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16"]; currentIndex: cfg.channel + 1; onActivated: tutor.configure( "channel", currentIndex - 1 ); }
                Label { text: "Computer sound"; color: "#ddd"; font.pixelSize: 18 }
                Button { text: "Choose replacement SF2…"; onClicked: soundfontDialog.open(); }
                ComboBox { model: ["pulseaudio", "pipewire", "alsa"]; currentIndex: model.indexOf( cfg.driver ); onActivated: tutor.configure( "driver", currentText ); }
                Slider { Layout.fillWidth: true; from: 0; to: 1; value: cfg.volume; onMoved: tutor.configure( "volume", value ); }
                Label { text: "Debug: click the practice area. A–G finds a target of that letter, regardless of octave or accidental. Shift = sharp; Alt = flat. Space = play/pause. F11 = fullscreen. Ctrl+P = panic.\n\n" + s.warnings; color: "#9ca9b8"; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                Label { text: "Score: CC0 Noctave adaptation of Mutopia / Fromont 1905.\nGeneralUser GS: upstream license and sample-provenance notice included in assets/audio/LICENSE.txt."; color: "#7d8998"; wrapMode: Text.WordWrap; Layout.fillWidth: true; font.pixelSize: 11 }
                Button { text: "Close settings"; onClicked: settingsOpen = false; }
            }
        }
    }
}
