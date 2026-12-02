"""Qt-facing state; only this GUI-thread controller mutates the session."""
import json;
from pathlib import Path;
from queue import Empty;
import re;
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
DEFAULTS = { "widthScale": 1.0, "offset": 0.0, "lookahead": 6.0, "keyHeight": 160, "labels": True, "raisedAccidentals": True, "flames": True, "noteColor": "#e3446b", "correctColor": "#6be7bb", "sheet": False, "sheetHeight": 210, "sheetInvert": True, "sheetPage": 0, "sheetZoom": 1.0, "volume": 0.5, "driver": "pulseaudio", "channel": -1, "speed": 1.0, "tolerance": 0.25, "mode": "Wait", "difficulty": "Medium", "hands": "Both", "melodyOnly": False, "accompaniment": "Dim", "maxFingers": 10, "loopOnError": False, "reverseNotes": 3, "repeatMistakes": False, "repeatMeasures": 2, "speedLadder": True, "mistakeTolerance": 2, "lastInput": "Debug", "sound": False, "soundfont": "", "lastScore": "", "lastPdf": "", "windowWidth": 1500, "windowHeight": 850, "fullscreen": False };
SESSION_FIELDS = { "mode": "mode", "difficulty": "difficulty", "hands": "hands", "melodyOnly": "melody_only", "maxFingers": "max_fingers", "speed": "speed", "tolerance": "tolerance", "loopOnError": "loop_on_error", "reverseNotes": "reverse_notes", "repeatMistakes": "repeat_mistakes", "repeatMeasures": "repeat_measures", "speedLadder": "speed_ladder", "mistakeTolerance": "mistake_tolerance" };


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
        try:
            saved_progress = json.loads( self.settings.value( "progress/v1", "{}" ) );
        except ( ValueError, TypeError ):
            saved_progress = {};
        self._progress = saved_progress if isinstance( saved_progress, dict ) else {};
        self._run_baseline = { "bestPoints": 0, "bestStreak": 0, "bestAccuracy": 0, "runs": 0 };
        self._notified_best, self._run_recorded = set(), False;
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
        self.demo, self._demo_active, self._demo_wall, self._demo_started_audio, self._demo_note_idx = False, {}, None, False, 0;
        self._loading = True;
        for name, value in saved.items() if isinstance( saved, dict ) else []:
            self.configure( name, value );
        self._loading = False;
        self.input_selection = self._config[ "lastInput" ];
        if self._config[ "soundfont" ] and Path( self._config[ "soundfont" ] ).is_file():
            self._sf = self._config[ "soundfont" ];
        if self._config[ "lastPdf" ] and Path( self._config[ "lastPdf" ] ).is_file():
            self._loading = True;
            self.setPdf( self._config[ "lastPdf" ] );
            self._loading = False;
        if self._config[ "sound" ]:
            self._loading = True;
            self.setSound( True );
            self._loading = False;
        self.timer = QTimer( self );
        self.timer.timeout.connect( self.tick );
        self.timer.start( 16 );
        self.refreshPorts();
        self.input_selection = self._resolve_port( self._config[ "lastInput" ] );
        score_path = self._config[ "lastScore" ] if self._config[ "lastScore" ] and Path( self._config[ "lastScore" ] ).is_file() else str( ROOT / "assets/scores/clair-de-lune.mxl" );
        self.load( score_path );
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

    def _song_key( self ):
        if not self.session:
            return "";
        return Path( self.session.score.path ).name if self.session.score.path else self.session.score.title;

    def _song_record( self ):
        key = self._song_key();
        raw = self._progress.get( key, {} ) if key else {};
        if not isinstance( raw, dict ):
            raw = {};
        return {
            "bestPoints": int( raw.get( "bestPoints", 0 ) or 0 ),
            "bestStreak": int( raw.get( "bestStreak", 0 ) or 0 ),
            "bestAccuracy": int( raw.get( "bestAccuracy", 0 ) or 0 ),
            "runs": int( raw.get( "runs", 0 ) or 0 ),
        };

    def _reset_run_tracking( self ):
        self._run_baseline = self._song_record();
        self._notified_best = set();
        self._run_recorded = False;

    def _update_progress( self, completed=False ):
        if not self.session:
            return None;
        key = self._song_key();
        if not key:
            return None;
        record = self._song_record();
        changed = False;
        banner = None;
        if self.session.points > record[ "bestPoints" ]:
            record[ "bestPoints" ] = self.session.points;
            changed = True;
            if self._run_baseline[ "bestPoints" ] > 0 and "points" not in self._notified_best:
                self._notified_best.add( "points" );
                banner = "New High Score!";
        if self.session.best_streak > record[ "bestStreak" ]:
            record[ "bestStreak" ] = self.session.best_streak;
            changed = True;
            if self._run_baseline[ "bestStreak" ] > 0 and "streak" not in self._notified_best:
                self._notified_best.add( "streak" );
                banner = banner or "New Best Streak!";
        if completed and not self._run_recorded:
            self._run_recorded = True;
            record[ "runs" ] += 1;
            if self.session.accuracy > record[ "bestAccuracy" ]:
                record[ "bestAccuracy" ] = self.session.accuracy;
            changed = True;
        if changed:
            self._progress[ key ] = record;
            self.settings.setValue( "progress/v1", json.dumps( self._progress ) );
            self.settings.sync();
        return banner;

    def _rebuild_notes( self ):
        if not self.session:
            self._notes = [];
            return;
        geometry = { item[ "pitch" ]: item for item in keyboard_geometry() };
        self._notes = [ { "id": note.id, "pitch": note.pitch, "label": note.label, "start": note.start, "end": self.session.effective_ends.get( note.id, note.end ), "x": geometry[ note.pitch ][ "x" ], "width": geometry[ note.pitch ][ "width" ], "black": geometry[ note.pitch ][ "black" ], "hand": self.session.note_hands[ note.id ], "active": note.id in self.session.active_ids, "inHand": note.id in self.session.hand_ids } for note in self.session.score.notes ];
        self.notesChanged.emit();

    def publish( self ):
        session = self.session;
        key_states, matched_ids, held_ids = {}, {}, {};
        learning_text = "";
        best_banner = None;
        if session:
            if session.speed_changed:
                session.speed_changed = False;
                self._config[ "speed" ] = session.speed;
                self.settings.setValue( "config/v1", json.dumps( self._config ) );
                self.settings.sync();
                self.configChanged.emit();
            if not self.demo:
                completed = session.position >= session.score.length - 1e-7 and not session.playing and session.hits > 0;
                best_banner = self._update_progress( completed=completed );
            target = session.groups[ session.index ] if session.index < len( session.groups ) else [];
            for note in target:
                key_states[ str( note.pitch ) ] = "required";
            correct = { session.score.notes[ identity ].pitch for identity in session.hold_start };
            for channel, pitch in session.physical:
                key_states[ str( pitch ) ] = "correct" if pitch in correct else "wrong";
            for identity in session.matched:
                if session.score.notes[ identity ].end >= session.position - 0.5:
                    matched_ids[ str( identity ) ] = True;
            for identity in session.hold_start:
                held_ids[ str( identity ) ] = True;
            if self.demo:
                for nid, pitch in self._demo_active.items():
                    held_ids[ str( nid ) ] = True;
                    key_states[ str( pitch ) ] = "correct";
            if session.learning_loop is not None:
                start_m, end_m = session.learning_loop[ 0 ], session.learning_loop[ 1 ];
                learning_text = f"m. {start_m + 1}" if start_m == end_m else f"m. {start_m + 1}–{end_m + 1}";
        record = self._song_record();
        self._state = {
            "title": session.score.title if session else "Loading Clair de lune…", "composer": session.score.composer if session else "",
            "position": session.position if session else -2.0, "length": session.score.length if session else 1.0,
            "playing": bool( session and session.playing ), "demo": self.demo, "waiting": bool( session and session.waiting and not self.demo ), "points": session.points if session else 0,
            "streak": session.streak if session else 0, "bestStreak": session.best_streak if session else 0, "multiplier": session.multiplier if session else 1,
            "accuracy": session.accuracy if session else 100,
            "hitSerial": session.hit_serial if session else 0, "missSerial": session.miss_serial if session else 0, "streakLostSerial": session.streak_lost_serial if session else 0,
            "retrySerial": session.retry_serial if session else 0, "rewindFrom": session.rewind_from if session else 0.0,
            "matchedIds": matched_ids, "heldIds": held_ids, "learningLoop": learning_text, "sustain": bool( session and session.sustain_down ),
            "savedBestPoints": record[ "bestPoints" ], "savedBestStreak": record[ "bestStreak" ], "savedBestAccuracy": record[ "bestAccuracy" ],
            "feedback": session.feedback if session else self.input_status, "inputStatus": self.input_status, "connected": self.connected, "inputMode": self.input_mode,
            "inputSelection": self.input_selection, "inputBusy": self.inputs.ble_active,
            "ports": self.port_names, "keys": key_states, "difficultyText": DIFFICULTIES[ self._config[ "difficulty" ] ],
            "sound": self.audio.enabled, "loaded": session is not None, "warnings": " ".join( session.score.warnings ) if session else "",
            "loop": bool( session and session.loop_enabled ), "loopStart": session.loop_start if session else 0, "loopEnd": session.loop_end if session else 1,
        };
        self.changed.emit();
        popup_text = session.popup if session and session.popup else best_banner;
        if session and session.popup:
            session.popup = "";
        if popup_text:
            self.popup.emit( popup_text );

    @Slot( str, "QVariant" )
    def configure( self, name, value ):
        ranges = { "widthScale": ( 0.5, 2.5 ), "offset": ( -1500, 1500 ), "lookahead": ( 2, 16 ), "keyHeight": ( 90, 260 ), "sheetHeight": ( 100, 400 ), "sheetPage": ( 0, 10000 ), "sheetZoom": ( 0.5, 3.0 ), "volume": ( 0, 1 ), "channel": ( -1, 15 ), "speed": ( 0.1, 2 ), "tolerance": ( 0.04, 1 ), "reverseNotes": ( 1, 20 ), "repeatMeasures": ( 1, 8 ), "mistakeTolerance": ( 0, 10 ), "maxFingers": ( 6, 10 ), "windowWidth": ( 960, 7680 ), "windowHeight": ( 600, 4320 ) };
        if name not in DEFAULTS:
            return;
        if name in ranges:
            try:
                value = float( value );
                low, high = ranges[ name ];
                if not low <= value <= high:
                    return;
                if name in ( "keyHeight", "sheetHeight", "sheetPage", "channel", "reverseNotes", "repeatMeasures", "mistakeTolerance", "maxFingers", "windowWidth", "windowHeight" ):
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
        elif name == "hands" and value not in ( "Both", "Right", "Left" ):
            return;
        elif name == "accompaniment" and value not in ( "Hide", "Dim", "Show" ):
            return;
        elif name == "driver" and value not in ( "pulseaudio", "pipewire", "alsa" ):
            return;
        elif name == "lastInput":
            if not isinstance( value, str ) or not value or len( value ) > 200:
                return;
        elif name in ( "soundfont", "lastScore", "lastPdf" ):
            if not isinstance( value, str ) or len( value ) > 1024:
                return;
        if self._config.get( name ) == value:
            return;
        self._config[ name ] = value;
        if self.session:
            demo_pos = self.session.position if self.demo else None;
            if name in ( "mode", "difficulty", "hands", "melodyOnly" ):
                if self.demo:
                    self.audio.panic();
                    self._demo_active.clear();
                else:
                    self.panic();
            if name == "repeatMistakes" and not value:
                self.session.learning_loop = None;
            for key, attribute in SESSION_FIELDS.items():
                setattr( self.session, attribute, self._config[ key ] );
            if name in ( "difficulty", "hands", "melodyOnly", "maxFingers" ):
                self.session.rebuild_groups();
                self._rebuild_notes();
            if name in ( "mode", "difficulty", "hands", "melodyOnly" ):
                self.session.seek( demo_pos if demo_pos is not None else self.session.position );
                if self.demo:
                    self._demo_wall = time.monotonic();
                    self._demo_note_idx = self._demo_seek_index( self.session.position );
        if name == "volume":
            self.audio.volume( value );
        if not self._loading:
            self.settings.setValue( "config/v1", json.dumps( self._config ) );
            self.settings.sync();
        self.configChanged.emit();

    @Slot( str )
    def selectInput( self, selection ):
        self.input_selection = selection;
        self.configure( "lastInput", selection );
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
        self.stopDemo( pause=True );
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

    def _demo_seek_index( self, position ):
        notes = self.session.score.notes if self.session else ();
        for index, note in enumerate( notes ):
            if note.start >= position - 1e-7:
                return index;
        return len( notes );

    def stopDemo( self, pause=True ):
        if not self.demo:
            return;
        self.demo = False;
        self._demo_active.clear();
        self._demo_wall = None;
        self.audio.panic();
        if self._demo_started_audio and not self._config[ "sound" ]:
            self.audio.stop();
        self._demo_started_audio = False;
        if self.session and pause:
            self.session.playing = False;
            self.session.feedback = "Demo stopped. Press Play or play any key to practise.";

    @Slot()
    def toggleDemo( self ):
        if not self.session:
            return;
        if self.demo:
            self.stopDemo( pause=True );
            self.publish();
            return;
        if not self.audio.enabled:
            try:
                self.audio.start( self._sf, self._config[ "volume" ], self._config[ "driver" ] );
                self._demo_started_audio = True;
            except Exception as error:
                self.input_status = str( error );
        self.panic();
        if self.session.position < 0 or self.session.position >= self.session.score.length - 1e-6:
            self.session.seek( 0.0 );
        self.demo = True;
        self.session.playing = True;
        self._demo_wall = time.monotonic();
        self._demo_active.clear();
        self._demo_note_idx = self._demo_seek_index( self.session.position );
        self.session.feedback = "Listening to demo… Click Stop demo or play any key to practise.";
        self.publish();

    def _step_demo( self, now ):
        elapsed = max( 0.0, now - ( self._demo_wall or now ) );
        self._demo_wall = now;
        curr = self.session.position + elapsed * self.session.speed;
        notes = self.session.score.notes;
        while self._demo_note_idx < len( notes ) and notes[ self._demo_note_idx ].start <= curr + 1e-7:
            note = notes[ self._demo_note_idx ];
            self._demo_note_idx += 1;
            if note.id in self.session.active_ids and note.end > curr:
                self.audio.note( note.pitch, 72, 0 );
                self._demo_active[ note.id ] = note.pitch;
        for nid in list( self._demo_active ):
            if nid not in self.session.active_ids or notes[ nid ].end <= curr + 1e-7:
                self.audio.note( self._demo_active.pop( nid ), 0, 0 );
        self.session.position = min( curr, self.session.score.length );
        if self.session.loop_enabled and self.session.position >= self.session.loop_end:
            self.audio.panic();
            self._demo_active.clear();
            self.session.seek( self.session.loop_start );
            self._demo_note_idx = self._demo_seek_index( self.session.loop_start );
        elif self.session.position >= self.session.score.length - 1e-7:
            self.stopDemo( pause=True );
            self.session.feedback = "Demo finished. Press Play or play any key to practise.";

    @Slot()
    def playPause( self ):
        if self.demo:
            self.stopDemo( pause=True );
            self.publish();
            return;
        if self.session:
            self.session.playing = not self.session.playing;
            self.session.last_wall = time.monotonic();
            if not self.session.playing:
                self.panic();
                self.session.feedback = "Paused — held inputs cleared. Resume to retry this point.";
            self.publish();

    @Slot()
    def restart( self ):
        self.stopDemo( pause=True );
        self.panic();
        if self.session:
            self.session.restart();
            self._reset_run_tracking();
        self.publish();

    @Slot( float )
    def seek( self, position ):
        self.panic();
        if self.session:
            self.session.learning_loop = None;
            self.session.seek( position );
            if self.demo:
                self._demo_active.clear();
                self._demo_wall = time.monotonic();
                self._demo_note_idx = self._demo_seek_index( self.session.position );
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

    def _port_base( self, name ):
        return re.sub( r"\s+\d+:\d+$", "", str( name ) ).strip().lower();

    def _resolve_port( self, target ):
        if not target or target in ( "Debug", "BLE" ) or target in self.port_names:
            return target or "Debug";
        base = self._port_base( target );
        for port in self.port_names:
            if self._port_base( port ) == base:
                return port;
        for port in self.port_names:
            if self._port_base( port ).startswith( base ) or base.startswith( self._port_base( port ) ):
                return port;
        return target;

    @Slot( str )
    def connectInput( self, selection ):
        selection = self._resolve_port( selection );
        if selection == "BLE" and self.inputs.ble_active:
            self.input_status = "BLE is already connected; Disconnect before reconnecting." if self.connected else "BLE is still connecting or closing; cancel or wait for cleanup.";
            self.publish();
            return;
        self.panic();
        self.input_selection = selection;
        self.configure( "lastInput", selection );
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

    @Slot()
    def autoConnectLastInput( self ):
        self.refreshPorts();
        target = self._resolve_port( self._config.get( "lastInput", "Debug" ) );
        if target and target != "Debug" and not self.connected and not self.inputs.ble_active:
            self.connectInput( target );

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
        if self.demo and velocity:
            self.stopDemo( pause=False );
            if self.session:
                self.session.seek( self.session.position );
                self.session.playing = True;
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
        if not self._loading:
            self.configure( "sound", bool( enabled ) );
        self.publish();

    @Slot( str )
    def setSoundfont( self, filename ):
        self._sf = QUrl( filename ).toLocalFile() if filename.startswith( "file:" ) else filename;
        self.configure( "soundfont", self._sf );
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
        resolved = str( Path( path ).resolve() );
        self._pdf = QUrl.fromLocalFile( resolved ).toString();
        self.configure( "lastPdf", resolved );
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
                if event[ 2 ].path and Path( event[ 2 ].path ).is_file():
                    self.configure( "lastScore", str( Path( event[ 2 ].path ).resolve() ) );
                for key, attribute in SESSION_FIELDS.items():
                    setattr( self.session, attribute, self._config[ key ] );
                self.session.rebuild_groups();
                self.session.seek( -2.0 );
                self._reset_run_tracking();
                self._rebuild_notes();
                if self.input_mode == "Debug" and not self.inputs.ble_active:
                    self.input_status = "Score ready. Select Debug, BLE, or a MIDI port.";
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
                        if self.session:
                            self.session.tick( max( timestamp, self.session.last_wall or timestamp ) );
                            self.session.control_change( message.data[ 0 ], message.data[ 1 ], channel );
                        self.audio.control( channel, *message.data );
                elif message.type in ( "note_on", "note_off" ):
                    self.note( message.note, message.velocity if message.type == "note_on" else 0, message.channel, timestamp );
                elif message.type == "control_change" and self._config[ "channel" ] in ( -1, message.channel ):
                    if self.session:
                        self.session.tick( max( timestamp, self.session.last_wall or timestamp ) );
                        self.session.control_change( message.control, message.value, message.channel );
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
            if self.demo:
                self._step_demo( now );
            else:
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
