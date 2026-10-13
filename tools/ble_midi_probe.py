#!/usr/bin/env python3
"""Linux BLE-MIDI receive test using BlueZ, dbus-python and GLib; no MIDI output."""

import argparse;
from collections import defaultdict, deque;
from dataclasses import dataclass;
import math;
import re;
import sys;
import threading;
import time;

MIDI_SERVICE = "03b80e5a-ede8-4b33-a751-6ce34ec4c700";
MIDI_IO = "7772e5db-3868-4112-a1a9-f2669d106bf3";
DEVICE = "org.bluez.Device1";
SERVICE = "org.bluez.GattService1";
CHARACTERISTIC = "org.bluez.GattCharacteristic1";
PROPERTIES = "org.freedesktop.DBus.Properties";


@dataclass( frozen=True )
class MidiMessage:
    status: int;
    data: tuple;
    device_ms: int;


def decode_packet( packet ):
    """Decode complete non-SysEx BLE-MIDI messages; running status is packet-local."""
    if len( packet ) < 3 or len( packet ) > 512 or packet[ 0 ] & 0xC0 != 0x80:
        raise ValueError( "Invalid BLE-MIDI packet length/header" );
    if packet[ 1 ] < 0x80:
        raise ValueError( "SysEx continuation is not supported by this note diagnostic" );
    high, low, running, index = packet[ 0 ] & 0x3F, None, None, 1;
    require_timestamp = True;
    while index < len( packet ):
        stamped = packet[ index ] >= 0x80;
        if stamped:
            next_low = packet[ index ] & 0x7F;
            if low is not None and next_low < low:
                high = ( high + 1 ) & 0x3F;
            low = next_low;
            index += 1;
        elif require_timestamp:
            raise ValueError( "Missing BLE-MIDI timestamp" );
        if index == len( packet ):
            raise ValueError( "Timestamp without a MIDI message" );
        status = packet[ index ];
        if status >= 0x80:
            if not stamped:
                raise ValueError( "MIDI status without a timestamp" );
            index += 1;
            if status < 0xF0:
                running = status;
        elif running is not None:
            status = running;
        else:
            raise ValueError( "Running status without a full message in this packet" );
        if status < 0xF0:
            size = 1 if status & 0xF0 in ( 0xC0, 0xD0 ) else 2;
        elif status in ( 0xF1, 0xF3 ):
            size = 1;
        elif status == 0xF2:
            size = 2;
        elif status == 0xF6 or status >= 0xF8:
            size = 0;
        else:
            raise ValueError( f"Unsupported system/SysEx status 0x{status:02x}" );
        data = tuple( packet[ index:index + size ] );
        if len( data ) != size or any( byte >= 0x80 for byte in data ):
            raise ValueError( "Truncated MIDI message or invalid data byte" );
        index += size;
        require_timestamp = status >= 0xF0;
        yield MidiMessage( status, data, ( high << 7 ) | low );


def note_name( pitch ):
    return f"{( 'C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B' )[ pitch % 12 ]}{pitch // 12 - 1}";


class Receipt:
    def __init__( self, emit=print ):
        self.emit = emit;
        self.started = time.monotonic();
        self.counts = defaultdict( int );
        self.held = defaultdict( deque );

    def receive( self, message, now=None ):
        now = time.monotonic() if now is None else now;
        kind, channel = message.status & 0xF0, ( message.status & 0x0F ) + 1;
        prefix = f"{now - self.started:8.3f}s device_ms={message.device_ms:4d}";
        self.counts[ "messages" ] += 1;
        if kind in ( 0x80, 0x90 ):
            pitch, velocity = message.data;
            key = ( channel, pitch );
            on = kind == 0x90 and velocity > 0;
            self.counts[ "note_on" if on else "note_off" ] += 1;
            details = "";
            if on:
                self.held[ key ].append( now );
            elif self.held.get( key ):
                duration = now - self.held[ key ].popleft();
                self.counts[ "matched_pairs" ] += 1;
                details = f" held={duration:.3f}s";
                if not self.held[ key ]:
                    del self.held[ key ];
            else:
                details = " (no matching press observed)";
            self.emit( f"{prefix} {'NOTE ON ' if on else 'NOTE OFF'} {note_name( pitch ):4s} midi={pitch:3d} channel={channel:2d} velocity={velocity:3d}{details}" );
        elif kind == 0xB0 and message.data[ 0 ] == 64:
            self.counts[ "sustain" ] += 1;
            self.emit( f"{prefix} SUSTAIN {'DOWN' if message.data[ 1 ] >= 64 else 'UP'} value={message.data[ 1 ]} channel={channel}" );
        elif message.status < 0xF0:
            self.emit( f"{prefix} MIDI status=0x{message.status:02x} data={message.data}" );

    def packet( self, value, raw=False ):
        packet = bytes( value );
        self.counts[ "packets" ] += 1;
        if raw:
            self.emit( f"RAW {packet.hex( ' ' )}" );
        try:
            for message in decode_packet( packet ):
                self.receive( message );
        except ValueError as error:
            self.counts[ "invalid_packets" ] += 1;
            self.emit( f"WARNING: {error}; packet={packet.hex( ' ' )}" );

    def summary( self ):
        fields = ( "packets", "messages", "note_on", "note_off", "matched_pairs", "sustain", "invalid_packets" );
        self.emit( "SUMMARY: " + " ".join( f"{field}={self.counts[ field ]}" for field in fields ) + f" still_held={sum( len( times ) for times in self.held.values() )}" );
        if self.counts[ "matched_pairs" ]:
            self.emit( "VERIFIED: physical MIDI note presses and matching releases were received over BLE." );
            return 0;
        if self.counts[ "note_on" ]:
            self.emit( "PARTIAL: note presses received, but no matching release; press AND release a key to verify." );
        else:
            self.emit( "NOT VERIFIED: no note press/release pair received. Connection alone is not proof of MIDI input." );
        return 2;


def select_device( objects, adapter_path, name, address=None ):
    matches = [];
    for path, interfaces in objects.items():
        props = interfaces.get( DEVICE, {} );
        if not str( path ).startswith( adapter_path + "/" ) or not props:
            continue;
        match = str( props.get( "Address", "" ) ).casefold() == address.casefold() if address else name.casefold() in ( str( props.get( "Name", "" ) ).casefold(), str( props.get( "Alias", "" ) ).casefold() );
        if match:
            matches.append( ( str( path ), props ) );
    if len( matches ) > 1:
        raise RuntimeError( "Multiple matching devices; select one explicitly with --address." );
    return matches[ 0 ] if matches else None;


def find_midi_io( objects, device_path ):
    services = { str( path ) for path, interfaces in objects.items() if str( path ).startswith( device_path + "/" ) and str( interfaces.get( SERVICE, {} ).get( "UUID", "" ) ).lower() == MIDI_SERVICE };
    for path, interfaces in objects.items():
        props = interfaces.get( CHARACTERISTIC, {} );
        if str( props.get( "Service", "" ) ) in services and str( props.get( "UUID", "" ) ).lower() == MIDI_IO:
            if "notify" not in props.get( "Flags", [] ):
                raise RuntimeError( "MIDI I/O characteristic does not advertise notifications." );
            return str( path );
    raise RuntimeError( "No standard BLE-MIDI service/I/O characteristic; GZUT-MUSIC is audio, not MIDI." );


class BluezProbe:
    def __init__( self, args, receipt, stop_event=None ):
        try:
            import dbus;
            from dbus.mainloop.glib import DBusGMainLoop;
            from gi.repository import GLib;
        except ImportError as error:
            raise RuntimeError( "Requires system Python with dbus-python and PyGObject (on Arch: python-dbus, python-gobject)." ) from error;
        self.dbus, self.glib = dbus, GLib;
        self.context = GLib.MainContext.default();
        self.bus = dbus.SystemBus( private=True, mainloop=DBusGMainLoop() );
        # Bus defaults call native _exit(1) on disconnect, bypassing Qt and Python cleanup.
        self.bus.set_exit_on_disconnect( False );
        try:
            self.manager = dbus.Interface( self.bus.get_object( "org.bluez", "/" ), "org.freedesktop.DBus.ObjectManager" );
        except Exception:
            self.bus.close();
            self.pump();
            raise;
        self.args, self.receipt = args, receipt;
        self.adapter = self.device = self.characteristic = None;
        self.scan_started = self.connect_owned = self.notifying = self.listening = False;
        self.device_path = self.characteristic_path = None;
        self.signal_match = None;
        self.disconnected = False;
        self.stop_event = stop_event or threading.Event();
        self.on_ready = lambda: None;
        self.on_status = lambda text: None;

    def report( self, text ):
        print( text, flush=True );
        self.on_status( text );

    def objects( self ):
        return self.manager.GetManagedObjects( timeout=5 );

    def pump( self ):
        while self.context.pending():
            self.context.iteration( False );
        time.sleep( 0.05 );

    def wait( self, predicate, seconds, description ):
        deadline = time.monotonic() + seconds;
        while time.monotonic() < deadline:
            if self.stop_event.is_set():
                raise InterruptedError( "BLE connection cancelled." );
            self.pump();
            result = predicate();
            if result:
                return result;
        raise RuntimeError( f"Timed out waiting for {description}; no automatic connection retry was made." );

    def changed( self, interface, changed, invalidated, path=None ):
        if self.listening and path == self.characteristic_path and interface == CHARACTERISTIC and "Value" in changed:
            self.receipt.packet( changed[ "Value" ], self.args.raw );
        elif self.listening and path == self.device_path and interface == DEVICE and changed.get( "Connected" ) is not None and not changed[ "Connected" ]:
            print( "ERROR: piano disconnected while listening.", flush=True );
            self.disconnected = True;

    def run( self ):
        adapter_path = "/org/bluez/" + self.args.adapter;
        objects = self.objects();
        adapter_props = objects.get( adapter_path, {} ).get( "org.bluez.Adapter1", {} );
        if not adapter_props.get( "Powered" ):
            raise RuntimeError( f"{self.args.adapter} is missing or powered off; enable Bluetooth yourself, then run again." );
        self.adapter = self.dbus.Interface( self.bus.get_object( "org.bluez", adapter_path ), "org.bluez.Adapter1" );
        choose = lambda: select_device( self.objects(), adapter_path, self.args.name, self.args.address );
        selected = select_device( objects, adapter_path, self.args.name, self.args.address );
        if selected is None or not selected[ 1 ].get( "Connected" ):
            self.report( f"Scanning BLE for {self.args.address or self.args.name!r} for up to {self.args.scan_seconds:g}s; keep the piano powered on." );
            self.adapter.SetDiscoveryFilter( { "Transport": "le" }, timeout=5 );
            self.adapter.StartDiscovery( timeout=5 );
            self.scan_started = True;
            # Keep the discovery lease: dropping it here can remove an unpaired device mid-connect.
            selected = self.wait( choose, self.args.scan_seconds, "the requested piano advertisement" );
        self.device_path, props = selected;
        if self.stop_event.is_set():
            raise InterruptedError( "BLE connection cancelled." );
        print( f"DEVICE name={str( props.get( 'Name', '' ) )!r} address={props.get( 'Address' )} paired={bool( props.get( 'Paired' ) )}", flush=True );
        self.device = self.dbus.Interface( self.bus.get_object( "org.bluez", self.device_path ), DEVICE );
        errors = [];
        if not props.get( "Connected" ):
            self.connect_owned = True;
            self.report( f"Connecting to {self.args.name} once; waiting up to {self.args.connect_timeout:g}s for GATT service resolution." );
            self.device.Connect( reply_handler=lambda: None, error_handler=errors.append, timeout=self.args.connect_timeout );
        def resolved():
            props = self.objects().get( self.device_path, {} ).get( DEVICE, {} );
            if props.get( "Connected" ) and props.get( "ServicesResolved" ):
                return True;
            if errors:
                raise RuntimeError( f"BlueZ connection failed: {errors[ 0 ]}" );
            return False;
        self.wait( resolved, self.args.connect_timeout, "connection and resolved GATT services" );
        self.characteristic_path = find_midi_io( self.objects(), self.device_path );
        self.characteristic = self.dbus.Interface( self.bus.get_object( "org.bluez", self.characteristic_path ), CHARACTERISTIC );
        self.report( f"BLE-MIDI service verified; subscribing to notifications: {self.characteristic_path}" );
        self.characteristic.ReadValue( {}, timeout=10 );
        self.signal_match = self.bus.add_signal_receiver( self.changed, signal_name="PropertiesChanged", dbus_interface=PROPERTIES, bus_name="org.bluez", path_keyword="path" );
        self.characteristic.StartNotify( timeout=10 );
        self.notifying = True;
        if self.scan_started:
            self.adapter.StopDiscovery( timeout=5 );
            self.scan_started = False;
            print( "MIDI notifications ready; closed probe discovery session.", flush=True );
        self.pump();
        self.listening = True;
        self.receipt.started = time.monotonic();
        self.on_ready();
        print( "LISTENING: press AND release piano keys now; try a chord and the sustain pedal. Ctrl+C stops.", flush=True );
        print( "No sound/MIDI output. Printed device timestamps are NOT latency measurements.", flush=True );
        deadline = self.receipt.started + self.args.seconds if self.args.seconds else math.inf;
        while time.monotonic() < deadline and not self.disconnected and not self.stop_event.is_set():
            self.pump();
        if self.disconnected:
            raise RuntimeError( "BLE link was lost; any received note evidence is retained in the summary." );

    def cleanup( self ):
        self.listening = False;
        if self.bus is None:
            return;
        actions = [];
        if self.notifying:
            actions.append( ( "notification subscription", self.characteristic.StopNotify ) );
        if self.scan_started:
            actions.append( ( "probe discovery session", self.adapter.StopDiscovery ) );
        if self.connect_owned:
            actions.append( ( "probe connection", self.device.Disconnect ) );
        for label, action in actions:
            try:
                action( timeout=5 );
                print( f"Closed {label}.", flush=True );
            except Exception as error:
                print( f"WARNING: cleanup of {label}: {error}", file=sys.stderr, flush=True );
        self.notifying = self.scan_started = self.connect_owned = False;
        try:
            if self.signal_match is not None:
                self.signal_match.remove();
        finally:
            self.signal_match = None;
            self.bus.close();
            try:
                # GLib may still dispatch the local Disconnected message; keep its Python owner alive.
                self.pump();
            finally:
                self.bus = None;


def arguments( argv=None ):
    parser = argparse.ArgumentParser( description=__doc__ );
    parser.add_argument( "--name", default="GZUT-MIDI", help="Exact advertised name/alias (default: GZUT-MIDI)." );
    parser.add_argument( "--address", help="Select a specific Bluetooth MAC address instead of its name." );
    parser.add_argument( "--adapter", default="hci0" );
    parser.add_argument( "--scan-seconds", type=float, default=120, help="Discovery/preparation limit in seconds (default: 120)." );
    parser.add_argument( "--connect-timeout", type=float, default=60, help="One connection/service-resolution limit in seconds (default: 60)." );
    parser.add_argument( "--seconds", type=float, default=90, help="Listen after subscription for this duration; 0 means until Ctrl+C." );
    parser.add_argument( "--raw", action="store_true", help="Also print actual BLE notification bytes." );
    args = parser.parse_args( argv );
    if not re.fullmatch( r"hci\d+", args.adapter ) or not args.name:
        parser.error( "Use a valid adapter such as hci0 and a nonempty device name." );
    if args.address and not re.fullmatch( r"(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}", args.address ):
        parser.error( "Invalid Bluetooth address." );
    for field in ( "scan_seconds", "connect_timeout", "seconds" ):
        value = getattr( args, field );
        if not math.isfinite( value ) or not ( 0 <= value <= 3600 ) or ( field != "seconds" and value == 0 ):
            parser.error( f"{field} must be finite and positive (seconds may be 0), at most 3600." );
    return args;


def main( argv=None ):
    args = arguments( argv );
    receipt = Receipt( lambda text: print( text, flush=True ) );
    probe, failed = None, False;
    try:
        probe = BluezProbe( args, receipt );
        probe.run();
    except KeyboardInterrupt:
        print( "\nStopped by user.", flush=True );
    except Exception as error:
        failed = True;
        print( f"ERROR: {error}", file=sys.stderr, flush=True );
    finally:
        if probe is not None:
            probe.cleanup();
    result = receipt.summary();
    return 1 if failed else result;


if __name__ == "__main__":
    sys.exit( main() );
