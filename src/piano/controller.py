"""Qt-facing state; only this GUI-thread controller mutates the session."""
import json;
from pathlib import Path;
from queue import Empty;
import threading;
import time;

from PySide6.QtCore import QObject, Property, Signal, Slot, QSettings, QTimer, QUrl;
from PySide6.QtGui import QColor;
from PySide6.QtPdf import QPdfDocument;

from .audio import Audio;
from .geometry import keyboard_geometry;
from .inputs import Inputs;
from .score import load_score;
from .session import Session, DIFFICULTIES;

ROOT = Path( __file__ ).resolve().parents[ 2 ];
DEFAULTS = { "widthScale": 1.0, "offset": 0.0, "lookahead": 6.0, "keyHeight": 160, "labels": True, "raisedAccidentals": True, "flames": True, "noteColor": "#e3446b", "correctColor": "#6be7bb", "sheet": False, "sheetHeight": 210, "sheetInvert": True, "volume": 0.5, "driver": "pulseaudio", "channel": -1, "speed": 1.0, "tolerance": 0.25, "mode": "Wait", "difficulty": "Medium", "loopOnError": False, "reverseNotes": 3 };
SESSION_FIELDS = { "mode": "mode", "difficulty": "difficulty", "speed": "speed", "tolerance": "tolerance", "loopOnError": "loop_on_error", "reverseNotes": "reverse_notes" };


class Controller( QObject ):
    changed = Signal();
    notesChanged = Signal();
    configChanged = Signal();
    scoreChanged = Signal();
    popup = Signal( str );

    def __init__( self, parent=None ):
        super().__init__( parent );
        self.settings = QSettings( "LocalPiano", "PianoTutor" );
        try:
            saved = json.loads( self.settings.value( "config/v1", "{}" ) );
        except ( ValueError, TypeError ):
            saved = {};
        self._config = dict( DEFAULTS );
        self.session, self._notes, self._state = None, [], {};
        self.inputs, self.audio = Inputs(), Audio();
        self.input_status, self.connected, self.input_mode = "Debug keyboard — click the practice area; A–G, Shift/Alt accidentals", False, "Debug";
        self.input_selection = "Debug";
        self.load_token, self.debug_held, self.port_names = 0, {}, [];
        self._pdf = QUrl.fromLocalFile( str( ROOT / "assets/scores/clair-de-lune.pdf" ) ).toString();
        self._pdf_pages = 5;
        self._sf = str( ROOT / "assets/audio/GeneralUser-GS.sf2" );
        self.last_retry = 0;
        self.last_port_check = 0.0;
        for name, value in saved.items() if isinstance( saved, dict ) else []:
            self.configure( name, value );
        self.timer = QTimer( self );
        self.timer.timeout.connect( self.tick );
        self.timer.start( 16 );
        self.refreshPorts();
        self.load( str( ROOT / "assets/scores/clair-de-lune.mxl" ) );
        self.publish();

    @Property( "QVariantMap", notify=changed )
    def state( self ):
        return self._state;

    @Property( "QVariantMap", notify=configChanged )
    def config( self ):
        return self._config;

    @Property( "QVariantList", constant=True )
    def keys( self ):
        return keyboard_geometry();

    @Property( "QVariantList", notify=notesChanged )
    def notes( self ):
        return self._notes;

    @Property( str, notify=scoreChanged )
    def pdf( self ):
        return self._pdf;
    @Property( int, notify=scoreChanged )
    def pdfPages( self ):
        return self._pdf_pages;

    def publish( self ):
        session = self.session;
        key_states = {};
        if session:
            target = session.groups[ session.index ] if session.index < len( session.groups ) else [];
            for note in target:
                key_states[ str( note.pitch ) ] = "required";
            correct = { session.score.notes[ identity ].pitch for identity in session.hold_start };
            for channel, pitch in session.physical:
                key_states[ str( pitch ) ] = "correct" if pitch in correct else "wrong";
        self._state = {
            "title": session.score.title if session else "Loading Clair de lune…", "composer": session.score.composer if session else "",
            "position": session.position if session else -2.0, "length": session.score.length if session else 1.0,
            "playing": bool( session and session.playing ), "waiting": bool( session and session.waiting ), "points": session.points if session else 0,
            "streak": session.streak if session else 0, "bestStreak": session.best_streak if session else 0, "multiplier": session.multiplier if session else 1,
            "feedback": session.feedback if session else self.input_status, "inputStatus": self.input_status, "connected": self.connected, "inputMode": self.input_mode,
            "inputSelection": self.input_selection, "inputBusy": self.inputs.ble_active,
            "ports": self.port_names, "keys": key_states, "difficultyText": DIFFICULTIES[ self._config[ "difficulty" ] ],
            "sound": self.audio.enabled, "loaded": session is not None, "warnings": " ".join( session.score.warnings ) if session else "",
            "loop": bool( session and session.loop_enabled ), "loopStart": session.loop_start if session else 0, "loopEnd": session.loop_end if session else 1,
        };
        self.changed.emit();
        if session and session.popup:
            self.popup.emit( session.popup );
            session.popup = "";

    @Slot( str, "QVariant" )
    def configure( self, name, value ):
        ranges = { "widthScale": ( 0.5, 2.5 ), "offset": ( -1500, 1500 ), "lookahead": ( 2, 16 ), "keyHeight": ( 90, 260 ), "sheetHeight": ( 100, 400 ), "volume": ( 0, 1 ), "channel": ( -1, 15 ), "speed": ( 0.1, 2 ), "tolerance": ( 0.04, 1 ), "reverseNotes": ( 1, 20 ) };
        if name not in DEFAULTS:
            return;
        if name in ranges:
            try:
                value = float( value );
                low, high = ranges[ name ];
                if not low <= value <= high:
                    return;
                if name in ( "keyHeight", "sheetHeight", "channel", "reverseNotes" ):
                    value = int( value );
            except ( TypeError, ValueError ):
                return;
        elif isinstance( DEFAULTS[ name ], bool ):
            if not isinstance( value, bool ):
                return;
        elif name in ( "noteColor", "correctColor" ):
            if not QColor( str( value ) ).isValid():
                return;
            value = QColor( str( value ) ).name();
        elif name == "mode" and value not in ( "Wait", "Continuous" ):
            return;
        elif name == "difficulty" and value not in DIFFICULTIES:
            return;
        elif name == "driver" and value not in ( "pulseaudio", "pipewire", "alsa" ):
            return;
        self._config[ name ] = value;
        if self.session:
            if name in ( "mode", "difficulty" ):
                self.panic();
                self.session.seek( self.session.position );
            for key, attribute in SESSION_FIELDS.items():
                setattr( self.session, attribute, self._config[ key ] );
        if name == "volume":
            self.audio.volume( value );
        self.settings.setValue( "config/v1", json.dumps( self._config ) );
        self.configChanged.emit();

    @Slot( str )
    def selectInput( self, selection ):
        self.input_selection = selection;
        self.publish();

    @Slot()
    def disconnectInput( self ):
        self.panic();
        self.inputs.stop();
        self.connected, self.input_mode = False, "Debug";
        self.input_status = "Closing BLE connection… Connect will be available after cleanup." if self.inputs.ble_active else "Disconnected. Click Connect to retry, or select Debug.";
        self.publish();

    @Slot( str )
    def load( self, filename ):
        if filename.startswith( "file:" ):
            filename = QUrl( filename ).toLocalFile();
        self.load_token += 1;
        token = self.load_token;
        self.input_status = "Loading score…";
        if self.session:
            self.session.playing = False;
        self.panic();
        def work():
            try:
                self.inputs.send( ( "score", token, load_score( filename ) ) );
            except Exception as error:
                self.inputs.send( ( "load_error", token, str( error ) ) );
        threading.Thread( target=work, name="piano-score", daemon=True ).start();

    @Slot()
    def playPause( self ):
        if self.session:
            self.session.playing = not self.session.playing;
            self.session.last_wall = time.monotonic();
            if not self.session.playing:
                self.panic();
                self.session.feedback = "Paused — held inputs cleared. Resume to retry this point.";
            self.publish();

    @Slot()
    def restart( self ):
        self.panic();
        if self.session:
            self.session.restart();
        self.publish();

    @Slot( float )
    def seek( self, position ):
        self.panic();
        if self.session:
            self.session.seek( position );
        self.publish();

    @Slot()
    def panic( self ):
        self.audio.panic();
        self.debug_held.clear();
        if self.session:
            self.session.clear_input();

    @Slot()
    def refreshPorts( self ):
        try:
            self.port_names = self.inputs.ports();
        except Exception as error:
            self.input_status = f"MIDI ports: {error}";
            self.port_names = [];
        self.publish();

    @Slot( str )
    def connectInput( self, selection ):
        if selection == "BLE" and self.inputs.ble_active:
            self.input_status = "BLE is already connected; Disconnect before reconnecting." if self.connected else "BLE is still connecting or closing; cancel or wait for cleanup.";
            self.publish();
            return;
        self.panic();
        self.input_selection = selection;
        try:
            if selection == "BLE":
                self.inputs.ble();
                self.connected = False;
            elif selection == "Debug":
                self.inputs.stop();
                self.input_status = "Debug keyboard: A–G selects the target octave/accidental; Shift sharp / Alt flat.";
                self.connected = False;
            else:
                self.inputs.usb( selection );
            self.input_mode = selection;
        except Exception as error:
            self.input_status = str( error );
            self.connected = False;
        self.publish();

    @Slot( int, bool, int )
    def debugKey( self, key, down, accidental ):
        if self.input_mode != "Debug" or not self.session or not 65 <= key <= 71:
            return;
        if down and key not in self.debug_held:
            pitch = self.session.debug_pitch( chr( key ), accidental );
            self.debug_held[ key ] = pitch;
            self.note( pitch, 90, 15, time.monotonic(), debug=True );
            self.publish();
        elif not down and key in self.debug_held:
            self.note( self.debug_held.pop( key ), 0, 15, time.monotonic(), debug=True );
            self.publish();

    @Slot( int, bool )
    def pointerKey( self, pitch, down ):
        if self.input_mode == "Debug":
            self.note( pitch, 90 if down else 0, 15, time.monotonic(), debug=True );
            self.publish();

    def note( self, pitch, velocity, channel, timestamp, debug=False ):
        if not debug and self._config[ "channel" ] not in ( -1, channel ):
            return;
        if self.session:
            self.session.tick( max( timestamp, self.session.last_wall or timestamp ) );
            if velocity:
                self.session.note_on( pitch, channel );
            else:
                self.session.note_off( pitch, channel );
        self.audio.note( pitch, velocity, channel );

    @Slot( bool )
    def setSound( self, enabled ):
        try:
            if enabled:
                self.audio.start( self._sf, self._config[ "volume" ], self._config[ "driver" ] );
            else:
                self.audio.stop();
        except Exception as error:
            self.input_status = str( error );
        self.publish();

    @Slot( str )
    def setSoundfont( self, filename ):
        self._sf = QUrl( filename ).toLocalFile() if filename.startswith( "file:" ) else filename;
        if self.audio.enabled:
            self.setSound( True );

    @Slot( str )
    def setPdf( self, filename ):
        path = QUrl( filename ).toLocalFile() if filename.startswith( "file:" ) else filename;
        document = QPdfDocument();
        if not Path( path ).is_file() or Path( path ).stat().st_size > 20_000_000 or document.load( path ) != QPdfDocument.Error.None_:
            self.input_status = "Could not open reference PDF (20 MB limit).";
            return;
        self._pdf_pages = document.pageCount();
        document.close();
        self._pdf = QUrl.fromLocalFile( str( Path( path ).resolve() ) ).toString();
        self.scoreChanged.emit();

    @Slot( str )
    def loopAction( self, action ):
        if not self.session:
            return;
        if action == "A":
            self.session.loop_start = max( 0.0, self.session.position );
        elif action == "B":
            self.session.loop_end = min( self.session.score.length, max( self.session.loop_start + 0.2, self.session.position ) );
        elif self.session.loop_end > self.session.loop_start:
            self.session.loop_enabled = not self.session.loop_enabled;
        self.publish();

    def tick( self ):
        now = time.monotonic();
        for _ in range( 8192 ):
            try:
                token, event = self.inputs.queue.get_nowait();
            except Empty:
                break;
            if token is not None and token != self.inputs.generation:
                continue;
            if event[ 0 ] == "score" and event[ 1 ] == self.load_token:
                self.session = Session( event[ 2 ] );
                self.last_retry = 0;
                for key, attribute in SESSION_FIELDS.items():
                    setattr( self.session, attribute, self._config[ key ] );
                geometry = { item[ "pitch" ]: item for item in keyboard_geometry() };
                self._notes = [ { "id": note.id, "pitch": note.pitch, "label": note.label, "start": note.start, "end": note.end, "x": geometry[ note.pitch ][ "x" ], "width": geometry[ note.pitch ][ "width" ], "black": geometry[ note.pitch ][ "black" ] } for note in self.session.score.notes ];
                if self.input_mode == "Debug" and not self.inputs.ble_active:
                    self.input_status = "Score ready. Select Debug, BLE, or a MIDI port.";
                self.notesChanged.emit();
                self.scoreChanged.emit();
            elif event[ 0 ] == "load_error" and event[ 1 ] == self.load_token:
                self.input_status = f"Score import failed: {event[ 2 ]}";
            elif event[ 0 ] == "status":
                self.input_status, self.connected = event[ 1: ];
                if not self.connected:
                    self.panic();
            elif event[ 0 ] == "closed":
                self.connected = False;
                self.panic();
                if not self.input_status.startswith( "BLE:" ):
                    self.input_status = "BLE disconnected. Reconnect or select Debug.";
            elif event[ 0 ] in ( "ble", "midi" ):
                timestamp, message = event[ 1: ];
                if event[ 0 ] == "ble":
                    kind, channel = message.status & 0xF0, message.status & 0x0F;
                    if kind in ( 0x80, 0x90 ):
                        self.note( message.data[ 0 ], message.data[ 1 ] if kind == 0x90 else 0, channel, timestamp );
                    elif kind == 0xB0 and self._config[ "channel" ] in ( -1, channel ):
                        self.audio.control( channel, *message.data );
                elif message.type in ( "note_on", "note_off" ):
                    self.note( message.note, message.velocity if message.type == "note_on" else 0, message.channel, timestamp );
                elif message.type == "control_change" and self._config[ "channel" ] in ( -1, message.channel ):
                    self.audio.control( message.channel, message.control, message.value );
        if self.inputs.overrun:
            self.inputs.overrun = False;
            self.panic();
            self.input_status = "Input queue overflow: voices cleared; reconnect the device.";
        if self.input_status.startswith( "Closing BLE connection" ) and not self.inputs.ble_active:
            self.input_status = "BLE disconnected. Click Connect to retry; the selected input is unchanged.";
        if now - self.last_port_check >= 2:
            self.last_port_check = now;
            try:
                self.port_names = self.inputs.ports();
                if self.connected and self.input_mode not in ( "Debug", "BLE" ) and self.input_mode not in self.port_names:
                    self.inputs.stop();
                    self.connected = False;
                    self.panic();
                    if self.session:
                        self.session.playing = False;
                    self.input_status = "MIDI device disconnected. Select a port and reconnect.";
            except Exception as error:
                self.input_status = f"MIDI refresh: {error}";
        if self.session:
            self.session.tick( max( now, self.session.last_wall or now ) );
            if self.session.retry_serial != self.last_retry:
                self.last_retry = self.session.retry_serial;
                self.audio.panic();
                self.debug_held.clear();
        self.publish();

    def close( self ):
        self.timer.stop();
        self.inputs.close();
        self.audio.stop();
        self.settings.sync();
