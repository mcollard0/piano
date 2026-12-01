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
    property int sheetPage: Math.min( cfg.sheetPage, Math.max( 0, tutor.pdfPages - 1 ) )
    property real sheetZoom: cfg.sheetZoom
    property bool geometryReady: false
    Component.onCompleted: {
        width = cfg.windowWidth;
        height = cfg.windowHeight;
        if ( cfg.fullscreen ) window.visibility = Window.FullScreen;
        geometryReady = true;
    }
    onWidthChanged: if ( geometryReady && visibility === Window.Windowed && width >= minimumWidth ) tutor.configure( "windowWidth", Math.round( width ) );
    onHeightChanged: if ( geometryReady && visibility === Window.Windowed && height >= minimumHeight ) tutor.configure( "windowHeight", Math.round( height ) );
    onVisibilityChanged: ( newVisibility ) => { if ( geometryReady ) tutor.configure( "fullscreen", newVisibility === Window.FullScreen ); }
    property string pointsText: ""
    property real pointOpacity: 0
    property real strikeHitFlash: 0
    property real strikeMissFlash: 0
    property real streakLostOpacity: 0
    property real comboScale: 1.0
    property int lastHitSerial: 0
    property int lastMissSerial: 0
    property int lastStreakLostSerial: 0
    property int lastRetrySerial: 0
    property real rewindFrom: 0
    property real rewindBlend: 0
    property real displayPos: s.position + ( rewindFrom - s.position ) * rewindBlend
    property bool settingsOpen: false
    function focusPractice() { practice.forceActiveFocus(); }

    Shortcut { sequence: "F11"; onActivated: window.visibility = window.visibility === Window.FullScreen ? Window.Windowed : Window.FullScreen; }
    Shortcut { sequence: "Escape"; onActivated: { window.visibility = Window.Windowed; settingsOpen = false; } }
    Shortcut { sequence: "Ctrl+O"; onActivated: scoreDialog.open(); }
    Shortcut { sequence: "Ctrl+P"; onActivated: { tutor.panic(); focusPractice(); } }
    FileDialog { id: scoreDialog; title: "Open MIDI or MusicXML"; nameFilters: ["Scores (*.mid *.midi *.mxl *.xml *.musicxml)"]; onAccepted: { tutor.load( selectedFile.toString() ); focusPractice(); } }
    FileDialog { id: pdfDialog; title: "Open reference PDF"; nameFilters: ["PDF (*.pdf)"]; onAccepted: { tutor.setPdf( selectedFile.toString() ); tutor.configure( "sheetPage", 0 ); } }
    FileDialog { id: soundfontDialog; title: "Choose SF2 piano soundfont"; nameFilters: ["Soundfont (*.sf2)"]; onAccepted: tutor.setSoundfont( selectedFile.toString() ); }
    ColorDialog { id: colorDialog; title: "Note and required-key colour"; selectedColor: cfg.noteColor; onAccepted: tutor.configure( "noteColor", selectedColor.toString() ); }

    Connections {
        target: tutor
        function onPopup( text ) { window.pointsText = text; window.pointOpacity = 1; popupFade.restart(); }
        function onChanged() {
            if ( s.hitSerial !== window.lastHitSerial ) { window.lastHitSerial = s.hitSerial; hitPulse.restart(); comboPop.restart(); }
            if ( s.missSerial !== window.lastMissSerial ) { window.lastMissSerial = s.missSerial; missPulse.restart(); }
            if ( s.streakLostSerial !== window.lastStreakLostSerial ) { window.lastStreakLostSerial = s.streakLostSerial; streakLostFade.restart(); }
            if ( s.retrySerial !== window.lastRetrySerial ) {
                window.lastRetrySerial = s.retrySerial;
                if ( s.rewindFrom > s.position + 0.05 ) { window.rewindFrom = s.rewindFrom; rewindAnim.restart(); }
            }
        }
    }
    NumberAnimation { id: popupFade; target: window; property: "pointOpacity"; from: 1; to: 0; duration: 1300; }
    NumberAnimation { id: hitPulse; target: window; property: "strikeHitFlash"; from: 1; to: 0; duration: 220; }
    NumberAnimation { id: missPulse; target: window; property: "strikeMissFlash"; from: 1; to: 0; duration: 320; }
    NumberAnimation { id: streakLostFade; target: window; property: "streakLostOpacity"; from: 1; to: 0; duration: 900; }
    NumberAnimation { id: comboPop; target: window; property: "comboScale"; from: 1.18; to: 1.0; duration: 160; }
    NumberAnimation { id: rewindAnim; target: window; property: "rewindBlend"; from: 1.0; to: 0.0; duration: 520; easing.type: Easing.InOutCubic; }

    ColumnLayout {
        anchors.fill: parent; spacing: 0
        Rectangle {
            Layout.fillWidth: true; Layout.preferredHeight: 74; color: "#141821"
            RowLayout {
                anchors.fill: parent; anchors.margins: 14; spacing: 14
                Image { source: "../../../assets/visuals/piano-icon.svg"; Layout.preferredWidth: 38; Layout.preferredHeight: 38; sourceSize.width: 64; sourceSize.height: 64; fillMode: Image.PreserveAspectFit; smooth: true }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    Label { text: s.title; color: "#f3eee6"; font.pixelSize: 22; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                    Label { text: "CLAIR DE LUNE  /  " + ( s.waiting ? "WAITING FOR YOU" : s.playing ? "PRACTISING" : "READY" ); color: s.waiting ? cfg.noteColor : "#86929f"; font.pixelSize: 11; font.letterSpacing: 1.5 }
                }
                ColumnLayout {
                    spacing: 0
                    Label { objectName: "streakLabel"; text: s.streak + " streak  " + s.multiplier + "×"; font.pixelSize: 16; font.weight: s.multiplier > 1 ? Font.Bold : Font.Normal; color: s.multiplier >= 4 ? "#ffd166" : s.multiplier > 1 ? cfg.noteColor : s.streak > 0 ? cfg.correctColor : "#86929f" }
                    Label { objectName: "bestStreakLabel"; text: "BEST " + Math.max( s.bestStreak, s.savedBestStreak ) + " · " + s.accuracy + "%"; font.pixelSize: 10; font.letterSpacing: 1; color: "#86929f" }
                }
                ColumnLayout {
                    spacing: 0
                    Label { text: s.points + " pts"; font.pixelSize: 20; color: cfg.correctColor }
                    Label { text: "BEST " + Math.max( s.points, s.savedBestPoints ); visible: Math.max( s.points, s.savedBestPoints ) > 0; font.pixelSize: 10; font.letterSpacing: 1; color: "#86929f" }
                }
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
                id: controls; width: Math.max( controlsFlick.width, 1470 ); height: controlsFlick.height; spacing: 4
                Button { objectName: "playButton"; text: s.playing && !s.demo ? "Pause" : "Play"; enabled: s.loaded; highlighted: true; onClicked: { tutor.playPause(); focusPractice(); } }
                Button { objectName: "demoButton"; text: s.demo ? "Stop" : "Listen"; enabled: s.loaded; onClicked: { tutor.toggleDemo(); focusPractice(); } ToolTip.text: "Auto-play the full piece so you can hear how it sounds"; ToolTip.visible: hovered }
                Button { text: "Restart"; onClicked: { tutor.restart(); focusPractice(); } }
                ComboBox { model: ["Wait", "Continuous"]; Layout.preferredWidth: 92; currentIndex: cfg.mode === "Wait" ? 0 : 1; onActivated: { tutor.configure( "mode", currentText ); focusPractice(); } }
                ComboBox { model: ["Easy", "Medium", "Hard"]; Layout.preferredWidth: 82; currentIndex: model.indexOf( cfg.difficulty ); onActivated: { tutor.configure( "difficulty", currentText ); focusPractice(); } }
                ComboBox { objectName: "handsChoice"; model: ["Both", "Right", "Left"]; Layout.preferredWidth: 72; currentIndex: Math.max( 0, model.indexOf( cfg.hands ) ); onActivated: { tutor.configure( "hands", currentText ); focusPractice(); } ToolTip.text: "Practice Both hands, Right hand, or Left hand"; ToolTip.visible: hovered }
                CheckBox { objectName: "melodyOnlyCheck"; text: "Melody"; checked: cfg.melodyOnly; onClicked: { tutor.configure( "melodyOnly", checked ); focusPractice(); } ToolTip.text: "Melody only: require only the top melody note; companion notes follow the accompaniment setting"; ToolTip.visible: hovered }
                ComboBox { objectName: "accompanimentChoice"; visible: cfg.melodyOnly; model: ["Hide", "Dim", "Show"]; Layout.preferredWidth: 70; currentIndex: Math.max( 0, model.indexOf( cfg.accompaniment ) ); onActivated: { tutor.configure( "accompaniment", currentText ); focusPractice(); } ToolTip.text: "How companion / accompaniment notes are shown in Melody only mode"; ToolTip.visible: hovered }
                Label { text: Math.round( cfg.speed * 100 ) + "%"; color: "#ccd3dd" }
                Slider { from: 0.1; to: 2; value: cfg.speed; stepSize: 0.05; Layout.preferredWidth: 80; onMoved: tutor.configure( "speed", value ); ToolTip.text: "Practice speed"; ToolTip.visible: hovered }
                CheckBox { objectName: "repeatMistakesCheck"; text: "Repeat mistakes"; checked: cfg.repeatMistakes; onClicked: { tutor.configure( "repeatMistakes", checked ); focusPractice(); } ToolTip.text: "Loop back on mistakes until played cleanly"; ToolTip.visible: hovered }
                Item { Layout.fillWidth: true }
                ComboBox { id: inputChoice; objectName: "inputChoice"; model: ["Debug", "BLE"].concat( s.ports ); currentIndex: Math.max( 0, model.indexOf( s.inputSelection ) ); onActivated: tutor.selectInput( currentText ); Layout.preferredWidth: 290; popup.width: Math.max( width, 340 ); ToolTip.text: currentText + " — select debug keyboard, GZUT BLE, or MIDI port"; ToolTip.visible: hovered }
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
                    Button { text: "‹"; enabled: sheetPage > 0; onClicked: tutor.configure( "sheetPage", Math.max( 0, sheetPage - 1 ) ); }
                    Label { text: "Reference page " + ( sheetPage + 1 ); color: cfg.sheetInvert ? "white" : "black" }
                    Button { text: "›"; enabled: sheetPage < tutor.pdfPages - 1; onClicked: tutor.configure( "sheetPage", Math.min( tutor.pdfPages - 1, sheetPage + 1 ) ); }
                    Button { text: "PDF…"; onClicked: pdfDialog.open(); }
                    Label { text: "Zoom"; color: cfg.sheetInvert ? "white" : "black" }
                    Slider { from: 0.5; to: 3; value: sheetZoom; Layout.preferredWidth: 160; onMoved: tutor.configure( "sheetZoom", value ); }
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
                        id: noteBar
                        required property var modelData
                        property real leadingEdge: practice.strike - ( modelData.start - window.displayPos ) * practice.travel
                        property bool isHit: Boolean( s.matchedIds && s.matchedIds[ String( modelData.id ) ] )
                        property bool isHeld: Boolean( s.heldIds && s.heldIds[ String( modelData.id ) ] )
                        property bool isCompanion: !modelData.active
                        property color baseColor: isHit || isHeld ? cfg.correctColor : ( modelData.hand === "L" ? Qt.darker( cfg.noteColor, 1.32 ) : Qt.lighter( cfg.noteColor, 1.18 ) )
                        x: practice.origin + modelData.x * practice.whiteWidth + 2
                        y: leadingEdge - height
                        width: Math.max( 4, modelData.width * practice.whiteWidth - 4 )
                        height: Math.max( 8, ( modelData.end - modelData.start ) * practice.travel )
                        visible: modelData.inHand && ( !isCompanion || cfg.accompaniment !== "Hide" ) && leadingEdge >= 0 && y <= practice.strike && modelData.end >= window.displayPos
                        radius: Math.min( 5, width / 4 )
                        opacity: isCompanion ? ( cfg.accompaniment === "Dim" ? 0.25 : 0.72 ) : ( isHit || isHeld ? 1.0 : modelData.black ? 0.98 : 0.87 )
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.darker( noteBar.baseColor, 1.5 ) }
                            GradientStop { position: 1; color: noteBar.baseColor }
                        }
                        border.width: isHeld ? 2 : 1; border.color: isHit || isHeld ? Qt.lighter( cfg.correctColor, 1.5 ) : Qt.lighter( noteBar.baseColor, 1.45 )
                        Label {
                            anchors.bottom: parent.bottom; anchors.bottomMargin: parent.height >= 28 ? 14 : 4; anchors.horizontalCenter: parent.horizontalCenter
                            visible: cfg.labels && parent.height >= 22; color: "#fff0f5"; font.pixelSize: Math.max( 8, Math.min( 13, parent.width * 0.6 ) )
                            textFormat: Text.RichText
                            text: cfg.raisedAccidentals ? modelData.label.replace( /([♯♭𝄪𝄫]+)/gu, "<sup>$1</sup>" ) : modelData.label
                        }
                        Label {
                            anchors.bottom: parent.bottom; anchors.bottomMargin: 2; anchors.horizontalCenter: parent.horizontalCenter
                            visible: parent.height >= 16 && parent.width >= 10
                            text: modelData.hand; color: "#ffffff"; opacity: 0.45
                            font.pixelSize: Math.max( 7, Math.min( 10, parent.width * 0.5 ) ); font.weight: Font.DemiBold
                        }
                    }
                }
            }
            Rectangle { y: practice.strike - 3; width: parent.width; height: 3; color: cfg.noteColor; opacity: 0.8 }
            Rectangle { y: practice.strike - 15; width: parent.width; height: 12; color: cfg.noteColor; opacity: 0.035 }
            Rectangle { y: practice.strike - 5; width: parent.width; height: 6; color: cfg.correctColor; opacity: window.strikeHitFlash * 0.85; z: 5 }
            Rectangle { y: practice.strike - 6; width: parent.width; height: 7; color: "#e05263"; opacity: window.strikeMissFlash * 0.85; z: 5 }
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
                property real flameFactor: Math.pow( 1.1, Math.min( s.streak, 24 ) )
                ImageParticle { groups: ["flame"]; source: "../../../assets/visuals/ember.svg"; color: "#ffb347"; colorVariation: 0.15; alpha: 0.85; alphaVariation: 0.15; rotationVariation: 12; entryEffect: ImageParticle.Scale }
                ImageParticle { groups: ["core"]; source: "../../../assets/visuals/ember.svg"; color: "#fff6cc"; colorVariation: 0.08; alpha: 0.9; rotationVariation: 8; entryEffect: ImageParticle.Scale }
                Wander { affectedParameter: Wander.Velocity; xVariance: 38; yVariance: 10; pace: 110 }
                Repeater {
                    model: tutor.keys
                    Item {
                        required property var modelData
                        property bool firing: cfg.flames && s.keys[ String( modelData.pitch ) ] === "correct"
                        Emitter {
                            system: fire; group: "flame"
                            x: practice.origin + ( parent.modelData.x + parent.modelData.width * 0.15 ) * practice.whiteWidth
                            y: practice.strike - 4; width: parent.modelData.width * practice.whiteWidth * 0.7; height: 4
                            emitRate: parent.firing ? Math.min( 200, 22 * fire.flameFactor ) : 0
                            lifeSpan: 580; lifeSpanVariation: 180; size: Math.min( 46, 20 * Math.pow( 1.04, Math.min( s.streak, 25 ) ) ); sizeVariation: 10; endSize: 3
                            velocity: AngleDirection { angle: 270; angleVariation: 10; magnitude: Math.min( 165, 72 * Math.pow( 1.035, Math.min( s.streak, 25 ) ) ); magnitudeVariation: 28 }
                            acceleration: PointDirection { y: -45 }
                        }
                        Emitter {
                            system: fire; group: "core"
                            x: practice.origin + ( parent.modelData.x + parent.modelData.width * 0.3 ) * practice.whiteWidth
                            y: practice.strike - 2; width: parent.modelData.width * practice.whiteWidth * 0.4; height: 3
                            emitRate: parent.firing ? Math.min( 90, 12 * fire.flameFactor ) : 0
                            lifeSpan: 280; lifeSpanVariation: 90; size: Math.min( 26, 12 * Math.pow( 1.035, Math.min( s.streak, 25 ) ) ); sizeVariation: 5; endSize: 2
                            velocity: AngleDirection { angle: 270; angleVariation: 6; magnitude: Math.min( 95, 45 * Math.pow( 1.03, Math.min( s.streak, 25 ) ) ); magnitudeVariation: 15 }
                            acceleration: PointDirection { y: -25 }
                        }
                    }
                }
            }
            Label { anchors.top: parent.top; anchors.left: parent.left; anchors.margins: 18; text: s.feedback; color: s.waiting ? Qt.lighter( cfg.noteColor ) : "#d1d6dd"; font.pixelSize: 17; z: 8; width: parent.width - 36; wrapMode: Text.WordWrap }
            Label { objectName: "learningLoopBadge"; anchors.top: parent.top; anchors.right: parent.right; anchors.margins: 18; visible: s.learningLoop !== ""; text: "Learning loop: " + s.learningLoop; color: "#ffd166"; font.pixelSize: 13; font.weight: Font.DemiBold; z: 8; padding: 6; background: Rectangle { radius: 6; color: "#aa241c14"; border.width: 1; border.color: "#ffd166" } }
            Label { anchors.horizontalCenter: parent.horizontalCenter; y: practice.strike - 95; text: window.pointsText; color: cfg.correctColor; font.pixelSize: 28; opacity: window.pointOpacity; z: 8; padding: 8; background: Rectangle { radius: 8; color: "#6620252d" } }
            Label { objectName: "streakLostLabel"; anchors.horizontalCenter: parent.horizontalCenter; y: practice.strike - 60; text: "Streak lost"; color: "#ff7b8a"; font.pixelSize: 16; font.weight: Font.DemiBold; opacity: window.streakLostOpacity; z: 8; padding: 5; background: Rectangle { radius: 6; color: "#882a1218" } }
            Rectangle {
                objectName: "strikeComboBadge"
                visible: s.streak > 0
                anchors.right: parent.right; anchors.rightMargin: 18; y: practice.strike - 68; z: 8
                width: comboRow.implicitWidth + 20; height: comboRow.implicitHeight + 12; radius: 8
                color: "#aa141923"; border.width: 1; border.color: s.multiplier >= 4 ? "#ffd166" : s.multiplier === 3 ? "#ff9f43" : s.multiplier === 2 ? cfg.noteColor : cfg.correctColor
                scale: window.comboScale
                RowLayout {
                    id: comboRow; anchors.centerIn: parent; spacing: 8
                    Label { objectName: "strikeComboText"; text: s.streak + " streak"; color: "#f3eee6"; font.pixelSize: 16; font.weight: Font.DemiBold }
                    Label { objectName: "strikeMultiplierText"; text: s.multiplier + "×"; color: s.multiplier >= 4 ? "#ffd166" : s.multiplier === 3 ? "#ff9f43" : s.multiplier === 2 ? cfg.noteColor : cfg.correctColor; font.pixelSize: 18; font.weight: Font.Bold }
                }
            }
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
                CheckBox { objectName: "repeatMistakesDrawerCheck"; text: "Repeat Mistake Sections"; checked: cfg.repeatMistakes; onClicked: tutor.configure( "repeatMistakes", checked ); ToolTip.text: "Automatically loop the measures around a mistake until played cleanly"; ToolTip.visible: hovered }
                RowLayout {
                    enabled: cfg.repeatMistakes
                    Label { text: "Measures to repeat"; color: "#ddd" }
                    SpinBox { objectName: "repeatMeasures"; from: 1; to: 8; value: cfg.repeatMeasures; onValueModified: tutor.configure( "repeatMeasures", value ); }
                }
                CheckBox { objectName: "speedLadderCheck"; text: "Speed ladder (+10% on clean loop)"; checked: cfg.speedLadder; onClicked: tutor.configure( "speedLadder", checked ); ToolTip.text: "Automatically bump speed by +10% (up to 100%) after a clean loop pass"; ToolTip.visible: hovered }
                Label { text: "Mistake tolerance  " + cfg.mistakeTolerance + ( cfg.mistakeTolerance === 1 ? " mistake" : " mistakes" ); color: "#ddd" }
                Slider { objectName: "mistakeToleranceSlider"; Layout.fillWidth: true; from: 0; to: 10; stepSize: 1; snapMode: Slider.SnapAlways; value: cfg.mistakeTolerance; onMoved: tutor.configure( "mistakeTolerance", Math.round( value ) ); ToolTip.text: "How many mistakes are tolerated before looping or rewinding"; ToolTip.visible: hovered }
                Label { text: cfg.difficulty === "Hard" ? "Max active fingers  (all notes + pedal in Hard)" : ( "Max active fingers  " + cfg.maxFingers ); color: "#ddd" }
                Slider { objectName: "maxFingersSlider"; Layout.fillWidth: true; enabled: cfg.difficulty !== "Hard"; from: 6; to: 10; stepSize: 1; snapMode: Slider.SnapAlways; value: cfg.maxFingers; onMoved: tutor.configure( "maxFingers", Math.round( value ) ); ToolTip.text: "In Easy/Medium, trim pedal-sustained holds when active fingers exceed this limit or a hand must jump"; ToolTip.visible: hovered }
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
