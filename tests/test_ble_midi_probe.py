import contextlib;
import importlib.util;
import io;
from pathlib import Path;
import sys;
import threading;
import unittest;
from unittest.mock import Mock, patch;
from types import SimpleNamespace;

PATH = Path( __file__ ).resolve().parents[ 1 ] / "tools" / "ble_midi_probe.py";
SPEC = importlib.util.spec_from_file_location( "ble_midi_probe", PATH );
probe = importlib.util.module_from_spec( SPEC );
sys.modules[ SPEC.name ] = probe;
SPEC.loader.exec_module( probe );


class DecoderTests( unittest.TestCase ):
    def decode( self, text ):
        return list( probe.decode_packet( bytes.fromhex( text ) ) );

    def test_note_and_release( self ):
        events = self.decode( "80 80 90 3c 64 81 80 3c 40" );
        self.assertEqual( [ ( item.status, item.data, item.device_ms ) for item in events ], [ ( 0x90, ( 60, 100 ), 0 ), ( 0x80, ( 60, 64 ), 1 ) ] );

    def test_running_status_with_optional_timestamps( self ):
        events = self.decode( "80 80 90 3c 64 40 64 81 43 64" );
        self.assertEqual( [ item.data[ 0 ] for item in events ], [ 60, 64, 67 ] );
        self.assertEqual( [ item.device_ms for item in events ], [ 0, 0, 1 ] );

    def test_running_status_does_not_cross_packets( self ):
        self.decode( "80 80 90 3c 64" );
        with self.assertRaises( ValueError ):
            self.decode( "80 80 3c 64" );

    def test_system_messages_preserve_running_status( self ):
        events = self.decode( "80 80 90 3c 64 81 f8 82 40 64 83 f1 01 84 43 64" );
        self.assertEqual( [ item.status for item in events ], [ 0x90, 0xF8, 0x90, 0xF1, 0x90 ] );

    def test_system_message_requires_next_timestamp( self ):
        with self.assertRaises( ValueError ):
            self.decode( "80 80 90 3c 64 81 f8 40 64" );

    def test_short_channel_messages( self ):
        events = self.decode( "80 80 c1 05 06 81 d1 22" );
        self.assertEqual( [ item.data for item in events ], [ ( 5, ), ( 6, ), ( 34, ) ] );

    def test_timestamp_wrap( self ):
        events = self.decode( "bf fe 90 3c 64 80 90 40 64" );
        self.assertEqual( [ item.device_ms for item in events ], [ 8190, 0 ] );

    def test_invalid_packets_and_unsupported_sysex( self ):
        for packet in ( "", "80", "00 80 90 3c 64", "c0 80 90 3c 64", "80 80", "80 80 90 3c", "80 80 90 80 64", "80 80 f0 01 02", "80 01 02" ):
            with self.subTest( packet=packet ), self.assertRaises( ValueError ):
                self.decode( packet );
        with self.assertRaises( ValueError ):
            list( probe.decode_packet( b"\x80\x80" + b"\x00" * 511 ) );


class ReceiptTests( unittest.TestCase ):
    def setUp( self ):
        self.lines = [];
        self.receipt = probe.Receipt( self.lines.append );
        self.receipt.started = 0;

    def test_press_alone_is_not_verified( self ):
        self.receipt.receive( probe.MidiMessage( 0x90, ( 60, 100 ), 0 ), 1 );
        self.assertEqual( self.receipt.summary(), 2 );
        self.assertIn( "PARTIAL", self.lines[ -1 ] );

    def test_velocity_zero_release_verifies_pair( self ):
        self.receipt.receive( probe.MidiMessage( 0x90, ( 60, 100 ), 0 ), 1 );
        self.receipt.receive( probe.MidiMessage( 0x90, ( 60, 0 ), 10 ), 1.5 );
        self.assertEqual( self.receipt.summary(), 0 );
        self.assertIn( "held=0.500s", self.lines[ 1 ] );

    def test_chord_channels_and_orphan_release( self ):
        for pitch in ( 60, 64, 67 ):
            self.receipt.receive( probe.MidiMessage( 0x92, ( pitch, 100 ), 0 ), 1 );
        self.receipt.receive( probe.MidiMessage( 0x80, ( 60, 0 ), 0 ), 1.1 );
        self.assertEqual( self.receipt.counts[ "matched_pairs" ], 0 );
        for pitch in ( 60, 64, 67 ):
            self.receipt.receive( probe.MidiMessage( 0x82, ( pitch, 0 ), 0 ), 2 );
        self.assertEqual( self.receipt.counts[ "matched_pairs" ], 3 );
        self.assertFalse( self.receipt.held );

    def test_empty_clock_and_pedal_are_not_note_evidence( self ):
        self.receipt.packet( bytes.fromhex( "80 80 f8 81 b0 40 7f" ) );
        self.assertEqual( self.receipt.counts[ "sustain" ], 1 );
        self.assertEqual( self.receipt.summary(), 2 );

    def test_invalid_packet_is_visible_and_listener_recovers( self ):
        self.receipt.packet( b"\x00\x01\x02" );
        self.receipt.packet( bytes.fromhex( "80 80 90 3c 64 81 80 3c 00" ), raw=True );
        self.assertEqual( self.receipt.counts[ "invalid_packets" ], 1 );
        self.assertEqual( self.receipt.summary(), 0 );
        self.assertTrue( any( line.startswith( "RAW " ) for line in self.lines ) );

    def test_note_names( self ):
        self.assertEqual( [ probe.note_name( pitch ) for pitch in ( 21, 60, 61, 108 ) ], [ "A0", "C4", "C#4", "C8" ] );


class SelectionTests( unittest.TestCase ):
    def setUp( self ):
        self.adapter = "/org/bluez/hci0";
        self.path = self.adapter + "/dev_AA";
        self.objects = { self.path: { probe.DEVICE: { "Name": "GZUT-MIDI", "Address": "AA:BB:CC:DD:EE:FF" } } };

    def test_exact_name_and_address_selection( self ):
        self.assertEqual( probe.select_device( self.objects, self.adapter, "gzut-midi" )[ 0 ], self.path );
        self.assertEqual( probe.select_device( self.objects, self.adapter, "", "aa:bb:cc:dd:ee:ff" )[ 0 ], self.path );
        self.assertIsNone( probe.select_device( self.objects, "/org/bluez/hci1", "GZUT-MIDI" ) );
        self.assertIsNone( probe.select_device( self.objects, self.adapter, "GZUT-MUSIC" ) );

    def test_ambiguous_names_are_rejected( self ):
        self.objects[ self.adapter + "/dev_BB" ] = self.objects[ self.path ];
        with self.assertRaises( RuntimeError ):
            probe.select_device( self.objects, self.adapter, "GZUT-MIDI" );

    def test_characteristic_must_belong_to_target_midi_service( self ):
        service = self.path + "/service0001";
        char = service + "/char0002";
        self.objects[ service ] = { probe.SERVICE: { "UUID": probe.MIDI_SERVICE } };
        self.objects[ char ] = { probe.CHARACTERISTIC: { "UUID": probe.MIDI_IO, "Service": service, "Flags": [ "read", "notify" ] } };
        self.assertEqual( probe.find_midi_io( self.objects, self.path ), char );
        with self.assertRaises( RuntimeError ):
            probe.find_midi_io( self.objects, self.adapter + "/dev_BB" );
        self.objects[ char ][ probe.CHARACTERISTIC ][ "Flags" ] = [ "read" ];
        with self.assertRaises( RuntimeError ):
            probe.find_midi_io( self.objects, self.path );

    def test_arguments_reject_bad_time_and_address( self ):
        self.assertEqual( probe.arguments( [ "--seconds", "0" ] ).seconds, 0 );
        for args in ( [ "--seconds", "nan" ], [ "--seconds", "-1" ], [ "--connect-timeout", "0" ], [ "--address", "bad" ], [ "--adapter", "../bad" ] ):
            with self.subTest( args=args ), contextlib.redirect_stderr( io.StringIO() ), self.assertRaises( SystemExit ):
                probe.arguments( args );


class ConnectionTests( unittest.TestCase ):
    def check_discovery_lifetime( self, cached=False, connected=False ):
        instance = object.__new__( probe.BluezProbe );
        instance.args, instance.receipt = probe.arguments( [ "--seconds", "0" ] ), Mock();
        instance.bus, instance.dbus, instance.on_status = Mock(), Mock(), Mock();
        instance.scan_started = instance.connect_owned = instance.notifying = instance.listening = instance.disconnected = False;
        instance.device_path = instance.characteristic_path = instance.signal_match = None;
        instance.stop_event = threading.Event();
        instance.on_ready = instance.stop_event.set;
        instance.pump = Mock();
        adapter, device, characteristic = Mock(), Mock(), Mock();
        adapter_path = "/org/bluez/hci0";
        device_path = adapter_path + "/dev_AA";
        service_path = device_path + "/service1";
        char_path = service_path + "/char1";
        props = { "Name": "GZUT-MIDI", "Address": "AA:BB:CC:DD:EE:FF", "Connected": connected, "ServicesResolved": connected };
        objects = { adapter_path: { "org.bluez.Adapter1": { "Powered": True } }, service_path: { probe.SERVICE: { "UUID": probe.MIDI_SERVICE } }, char_path: { probe.CHARACTERISTIC: { "UUID": probe.MIDI_IO, "Service": service_path, "Flags": [ "read", "notify" ] } } };
        if cached or connected:
            objects[ device_path ] = { probe.DEVICE: props };
        instance.objects = lambda: objects;
        instance.dbus.Interface.side_effect = lambda obj, interface: { "org.bluez.Adapter1": adapter, probe.DEVICE: device, probe.CHARACTERISTIC: characteristic }[ interface ];
        order = [];
        def start( **kwargs ):
            objects[ device_path ] = { probe.DEVICE: props };
            order.append( "scan" );
        def connect( **kwargs ):
            order.append( "connect" );
            props.update( Connected=True, ServicesResolved=True );
        def stop( **kwargs ):
            self.assertTrue( props[ "Connected" ] );
            self.assertIn( "notify", order );
            order.append( "stop scan" );
        adapter.StartDiscovery.side_effect = start;
        adapter.StopDiscovery.side_effect = stop;
        device.Connect.side_effect = connect;
        characteristic.StartNotify.side_effect = lambda **kwargs: order.append( "notify" );
        def wait( predicate, seconds, description ):
            result = predicate();
            self.assertTrue( result, description );
            return result;
        instance.wait = wait;
        with contextlib.redirect_stdout( io.StringIO() ):
            instance.run();
        self.assertFalse( instance.scan_started );
        self.assertTrue( instance.notifying );
        if connected:
            self.assertEqual( order, [ "notify" ] );
            self.assertFalse( instance.connect_owned );
        else:
            self.assertEqual( order, [ "scan", "connect", "notify", "stop scan" ] );
            self.assertTrue( instance.connect_owned );

    def test_new_device_keeps_discovery_through_notification_subscription( self ):
        self.check_discovery_lifetime();

    def test_cached_disconnected_device_also_gets_a_discovery_lease( self ):
        self.check_discovery_lifetime( cached=True );

    def test_preexisting_connection_does_not_start_discovery_or_reconnect( self ):
        self.check_discovery_lifetime( connected=True );

    def test_longer_defaults_leave_time_to_prepare_the_piano( self ):
        args = probe.arguments( [] );
        self.assertEqual( ( args.scan_seconds, args.connect_timeout ), ( 120, 60 ) );


class CleanupTests( unittest.TestCase ):
    def test_private_bus_disables_native_exit_before_bluez_access( self ):
        bus, dbus, loop, glib = Mock(), Mock(), Mock(), Mock();
        dbus.SystemBus.return_value = bus;
        modules = { "dbus": dbus, "dbus.mainloop.glib": SimpleNamespace( DBusGMainLoop=loop ), "gi.repository": SimpleNamespace( GLib=glib ) };
        with patch.dict( sys.modules, modules ):
            instance = probe.BluezProbe( probe.arguments( [] ), probe.Receipt() );
        dbus.SystemBus.assert_called_once_with( private=True, mainloop=loop.return_value );
        bus.set_exit_on_disconnect.assert_called_once_with( False );
        self.assertEqual( bus.mock_calls[ 0 ][ 0 ], "set_exit_on_disconnect" );
        self.assertIs( instance.context, glib.MainContext.default.return_value );
    def test_probe_preserves_preexisting_connection( self ):
        instance = object.__new__( probe.BluezProbe );
        instance.pump = Mock();
        instance.notifying, instance.scan_started, instance.connect_owned = True, False, False;
        instance.characteristic, instance.device, instance.bus, instance.signal_match = Mock(), Mock(), Mock(), Mock();
        bus, match = instance.bus, instance.signal_match;
        with contextlib.redirect_stdout( io.StringIO() ):
            instance.cleanup();
        instance.characteristic.StopNotify.assert_called_once();
        instance.device.Disconnect.assert_not_called();
        bus.close.assert_called_once();
        match.remove.assert_called_once();

    def test_cleanup_continues_after_notification_failure( self ):
        instance = object.__new__( probe.BluezProbe );
        instance.pump = Mock();
        instance.notifying, instance.scan_started, instance.connect_owned = True, True, True;
        instance.characteristic, instance.adapter, instance.device, instance.bus, instance.signal_match = Mock(), Mock(), Mock(), Mock(), None;
        bus = instance.bus;
        instance.characteristic.StopNotify.side_effect = RuntimeError( "already disconnected" );
        with contextlib.redirect_stdout( io.StringIO() ), contextlib.redirect_stderr( io.StringIO() ):
            instance.cleanup();
        instance.adapter.StopDiscovery.assert_called_once();
        instance.device.Disconnect.assert_called_once();
        bus.close.assert_called_once();

    def test_cleanup_is_idempotent( self ):
        instance = object.__new__( probe.BluezProbe );
        instance.pump = Mock();
        instance.notifying, instance.scan_started, instance.connect_owned = True, False, True;
        instance.characteristic, instance.device, instance.bus, instance.signal_match = Mock(), Mock(), Mock(), Mock();
        bus = instance.bus;
        with contextlib.redirect_stdout( io.StringIO() ):
            instance.cleanup();
            instance.cleanup();
        instance.characteristic.StopNotify.assert_called_once();
        instance.device.Disconnect.assert_called_once();
        bus.close.assert_called_once();
        self.assertIsNone( instance.bus );
    def test_disconnect_callbacks_drain_before_python_bus_owner_is_released( self ):
        instance = object.__new__( probe.BluezProbe );
        instance.notifying = instance.scan_started = instance.connect_owned = False;
        instance.bus, instance.signal_match = Mock(), None;
        bus = instance.bus;
        order = [];
        bus.close.side_effect = lambda: order.append( "close" );
        def dispatch():
            self.assertIs( instance.bus, bus );
            order.append( "dispatch" );
        instance.pump = dispatch;
        instance.cleanup();
        self.assertEqual( order, [ "close", "dispatch" ] );
        self.assertIsNone( instance.bus );

    def test_signal_cleanup_error_still_closes_bus( self ):
        instance = object.__new__( probe.BluezProbe );
        instance.pump = Mock();
        instance.notifying = instance.scan_started = instance.connect_owned = False;
        instance.bus, instance.signal_match = Mock(), Mock();
        bus = instance.bus;
        instance.signal_match.remove.side_effect = RuntimeError( "bus unavailable" );
        with self.assertRaises( RuntimeError ):
            instance.cleanup();
        bus.close.assert_called_once();
        self.assertIsNone( instance.bus );


if __name__ == "__main__":
    unittest.main();
