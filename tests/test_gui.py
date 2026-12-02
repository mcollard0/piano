"""Qt integration tests; synthetic input is never hardware verification."""
import os;
from pathlib import Path;
import sys;
import tempfile;
import threading;
import time;
import unittest;
from unittest.mock import Mock, patch;
from urllib.parse import quote;

os.environ.setdefault( "QT_QPA_PLATFORM", "offscreen" );
os.environ.setdefault( "QT_QUICK_BACKEND", "software" );
ROOT = Path( __file__ ).resolve().parents[ 1 ];
sys.path.insert( 0, str( ROOT / "src" ) );

from PySide6.QtCore import QSettings, QSize, QUrl, Qt, QPointF;
from PySide6.QtQuick import QQuickItem;
from PySide6.QtWidgets import QApplication;
from PySide6.QtQml import QQmlApplicationEngine;
from PySide6.QtQuickControls2 import QQuickStyle;
from PySide6.QtTest import QTest;
from piano.controller import Controller;
from piano.pdf import PdfImages;


class GuiTests( unittest.TestCase ):
    @classmethod
    def setUpClass( cls ):
        cls.settings_folder = tempfile.TemporaryDirectory();
        QSettings.setDefaultFormat( QSettings.IniFormat );
        QSettings.setPath( QSettings.NativeFormat, QSettings.UserScope, cls.settings_folder.name );
        QSettings.setPath( QSettings.IniFormat, QSettings.UserScope, cls.settings_folder.name );
        assert QSettings( "LocalPiano", "PianoTutor" ).fileName().startswith( cls.settings_folder.name );
        QQuickStyle.setStyle( "Basic" );
        cls.app = QApplication.instance() or QApplication( [] );

    @classmethod
    def tearDownClass( cls ):
        cls.settings_folder.cleanup();

    def setUp( self ):
        QSettings( "LocalPiano", "PianoTutor" ).clear();
        self.controller = Controller();
        deadline = time.monotonic() + 5;
        while self.controller.session is None and time.monotonic() < deadline:
            self.app.processEvents();
            time.sleep( 0.02 );
        self.assertIsNotNone( self.controller.session, self.controller.input_status );

    def tearDown( self ):
        self.controller.close();
        QTest.qWait( 10 );

    def test_qml_render_resize_sheet_effect_settings( self ):
        engine = QQmlApplicationEngine();
        provider = PdfImages();
        engine.addImageProvider( "sheet", provider );
        engine.rootContext().setContextProperty( "tutor", self.controller );
        errors = [];
        engine.warnings.connect( lambda messages: errors.extend( message.toString() for message in messages ) );
        engine.load( QUrl.fromLocalFile( str( ROOT / "src/piano/qml/Main.qml" ) ) );
        self.assertTrue( engine.rootObjects(), errors );
        window = engine.rootObjects()[ 0 ];
        QTest.qWait( 100 );
        self.assertFalse( window.grabWindow().isNull() );
        window.resize( 1100, 720 );
        self.controller.configure( "sheet", True );
        self.controller.configure( "flames", False );
        self.controller.configure( "widthScale", 1.2 );
        self.controller.configure( "offset", 20 );
        QTest.qWait( 120 );
        self.assertFalse( window.grabWindow().isNull() );
        self.controller.configure( "sheetInvert", False );
        self.controller.configure( "raisedAccidentals", False );
        self.controller.configure( "labels", False );
        window.showFullScreen();
        QTest.qWait( 100 );
        window.showNormal();
        self.assertEqual( errors, [] );
        window.close();
        engine.deleteLater();
        QTest.qWait( 10 );

    def test_pdf_inversion_is_real_rgb_inversion( self ):
        provider = PdfImages();
        filename = quote( self.controller.pdf, safe="" );
        normal = provider.requestImage( filename + "/0/0", QSize(), QSize() );
        inverse = provider.requestImage( filename + "/0/1", QSize(), QSize() );
        self.assertFalse( normal.isNull() );
        self.assertEqual( normal.size(), inverse.size() );
        self.assertEqual( normal.pixelColor( 0, 0 ).red() + inverse.pixelColor( 0, 0 ).red(), 255 );

    def test_debug_press_release_and_velocity_zero_midi( self ):
        self.controller.configure( "melodyOnly", False );
        self.controller.seek( self.controller.session.starts[ 0 ] );
        self.controller.playPause();
        self.controller.debugKey( 70, True, 0 );
        self.controller.debugKey( 65, True, 0 );
        self.assertEqual( self.controller.session.points, 75 );
        self.controller.debugKey( 70, False, 0 );
        self.controller.debugKey( 65, False, 0 );
        self.assertFalse( self.controller.session.physical );
        import mido;
        self.controller.inputs.send( ( "midi", time.monotonic(), mido.Message( "note_on", note=60, velocity=80 ) ) );
        self.controller.inputs.send( ( "midi", time.monotonic(), mido.Message( "note_on", note=60, velocity=0 ) ) );
        self.controller.tick();
        self.assertFalse( self.controller.session.physical );

    def test_stale_input_is_rejected_after_switch( self ):
        self.controller.inputs.send( ( "status", "old connection", True ) );
        self.controller.inputs.send( ( "midi", time.monotonic(), Mock( type="note_on", note=60, velocity=80, channel=0 ) ) );
        self.controller.connectInput( "Debug" );
        self.controller.tick();
        self.assertFalse( self.controller.connected );
        self.assertFalse( self.controller.session.physical );

    def test_channel_filter_does_not_exempt_real_channel_sixteen( self ):
        self.controller.configure( "channel", 0 );
        self.controller.note( 60, 80, 15, time.monotonic() );
        self.assertFalse( self.controller.session.physical );
        self.controller.note( 60, 80, 15, time.monotonic(), debug=True );
        self.assertTrue( self.controller.session.physical );
        self.controller.panic();
        self.assertFalse( self.controller.session.physical );

    def test_settings_validation_and_sound_default( self ):
        self.controller.configure( "widthScale", float( "nan" ) );
        self.controller.configure( "difficulty", "Expert" );
        self.controller.configure( "noteColor", "invalid" );
        self.assertEqual( self.controller.config[ "widthScale" ], 1 );
        self.assertEqual( self.controller.config[ "difficulty" ], "Medium" );
        self.assertFalse( self.controller.audio.enabled );


    def test_actual_qml_play_button_and_keyboard_events( self ):
        self.controller.configure( "melodyOnly", False );
        engine = QQmlApplicationEngine();
        engine.addImageProvider( "sheet", PdfImages() );
        engine.rootContext().setContextProperty( "tutor", self.controller );
        engine.load( QUrl.fromLocalFile( str( ROOT / "src/piano/qml/Main.qml" ) ) );
        window = engine.rootObjects()[ 0 ];
        self.controller.seek( self.controller.session.starts[ 0 ] );
        QTest.qWait( 50 );
        button = window.findChild( QQuickItem, "playButton" );
        center = button.mapToScene( QPointF( button.width() / 2, button.height() / 2 ) ).toPoint();
        QTest.mouseClick( window, Qt.LeftButton, Qt.NoModifier, center );
        self.assertTrue( self.controller.session.playing );
        QTest.keyPress( window, Qt.Key_F );
        QTest.keyPress( window, Qt.Key_A );
        self.assertEqual( self.controller.session.points, 75 );
        QTest.keyRelease( window, Qt.Key_F );
        QTest.keyRelease( window, Qt.Key_A );
        self.assertFalse( self.controller.session.physical );
        window.close();
        engine.deleteLater();
        QTest.qWait( 10 );


    def check_qml_ble_retry( self, listening ):
        engine = QQmlApplicationEngine();
        engine.addImageProvider( "sheet", PdfImages() );
        engine.rootContext().setContextProperty( "tutor", self.controller );
        errors = [];
        engine.warnings.connect( lambda messages: errors.extend( message.toString() for message in messages ) );
        engine.load( QUrl.fromLocalFile( str( ROOT / "src/piano/qml/Main.qml" ) ) );
        window = engine.rootObjects()[ 0 ];
        choice = window.findChild( QQuickItem, "inputChoice" );
        connect = window.findChild( QQuickItem, "connectButton" );
        disconnect = window.findChild( QQuickItem, "disconnectButton" );
        worker = Mock();
        worker.is_alive.return_value = True;
        def start():
            self.controller.inputs.stop();
            self.controller.inputs.stop_event = threading.Event();
            self.controller.inputs.worker = worker;
            worker.is_alive.return_value = True;
            self.controller.inputs.send( ( "status", "Connecting to GZUT-MIDI…", False ) );
        def click( item ):
            center = item.mapToScene( QPointF( item.width() / 2, item.height() / 2 ) ).toPoint();
            QTest.mouseClick( window, Qt.LeftButton, Qt.NoModifier, center );
            QTest.qWait( 30 );
        try:
            with patch.object( self.controller.inputs, "ble", side_effect=start ) as ble:
                self.controller.connectInput( "BLE" );
                QTest.qWait( 30 );
                self.assertEqual( choice.property( "currentText" ), "BLE" );
                self.assertFalse( connect.isEnabled() );
                self.assertEqual( disconnect.property( "text" ), "Cancel" );
                if listening:
                    self.controller.inputs.send( ( "status", "BLE connected: GZUT-MIDI", True ) );
                    QTest.qWait( 30 );
                    self.assertEqual( disconnect.property( "text" ), "Disconnect" );
                click( disconnect );
                self.assertTrue( window.isVisible() );
                self.assertFalse( self.controller.connected );
                self.assertTrue( self.controller.inputs.stop_event.is_set() );
                self.assertEqual( choice.property( "currentText" ), "BLE" );
                self.assertFalse( connect.isEnabled() );
                self.assertEqual( disconnect.property( "text" ), "Closing…" );
                worker.is_alive.return_value = False;
                QTest.qWait( 30 );
                self.assertTrue( connect.isEnabled() );
                click( connect );
                self.assertEqual( ble.call_count, 2 );
                self.assertEqual( self.controller.input_mode, "BLE" );
                self.assertEqual( choice.property( "currentText" ), "BLE" );
                self.assertTrue( window.isVisible() );
                self.assertEqual( errors, [] );
        finally:
            self.controller.disconnectInput();
            worker.is_alive.return_value = False;
            window.close();
            engine.deleteLater();
            QTest.qWait( 10 );

    def test_qml_cancel_keeps_window_and_ble_selection_for_retry( self ):
        self.check_qml_ble_retry( False );

    def test_qml_disconnect_keeps_window_and_ble_selection_for_retry( self ):
        self.check_qml_ble_retry( True );

    def test_ble_failure_keeps_error_and_manual_retry_ready( self ):
        self.controller.input_mode = self.controller.input_selection = "BLE";
        self.controller.inputs.send( ( "status", "BLE: connection refused", False ) );
        self.controller.inputs.send( ( "closed", ) );
        self.controller.tick();
        self.assertEqual( self.controller.input_status, "BLE: connection refused" );
        self.assertEqual( self.controller.state[ "inputSelection" ], "BLE" );
        self.assertFalse( self.controller.state[ "inputBusy" ] );
        self.assertTrue( self.controller.timer.isActive() );

    def test_note_input_auto_plays_and_updates_qml_streak( self ):
        self.controller.configure( "melodyOnly", False );
        engine = QQmlApplicationEngine();
        engine.addImageProvider( "sheet", PdfImages() );
        engine.rootContext().setContextProperty( "tutor", self.controller );
        engine.load( QUrl.fromLocalFile( str( ROOT / "src/piano/qml/Main.qml" ) ) );
        window = engine.rootObjects()[ 0 ];
        self.controller.seek( self.controller.session.starts[ 0 ] );
        QTest.qWait( 30 );
        streak = window.findChild( QQuickItem, "streakLabel" );
        best = window.findChild( QQuickItem, "bestStreakLabel" );
        badge = window.findChild( QQuickItem, "strikeComboBadge" );
        self.assertFalse( self.controller.session.playing );
        self.assertFalse( badge.isVisible() );
        self.assertEqual( streak.property( "text" ), "0 streak  1×" );
        QTest.keyPress( window, Qt.Key_F );
        QTest.keyPress( window, Qt.Key_A );
        QTest.qWait( 30 );
        self.assertTrue( self.controller.session.playing );
        self.assertTrue( badge.isVisible() );
        self.assertEqual( self.controller.state[ "streak" ], 2 );
        self.assertEqual( self.controller.state[ "bestStreak" ], 2 );
        self.assertEqual( self.controller.state[ "multiplier" ], 1 );
        self.assertEqual( streak.property( "text" ), "2 streak  1×" );
        self.assertEqual( best.property( "text" ), "BEST 2 · 100%" );
        QTest.keyRelease( window, Qt.Key_F );
        QTest.keyRelease( window, Qt.Key_A );
        window.close();
        engine.deleteLater();
        QTest.qWait( 10 );

    def test_progress_persistence_and_new_best_banner( self ):
        self.controller.configure( "melodyOnly", False );
        self.controller.seek( self.controller.session.starts[ 0 ] );
        self.controller.debugKey( 70, True, 0 );
        self.controller.debugKey( 65, True, 0 );
        self.assertEqual( self.controller.state[ "savedBestPoints" ], 75 );
        self.assertEqual( self.controller.state[ "savedBestStreak" ], 2 );
        self.controller.close();
        second = Controller();
        try:
            deadline = time.monotonic() + 5;
            while second.session is None and time.monotonic() < deadline:
                self.app.processEvents();
                time.sleep( 0.02 );
            self.assertIsNotNone( second.session );
            self.assertEqual( second.state[ "savedBestPoints" ], 75 );
            self.assertEqual( second.state[ "savedBestStreak" ], 2 );
            popups = [];
            second.popup.connect( popups.append );
            second.seek( second.session.starts[ 0 ] );
            second.debugKey( 70, True, 0 );
            second.debugKey( 65, True, 0 );
            second.debugKey( 70, False, 0 );
            second.debugKey( 65, False, 0 );
            second.session.tick( time.monotonic() + 10 );
            next_pitch = second.session.groups[ second.session.index ][ 0 ].pitch;
            second.note( next_pitch, 90, 15, time.monotonic() + 10, debug=True );
            second.publish();
            self.assertEqual( second.state[ "savedBestStreak" ], 3 );
            self.assertIn( "New Best Streak!", popups );
        finally:
            second.close();

    def test_repeat_mistakes_qml_checkbox_and_settings( self ):
        engine = QQmlApplicationEngine();
        engine.addImageProvider( "sheet", PdfImages() );
        engine.rootContext().setContextProperty( "tutor", self.controller );
        errors = [];
        engine.warnings.connect( lambda messages: errors.extend( message.toString() for message in messages ) );
        engine.load( QUrl.fromLocalFile( str( ROOT / "src/piano/qml/Main.qml" ) ) );
        window = engine.rootObjects()[ 0 ];
        QTest.qWait( 30 );
        box = window.findChild( QQuickItem, "repeatMistakesCheck" );
        center = box.mapToScene( QPointF( box.width() / 2, box.height() / 2 ) ).toPoint();
        QTest.mouseClick( window, Qt.LeftButton, Qt.NoModifier, center );
        QTest.qWait( 30 );
        self.assertTrue( self.controller.config[ "repeatMistakes" ] );
        self.assertTrue( self.controller.session.repeat_mistakes );
        self.controller.configure( "repeatMeasures", 4 );
        self.controller.configure( "speedLadder", False );
        self.controller.configure( "mistakeTolerance", 5 );
        self.assertEqual( self.controller.session.repeat_measures, 4 );
        self.assertFalse( self.controller.session.speed_ladder );
        self.assertEqual( self.controller.session.mistake_tolerance, 5 );
        self.assertEqual( errors, [] );
        window.close();
        engine.deleteLater();
        QTest.qWait( 10 );

    def test_remembers_last_input_and_auto_connects( self ):
        self.controller.selectInput( "BLE" );
        with patch.object( self.controller.audio, "start", side_effect=lambda *args: setattr( self.controller.audio, "enabled", True ) ):
            self.controller.setSound( True );
        self.controller.configure( "mistakeTolerance", 4 );
        self.controller.configure( "sheetPage", 2 );
        self.controller.configure( "sheetZoom", 1.75 );
        self.controller.configure( "windowWidth", 1280 );
        self.controller.configure( "windowHeight", 760 );
        self.controller.configure( "fullscreen", True );
        self.assertEqual( self.controller.config[ "lastInput" ], "BLE" );
        self.assertTrue( self.controller.config[ "sound" ] );
        self.controller.close();
        with patch( "piano.controller.Audio.start" ) as audio_start:
            second = Controller();
            try:
                self.assertEqual( second.state[ "inputSelection" ], "BLE" );
                self.assertTrue( second.config[ "sound" ] );
                self.assertEqual( audio_start.call_count, 1 );
                self.assertEqual( second.config[ "mistakeTolerance" ], 4 );
                self.assertEqual( second.config[ "sheetPage" ], 2 );
                self.assertEqual( second.config[ "sheetZoom" ], 1.75 );
                self.assertEqual( second.config[ "windowWidth" ], 1280 );
                self.assertEqual( second.config[ "windowHeight" ], 760 );
                self.assertTrue( second.config[ "fullscreen" ] );
                with patch.object( second.inputs, "ble" ) as ble:
                    second.autoConnectLastInput();
                    self.assertEqual( ble.call_count, 1 );
            finally:
                second.close();

    def test_melody_only_default_and_hands_controls( self ):
        self.assertEqual( self.controller.config[ "hands" ], "Both" );
        self.assertFalse( self.controller.config[ "melodyOnly" ] );
        self.assertEqual( self.controller.config[ "maxFingers" ], 10 );
        self.assertEqual( self.controller.config[ "accompaniment" ], "Dim" );
        self.assertGreaterEqual( max( len( group ) for group in self.controller.session.groups ), 6 );
        medium_ends = [ note[ "end" ] for note in self.controller.notes ];
        self.controller.configure( "difficulty", "Hard" );
        hard_ends = [ note[ "end" ] for note in self.controller.notes ];
        self.assertGreater( sum( h > m + 1e-6 for h, m in zip( hard_ends, medium_ends ) ), 0 );
        self.controller.configure( "difficulty", "Medium" );
        self.controller.configure( "melodyOnly", True );
        self.assertLessEqual( max( len( group ) for group in self.controller.session.groups ), 3 );
        self.controller.configure( "hands", "Left" );
        self.assertTrue( all( note[ "hand" ] == "L" for note in self.controller.notes if note[ "inHand" ] ) );

    def test_app_icon_svg_loads_as_qicon( self ):
        from PySide6.QtGui import QIcon;
        icon = QIcon( str( ROOT / "assets/visuals/piano-icon.svg" ) );
        self.assertFalse( icon.isNull() );
        self.assertFalse( icon.pixmap( 64, 64 ).isNull() );

    def test_demo_auto_play_advances_and_stops_cleanly( self ):
        played = [];
        self.controller.configure( "hands", "Left" );
        allowed_pitches = { note.pitch for group in self.controller.session.groups for note in group };
        with patch.object( self.controller.audio, "start", side_effect=lambda *args: setattr( self.controller.audio, "enabled", True ) ), patch.object( self.controller.audio, "note", side_effect=lambda p, v, c=0: played.append( ( p, v ) ) ), patch.object( self.controller.audio, "panic" ), patch.object( self.controller.audio, "stop", side_effect=lambda: setattr( self.controller.audio, "enabled", False ) ):
            self.controller.toggleDemo();
            self.assertTrue( self.controller.state[ "demo" ] );
            self.assertTrue( self.controller.session.playing );
            self.controller._demo_wall = time.monotonic() - 2.0;
            self.controller.tick();
            self.assertGreater( self.controller.session.position, 1.0 );
            self.assertTrue( any( v > 0 for _, v in played ) );
            self.assertTrue( all( p in allowed_pitches for p, v in played if v > 0 ) );
            pos_before = self.controller.session.position;
            played.clear();
            self.controller.configure( "melodyOnly", True );
            self.assertAlmostEqual( self.controller.session.position, pos_before, places=2 );
            self.controller._demo_wall = time.monotonic() - 3.0;
            self.controller.tick();
            self.assertGreater( self.controller.session.position, pos_before + 2.0 );
            self.assertTrue( any( v > 0 for _, v in played ) );
            self.assertEqual( self.controller.session.points, 0 );
            self.controller.toggleDemo();
            self.assertFalse( self.controller.state[ "demo" ] );
            self.assertFalse( self.controller.session.playing );

    def test_port_sorting_and_resilient_name_matching( self ):
        with patch( "mido.get_input_names", return_value=[ "Midi Through:Midi Through Port-0 14:0", "GZUT-MIDI:GZUT-MIDI Bluetooth 129:0" ] ):
            self.controller.refreshPorts();
        self.assertEqual( self.controller.port_names, [ "GZUT-MIDI:GZUT-MIDI Bluetooth 129:0", "Midi Through:Midi Through Port-0 14:0" ] );
        self.assertEqual( self.controller._resolve_port( "GZUT-MIDI:GZUT-MIDI Bluetooth 128:0" ), "GZUT-MIDI:GZUT-MIDI Bluetooth 129:0" );


if __name__ == "__main__":
    unittest.main();
