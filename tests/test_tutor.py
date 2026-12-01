import io;
from pathlib import Path;
import sys;
import tempfile;
import unittest;
import zipfile;

ROOT = Path( __file__ ).resolve().parents[ 1 ];
sys.path.insert( 0, str( ROOT / "src" ) );
from piano.geometry import keyboard_geometry;
from piano.score import make_score, tempo_seconds, load_score, write_midi, musicxml_text;
from piano.session import Session;


def demo( pitches=( 60, 64, 67 ), duration=2 ):
    return make_score( "test", [ ( pitch, f"{( 'C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B' )[ pitch % 12 ]}4", 0, duration, "", "" ) for pitch in pitches ], ( ( 0, 60 ), ) );


class ScoreTests( unittest.TestCase ):
    def test_tempo_change_inside_note( self ):
        score = make_score( "tempo", [ ( 60, "C4", 0, 4, "", "" ) ], ( ( 0, 120 ), ( 2, 60 ) ) );
        self.assertEqual( score.notes[ 0 ].end, 3 );
        self.assertEqual( tempo_seconds( 3, score.tempos ), 2 );

    def test_bundled_edition_midi_round_trip( self ):
        score = load_score( ROOT / "assets/scores/clair-de-lune.mxl" );
        self.assertEqual( len( score.notes ), 1507 );
        self.assertAlmostEqual( score.length, 280.4347826087 );
        with tempfile.TemporaryDirectory() as temporary:
            path = Path( temporary ) / "roundtrip.mid";
            write_midi( score, path );
            copy = load_score( path );
        self.assertEqual( len( copy.notes ), len( score.notes ) );
        self.assertAlmostEqual( copy.length, score.length, places=3 );
        self.assertEqual( [ item.pitch for item in copy.notes ], [ item.pitch for item in score.notes ] );

    def test_entities_and_archive_traversal_rejected( self ):
        with self.assertRaises( Exception ):
            musicxml_text( b'<!DOCTYPE x [<!ENTITY steal SYSTEM "file:///etc/passwd">]><score-partwise>&steal;</score-partwise>' );
        buffer = io.BytesIO();
        with zipfile.ZipFile( buffer, "w" ) as archive:
            archive.writestr( "../score.xml", "<score-partwise/>" );
        with self.assertRaises( ValueError ):
            musicxml_text( buffer.getvalue(), True );

    def test_invalid_events( self ):
        for pitch, onset, duration in ( ( 20, 0, 1 ), ( 60, -1, 1 ), ( 60, 0, 0 ), ( 60, float( "nan" ), 1 ) ):
            with self.assertRaises( ValueError ):
                make_score( "bad", [ ( pitch, "C4", onset, duration, "", "" ) ] );

    def test_geometry( self ):
        keys = keyboard_geometry();
        self.assertEqual( len( keys ), 88 );
        self.assertEqual( sum( not item[ "black" ] for item in keys ), 52 );
        self.assertEqual( sum( item[ "black" ] for item in keys ), 36 );
        self.assertEqual( keys[ 0 ][ "pitch" ], 21 );
        self.assertEqual( keys[ -1 ][ "x" ] + keys[ -1 ][ "width" ], 52 );

    def test_tied_musicxml_is_one_hold( self ):
        xml = b'''<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions><time><beats>2</beats><beat-type>4</beat-type></time></attributes><note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><tie type="start"/><notations><tied type="start"/></notations></note></measure><measure number="2"><note><pitch><step>C</step><octave>4</octave></pitch><duration>2</duration><tie type="stop"/><notations><tied type="stop"/></notations></note></measure></part></score-partwise>''';
        with tempfile.TemporaryDirectory() as temporary:
            path = Path( temporary ) / "ties.xml";
            path.write_bytes( xml );
            score = load_score( path );
        self.assertEqual( len( score.notes ), 1 );
        self.assertEqual( score.notes[ 0 ].duration, 4 );

    def test_unison_voices_and_repeated_pitch_are_physically_playable( self ):
        score = make_score( "unisons", [ ( 60, "C4", 0, 1, "1", "1" ), ( 60, "C4", 0, 4, "1", "2" ), ( 60, "C4", 2, 1, "2", "3" ) ], ( ( 0, 60 ), ) );
        self.assertEqual( len( score.notes ), 2 );
        self.assertEqual( score.notes[ 0 ].duration, 2 );
        self.assertEqual( score.notes[ 0 ].voice, "1,2" );

    def test_measure_bounds_for_clair_de_lune_and_default_meter( self ):
        clair = load_score( ROOT / "assets/scores/clair-de-lune.mxl" );
        self.assertEqual( len( clair.measures ), 72 );
        self.assertGreaterEqual( clair.measures[ -1 ][ 1 ], clair.length - 1e-6 );
        four_four = make_score( "bars", [ ( 60, "C4", 0, 4, "", "" ), ( 64, "E4", 4, 4, "", "" ) ], ( ( 0, 120 ), ) );
        self.assertEqual( four_four.measures, ( ( 0.0, 2.0 ), ( 2.0, 4.0 ) ) );


class SessionTests( unittest.TestCase ):
    def session( self, difficulty="Medium", score=None ):
        session = Session( score or demo() );
        session.difficulty = difficulty;
        session.seek( 0 );
        session.playing = True;
        session.tick( 0 );
        return session;

    def test_medium_waits_for_entire_chord( self ):
        session = self.session();
        session.note_on( 60 );
        session.tick( 5 );
        self.assertEqual( session.position, 0 );
        session.note_on( 64 );
        session.note_on( 67 );
        session.tick( 5.5 );
        self.assertEqual( session.position, 0.5 );
        self.assertEqual( session.points, 75 );

    def test_easy_one_note_and_no_full_chord_bonus( self ):
        session = self.session( "Easy" );
        session.note_on( 60 );
        session.tick( 0.5 );
        self.assertEqual( session.position, 0.5 );
        self.assertEqual( session.points, 0 );

    def test_hard_85_percent_is_accepted( self ):
        session = self.session( "Hard", demo( ( 60, ), duration=2 ) );
        session.note_on( 60 );
        session.tick( 1.7 );
        session.note_off( 60 );
        self.assertEqual( session.retry_serial, 0 );
        self.assertEqual( session.points, 200 );

    def test_failed_hold_rewinds_and_no_duplicate_chord_points( self ):
        session = self.session( "Hard", demo( ( 60, ), duration=2 ) );
        session.note_on( 60 );
        session.tick( 0.1 );
        session.note_off( 60 );
        self.assertEqual( session.retry_serial, 1 );
        self.assertLess( session.position, 0 );
        session.tick( 1 );
        session.tick( 2 );
        session.note_on( 60 );
        self.assertEqual( session.points, 100 );
        session.tick( 4 );
        session.note_off( 60 );
        self.assertEqual( session.points, 200 );

    def test_long_hold_retries_instead_of_deadlock( self ):
        session = self.session( "Hard", demo( ( 60, ), duration=2 ) );
        session.note_on( 60 );
        session.tick( 2.5 );
        self.assertEqual( session.retry_serial, 1 );
        self.assertLess( session.position, 0 );

    def test_manual_pause_does_not_count_hold_time( self ):
        session = self.session( "Hard", demo( ( 60, ), duration=2 ) );
        session.note_on( 60 );
        session.tick( 1 );
        session.playing = False;
        session.tick( 10 );
        session.playing = True;
        session.tick( 11 );
        session.note_off( 60 );
        self.assertEqual( session.points, 200 );

    def test_speed_scales_clock_and_short_note_allowance( self ):
        session = self.session( "Hard", demo( ( 60, ), duration=2 ) );
        session.speed = 0.5;
        session.note_on( 60 );
        session.tick( 4 );
        session.note_off( 60 );
        self.assertEqual( session.points, 200 );

    def test_overlapping_voices_and_repeated_attack( self ):
        score = make_score( "overlap", [ ( 60, "C4", 0, 3, "1", "1" ), ( 64, "E4", 1, 1, "2", "1" ), ( 64, "E4", 2, 1, "2", "1" ) ], ( ( 0, 60 ), ) );
        session = self.session( "Hard", score );
        session.note_on( 60 );
        session.tick( 1 );
        session.note_on( 64 );
        session.tick( 2 );
        session.note_off( 64 );
        session.note_on( 64 );
        session.tick( 3 );
        session.note_off( 64 );
        session.note_off( 60 );
        self.assertEqual( session.retry_serial, 0 );
        self.assertEqual( len( session.valid_holds ), 3 );

    def test_continuous_does_not_retry( self ):
        session = self.session( "Hard", demo( ( 60, ), duration=2 ) );
        session.mode = "Continuous";
        session.note_on( 60 );
        session.tick( 0.2 );
        session.note_off( 60 );
        self.assertEqual( session.retry_serial, 0 );

    def test_seek_clear_and_restart( self ):
        session = self.session();
        session.note_on( 60 );
        session.seek( 1 );
        self.assertFalse( session.physical );
        self.assertFalse( session.hold_start );
        session.points = 100;
        session.restart();
        self.assertEqual( session.points, 0 );

    def scale( self ):
        return make_score( "scale", [ ( pitch, "C4", index, 1, "", "" ) for index, pitch in enumerate( ( 60, 62, 64, 65, 67, 69 ) ) ], ( ( 0, 60 ), ) );

    def play_until( self, session, count, clock ):
        while session.index < count:
            clock = max( clock, session.starts[ session.index ] ) + 0.01;
            session.tick( clock );
            if session.index >= count:
                break;
            pitch = session.groups[ session.index ][ 0 ].pitch;
            session.note_on( pitch );
            session.note_off( pitch );
        return clock;

    def test_loop_on_error_rewinds_repeats_then_continues( self ):
        session = self.session( score=self.scale() );
        session.loop_on_error, session.reverse_notes, session.mistake_tolerance = True, 2, 0;
        clock = self.play_until( session, 4, 0 );
        session.tick( clock := clock + 1 );
        self.assertEqual( session.index, 4 );
        session.note_on( 61 );
        session.note_off( 61 );
        self.assertEqual( ( session.index, session.retry_serial ), ( 2, 1 ) );
        self.assertIn( "backed up 2 notes", session.feedback );
        clock = self.play_until( session, 3, clock );
        session.tick( clock := clock + 1 );
        session.note_on( 61 );
        self.assertEqual( ( session.index, session.retry_serial ), ( 1, 2 ) );
        clock = self.play_until( session, 6, clock );
        self.assertEqual( session.retry_serial, 2 );

    def test_loop_on_error_ignores_early_correct_key_and_disabled_setting( self ):
        session = self.session( score=self.scale() );
        session.reverse_notes, session.mistake_tolerance = 2, 0;
        clock = self.play_until( session, 3, 0 );
        session.note_on( 61 );
        self.assertEqual( ( session.index, session.retry_serial ), ( 3, 0 ) );
        session.loop_on_error = True;
        session.note_on( 65 );
        self.assertEqual( session.retry_serial, 0 );
        session.note_on( 64 );
        self.assertEqual( ( session.index, session.retry_serial ), ( 1, 1 ) );

    def test_debug_target_ignores_octave_and_accidental( self ):
        score = make_score( "spelling", [ ( 73, "C♯5", 0, 1, "", "" ) ] );
        session = self.session( score=score );
        self.assertEqual( session.debug_pitch( "C" ), 73 );
        self.assertEqual( session.debug_pitch( "C", -1 ), 71 );

    def test_entire_bundled_song_in_hard_wait_mode( self ):
        score = load_score( ROOT / "assets/scores/clair-de-lune.mxl" );
        session = self.session( "Hard", score );
        events = [];
        for note in score.notes:
            events.extend( [ ( note.start, 1, note.pitch ), ( note.end, 0, note.pitch ) ] );
        for instant, down, pitch in sorted( events ):
            session.tick( instant );
            if down:
                session.note_on( pitch );
            else:
                session.note_off( pitch );
        self.assertEqual( session.retry_serial, 0 );
        self.assertEqual( len( session.valid_holds ), len( score.notes ) );
        self.assertFalse( session.hold_start );


    def test_dense_continuous_notes_can_follow_a_missed_chord( self ):
        score = make_score( "dense", [ ( 60, "C4", 0, 0.1, "", "" ), ( 64, "E4", 0.1, 0.1, "", "" ), ( 67, "G4", 0.2, 0.1, "", "" ) ], ( ( 0, 60 ), ) );
        session = self.session( "Medium", score );
        session.mode = "Continuous";
        session.tick( 0.1 );
        self.assertTrue( session.note_on( 64 ) );
        session.tick( 0.2 );
        self.assertTrue( session.note_on( 67 ) );

    def test_note_on_starts_playback_when_not_playing( self ):
        session = Session( self.scale() );
        session.loop_on_error = True;
        session.tick( 0 );
        self.assertFalse( session.playing );
        session.note_on( 61 );
        self.assertTrue( session.playing );
        self.assertEqual( session.retry_serial, 0 );
        session.tick( 1 );
        self.assertAlmostEqual( session.position, -1.0 );
        session.seek( 0 );
        session.playing = False;
        session.tick( 2 );
        self.assertTrue( session.note_on( 60 ) );
        self.assertTrue( session.playing );
        self.assertEqual( session.streak, 1 );

    def test_note_streak_multiplier_best_and_resets( self ):
        score = make_score( "run", [ ( 60 + ( index % 12 ), "C4", index, 0.5, "", "" ) for index in range( 32 ) ], ( ( 0, 60 ), ) );
        session = self.session( "Medium", score );
        clock = self.play_until( session, 9, 0 );
        self.assertEqual( ( session.streak, session.multiplier, session.best_streak ), ( 9, 1, 9 ) );
        points_before = session.points;
        clock = self.play_until( session, 10, clock );
        self.assertEqual( ( session.streak, session.multiplier, session.best_streak ), ( 10, 2, 10 ) );
        self.assertEqual( session.points - points_before, 150 );
        self.assertEqual( session.popup, "10 note streak! 2×" );
        clock = self.play_until( session, 20, clock );
        self.assertEqual( ( session.streak, session.multiplier, session.popup ), ( 20, 3, "20 note streak! 3×" ) );
        clock = self.play_until( session, 30, clock );
        self.assertEqual( ( session.streak, session.multiplier, session.popup ), ( 30, 4, "30 note streak! 4×" ) );
        clock = self.play_until( session, 31, clock );
        self.assertEqual( ( session.streak, session.multiplier ), ( 31, 4 ) );
        session.tick( clock := clock + 1 );
        session.note_on( 21 );
        self.assertEqual( ( session.streak, session.multiplier, session.best_streak ), ( 0, 1, 31 ) );
        session.restart();
        self.assertEqual( ( session.streak, session.best_streak, session.points ), ( 0, 0, 0 ) );

    def test_streak_resets_on_continuous_miss_and_hard_failed_hold( self ):
        session = self.session( "Medium", self.scale() );
        session.mode = "Continuous";
        session.note_on( 60 );
        session.note_off( 60 );
        self.assertEqual( session.streak, 1 );
        session.tick( 2.0 );
        self.assertEqual( ( session.streak, session.best_streak ), ( 0, 1 ) );
        hard = self.session( "Hard", demo( ( 60, ), duration=2 ) );
        hard.note_on( 60 );
        self.assertEqual( hard.streak, 1 );
        hard.tick( 0.1 );
        hard.note_off( 60 );
        self.assertEqual( ( hard.streak, hard.best_streak ), ( 0, 1 ) );

    def test_accuracy_and_pulse_serials( self ):
        session = self.session( "Medium", self.scale() );
        clock = self.play_until( session, 2, 0 );
        self.assertEqual( ( session.hit_serial, session.miss_serial, session.streak_lost_serial, session.accuracy ), ( 2, 0, 0, 100 ) );
        session.tick( clock := clock + 1 );
        session.note_on( 21 );
        self.assertEqual( ( session.miss_serial, session.streak_lost_serial, session.accuracy ), ( 1, 1, 67 ) );
        session.note_on( 21 );
        self.assertEqual( ( session.miss_serial, session.streak_lost_serial ), ( 2, 1 ) );

    def test_repeat_mistakes_learning_loop_and_speed_ladder( self ):
        score = make_score( "bars", [ ( 60, "C4", 0, 1, "", "" ), ( 62, "D4", 4, 1, "", "" ), ( 64, "E4", 8, 1, "", "" ), ( 65, "F4", 12, 1, "", "" ) ], ( ( 0, 60 ), ), meters=( ( 0, "4/4" ), ) );
        session = self.session( "Medium", score );
        session.repeat_mistakes, session.repeat_measures, session.speed_ladder, session.speed, session.mistake_tolerance = True, 2, True, 0.8, 0;
        clock = self.play_until( session, 2, 0 );
        session.tick( clock := clock + 10 );
        self.assertEqual( session.index, 2 );
        session.note_on( 21 );
        self.assertEqual( session.learning_loop, ( 1, 2, 4.0, 12.0 ) );
        self.assertEqual( session.index, 1 );
        for expected_speed in ( 0.9, 1.0 ):
            clock = self.play_until( session, 3, clock );
            session.tick( clock := clock + 10 );
            self.assertAlmostEqual( session.speed, expected_speed );
            self.assertTrue( session.speed_changed );
            self.assertIsNotNone( session.learning_loop );
            session.speed_changed = False;
        clock = self.play_until( session, 3, clock );
        session.tick( clock := clock + 10 );
        self.assertIsNone( session.learning_loop );
        self.assertEqual( session.popup, "Section mastered!" );
        self.assertEqual( session.index, 3 );

    def test_mistake_tolerance_allows_slips_before_looping( self ):
        score = make_score( "bars", [ ( 60, "C4", 0, 1, "", "" ), ( 62, "D4", 4, 1, "", "" ), ( 64, "E4", 8, 1, "", "" ) ], ( ( 0, 60 ), ), meters=( ( 0, "4/4" ), ) );
        session = self.session( "Medium", score );
        session.repeat_mistakes, session.repeat_measures, session.mistake_tolerance = True, 2, 2;
        clock = self.play_until( session, 2, 0 );
        session.tick( clock := clock + 10 );
        session.note_on( 21 );
        self.assertIsNone( session.learning_loop );
        self.assertIn( "1/2 tolerated", session.feedback );
        session.note_on( 21 );
        self.assertIsNone( session.learning_loop );
        self.assertIn( "2/2 tolerated", session.feedback );
        session.note_on( 21 );
        self.assertEqual( session.learning_loop, ( 1, 2, 4.0, 12.0 ) );

    def test_hands_filter_and_melody_only( self ):
        score = make_score( "hands", [ ( 48, "C3", 0, 1, "1", "" ), ( 55, "G3", 0, 1, "1", "" ), ( 60, "C4", 0, 1, "0", "" ), ( 64, "E4", 0, 1, "0", "" ), ( 72, "C5", 0, 1, "0", "" ) ], ( ( 0, 60 ), ) );
        session = self.session( "Medium", score );
        self.assertEqual( [ session.note_hands[ note.id ] for note in score.notes ], [ "L", "L", "R", "R", "R" ] );
        session.melody_only = True;
        session.rebuild_groups();
        self.assertEqual( [ note.pitch for note in session.groups[ 0 ] ], [ 48, 64, 72 ] );
        session.hands = "Left";
        session.rebuild_groups();
        self.assertEqual( [ note.pitch for note in session.groups[ 0 ] ], [ 48, 55 ] );
        session.melody_only = False;
        session.rebuild_groups();
        self.assertEqual( [ note.pitch for note in session.groups[ 0 ] ], [ 48, 55 ] );

    def test_sustain_pedal_keeps_hard_hold_alive_until_release( self ):
        session = self.session( "Hard", demo( ( 60, ), duration=2 ) );
        session.note_on( 60 );
        session.tick( 0.2 );
        session.control_change( 64, 127 );
        session.tick( 0.3 );
        session.note_off( 60 );
        self.assertEqual( session.retry_serial, 0 );
        self.assertIn( 0, session.hold_start );
        session.tick( 1.9 );
        session.control_change( 64, 0 );
        self.assertEqual( session.retry_serial, 0 );
        self.assertEqual( session.points, 200 );

    def test_pedal_hold_trimming_in_medium_and_full_holds_in_hard( self ):
        score = load_score( ROOT / "assets/scores/clair-de-lune.mxl" );
        medium = Session( score );
        medium.difficulty, medium.max_fingers = "Medium", 10;
        medium.rebuild_groups();
        trimmed_medium = [ note.id for note in score.notes if medium.effective_ends[ note.id ] < note.end - 1e-6 ];
        self.assertEqual( len( trimmed_medium ), 67 );
        self.assertEqual( len( medium.active_ids ), len( score.notes ) );
        hard = Session( score );
        hard.difficulty = "Hard";
        hard.rebuild_groups();
        self.assertTrue( all( hard.effective_ends[ note.id ] == note.end for note in score.notes ) );


if __name__ == "__main__":
    unittest.main();
