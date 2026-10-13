"""Hardware-free BLE worker lifecycle tests; fake transports never contact BlueZ."""
from contextlib import ExitStack;
from pathlib import Path;
from queue import Empty;
import sys;
import threading;
from types import SimpleNamespace;
import unittest;
from unittest.mock import Mock, patch;

ROOT = Path( __file__ ).resolve().parents[ 1 ];
sys.path.insert( 0, str( ROOT / "src" ) );
from piano.inputs import Inputs;


class InputTests( unittest.TestCase ):
    def setUp( self ):
        self.inputs = Inputs();
        self.started, self.cleaning, self.release = threading.Event(), threading.Event(), threading.Event();
        self.instances, self.error, self.cleanup_error = [], None, None;
        owner = self;
        class Transport:
            def __init__( self, args, receipt, stop_event ):
                self.stop_event = stop_event;
                owner.instances.append( self );
            def run( self ):
                self.on_status( "Resolving BLE services" );
                if owner.error:
                    raise owner.error;
                self.on_ready();
                owner.started.set();
                self.stop_event.wait( 3 );
            def cleanup( self ):
                owner.cleaning.set();
                owner.release.wait( 3 );
                if owner.cleanup_error:
                    raise owner.cleanup_error;
        module = SimpleNamespace( BluezProbe=Transport, arguments=lambda argv: argv );
        spec = SimpleNamespace( name="test_piano_ble_transport", loader=Mock() );
        self.patches = ExitStack();
        self.patches.enter_context( patch.dict( sys.modules ) );
        self.patches.enter_context( patch( "piano.inputs.importlib.util.spec_from_file_location", return_value=spec ) );
        self.patches.enter_context( patch( "piano.inputs.importlib.util.module_from_spec", return_value=module ) );

    def tearDown( self ):
        self.release.set();
        self.inputs.close();
        self.patches.close();

    def events( self ):
        result = [];
        while True:
            try:
                result.append( self.inputs.queue.get_nowait() );
            except Empty:
                return result;

    def test_cancel_rejects_overlap_and_allows_fresh_manual_retry( self ):
        self.inputs.ble();
        self.assertTrue( self.started.wait( 2 ) );
        first = self.inputs.worker;
        token = self.inputs.generation;
        self.inputs.stop();
        self.assertTrue( self.cleaning.wait( 2 ) );
        self.assertTrue( self.inputs.ble_active );
        with self.assertRaises( RuntimeError ):
            self.inputs.ble();
        self.release.set();
        first.join( 2 );
        self.assertFalse( self.inputs.ble_active );
        self.assertGreater( self.inputs.generation, token );
        self.started.clear();
        self.inputs.ble();
        self.assertTrue( self.started.wait( 2 ) );
        self.assertIsNot( self.inputs.worker, first );
        self.assertEqual( len( self.instances ), 2 );
        self.assertFalse( self.inputs.stop_event.is_set() );

    def test_failure_finishes_without_retry_and_keeps_exact_error( self ):
        self.error = RuntimeError( "org.bluez.Error.Failed: connection refused" );
        self.release.set();
        self.inputs.ble();
        self.inputs.worker.join( 2 );
        self.assertFalse( self.inputs.ble_active );
        self.assertEqual( len( self.instances ), 1 );
        events = [ event for token, event in self.events() ];
        self.assertIn( ( "status", "BLE: org.bluez.Error.Failed: connection refused", False ), events );
        self.assertEqual( events[ -1 ], ( "closed", ) );

    def test_cleanup_failure_still_reports_closed( self ):
        self.error = RuntimeError( "connection failed" );
        self.cleanup_error = RuntimeError( "bus unavailable" );
        self.release.set();
        self.inputs.ble();
        self.inputs.worker.join( 2 );
        events = [ event for token, event in self.events() ];
        self.assertIn( ( "status", "BLE: cleanup failed: bus unavailable", False ), events );
        self.assertEqual( events[ -1 ], ( "closed", ) );


if __name__ == "__main__":
    unittest.main();
