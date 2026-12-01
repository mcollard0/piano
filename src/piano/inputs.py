"""One selected hardware input, bounded queue, and cancellable BLE worker."""
import importlib.util;
from pathlib import Path;
from queue import Queue, Full;
import sys;
import threading;
import time;


class Inputs:
    def __init__( self ):
        self.queue = Queue( maxsize=8192 );
        self.port, self.worker, self.stop_event = None, None, threading.Event();
        self.generation, self.overrun = 0, False;
        self.diagnostic = False;

    def send( self, event, generation=None ):
        if generation is not None and generation != self.generation:
            return;
        try:
            token = None if event[ 0 ] in ( "score", "load_error" ) else self.generation if generation is None else generation;
            self.queue.put_nowait( ( token, event ) );
        except Full:
            self.overrun = True;
            self.stop_event.set();

    def ports( self ):
        import mido;
        names = mido.get_input_names();
        return sorted( names, key=lambda name: ( "midi through" in name.lower(), name.lower() ) );
    @property
    def ble_active( self ):
        return bool( self.worker and self.worker.is_alive() );

    def stop( self ):
        self.generation += 1;
        self.stop_event.set();
        if self.port is not None:
            self.port.close();
            self.port = None;

    def usb( self, name ):
        import mido;
        self.stop();
        token = self.generation;
        def callback( message ):
            if message.type in ( "note_on", "note_off", "control_change" ):
                self.send( ( "midi", time.monotonic(), message ), token );
        self.port = mido.open_input( name, callback=callback );
        self.send( ( "status", f"MIDI connected: {name}", True ) );

    def ble( self ):
        if self.ble_active:
            raise RuntimeError( "Previous BLE connection is still closing; try again in a moment." );
        self.stop();
        self.stop_event = threading.Event();
        stop_event, token = self.stop_event, self.generation;
        self.send( ( "status", "Connecting to GZUT-MIDI…", False ) );
        def work():
            transport, trace = None, None;
            try:
                path = Path( __file__ ).resolve().parents[ 2 ] / "tools" / "ble_midi_probe.py";
                spec = importlib.util.spec_from_file_location( "piano_ble_transport", path );
                module = importlib.util.module_from_spec( spec );
                sys.modules[ spec.name ] = module;
                spec.loader.exec_module( module );
                owner = self;
                trace = module.Receipt( lambda text: print( f"BLE {text}", flush=True ) ) if self.diagnostic else None;
                class Bridge:
                    started = 0.0;
                    def packet( self, value, raw=False ):
                        if trace is not None:
                            trace.packet( value, raw );
                        try:
                            for message in module.decode_packet( bytes( value ) ):
                                owner.send( ( "ble", time.monotonic(), message ), token );
                        except ValueError as error:
                            owner.send( ( "status", f"BLE packet: {error}", True ), token );
                transport = module.BluezProbe( module.arguments( [ "--seconds", "0" ] ), Bridge(), stop_event );
                transport.on_status = lambda text: self.send( ( "status", text, False ), token );
                def ready():
                    if trace is not None:
                        trace.started = time.monotonic();
                    self.send( ( "status", "BLE connected: GZUT-MIDI", True ), token );
                transport.on_ready = ready;
                transport.run();
            except InterruptedError:
                pass;
            except Exception as error:
                self.send( ( "status", f"BLE: {error}", False ), token );
            finally:
                try:
                    if transport is not None:
                        transport.cleanup();
                except Exception as error:
                    self.send( ( "status", f"BLE: cleanup failed: {error}", False ), token );
                finally:
                    self.send( ( "closed", ), token );
                    if self.diagnostic and transport is not None and trace is not None:
                        trace.summary();
        self.worker = threading.Thread( target=work, name="piano-ble", daemon=True );
        self.worker.start();

    def close( self ):
        self.stop();
        if self.worker:
            self.worker.join( timeout=7 );
