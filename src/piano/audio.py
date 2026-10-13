"""Small, typed libfluidsynth binding; no output to the physical instrument."""
import ctypes;
from ctypes.util import find_library;
from pathlib import Path;


class Audio:
    def __init__( self ):
        self.lib = None;
        self.settings = self.synth = self.driver = None;
        self.enabled = False;

    def start( self, soundfont, volume=0.5, driver="pulseaudio" ):
        self.stop();
        if not Path( soundfont ).is_file():
            raise ValueError( "Soundfont not found; silent practice remains available." );
        name = find_library( "fluidsynth" );
        if not name:
            raise RuntimeError( "FluidSynth library is unavailable; silent practice remains available." );
        self.lib = ctypes.CDLL( name );
        pointer, integer, number, text = ctypes.c_void_p, ctypes.c_int, ctypes.c_double, ctypes.c_char_p;
        signatures = {
            "new_fluid_settings": ( pointer, [] ),
            "fluid_settings_setstr": ( integer, [ pointer, text, text ] ),
            "fluid_settings_setnum": ( integer, [ pointer, text, number ] ),
            "new_fluid_synth": ( pointer, [ pointer ] ),
            "new_fluid_audio_driver": ( pointer, [ pointer, pointer ] ),
            "fluid_synth_sfload": ( integer, [ pointer, text, integer ] ),
            "fluid_synth_program_select": ( integer, [ pointer, integer, integer, integer, integer ] ),
            "fluid_synth_noteon": ( integer, [ pointer, integer, integer, integer ] ),
            "fluid_synth_noteoff": ( integer, [ pointer, integer, integer ] ),
            "fluid_synth_cc": ( integer, [ pointer, integer, integer, integer ] ),
            "fluid_synth_set_gain": ( None, [ pointer, ctypes.c_float ] ),
            "fluid_synth_all_sounds_off": ( integer, [ pointer, integer ] ),
            "delete_fluid_audio_driver": ( None, [ pointer ] ),
            "delete_fluid_synth": ( None, [ pointer ] ),
            "delete_fluid_settings": ( None, [ pointer ] ),
        };
        for name, ( result, args ) in signatures.items():
            function = getattr( self.lib, name );
            function.restype, function.argtypes = result, args;
        try:
            self.settings = self.lib.new_fluid_settings();
            if not self.settings:
                raise RuntimeError( "FluidSynth could not create settings." );
            self.lib.fluid_settings_setstr( self.settings, b"audio.driver", driver.encode() );
            self.lib.fluid_settings_setnum( self.settings, b"synth.gain", float( volume ) );
            self.synth = self.lib.new_fluid_synth( self.settings );
            if not self.synth:
                raise RuntimeError( "FluidSynth could not create a synth." );
            sfid = self.lib.fluid_synth_sfload( self.synth, str( soundfont ).encode(), 1 );
            if sfid < 0:
                raise RuntimeError( "FluidSynth could not load this soundfont." );
            for channel in range( 16 ):
                self.lib.fluid_synth_program_select( self.synth, channel, sfid, 0, 0 );
            self.driver = self.lib.new_fluid_audio_driver( self.settings, self.synth );
            if not self.driver:
                raise RuntimeError( f"Audio output {driver!r} could not start; choose another driver or practise silently." );
            self.enabled = True;
        except Exception:
            self.stop();
            raise;

    def note( self, pitch, velocity, channel=0 ):
        if self.enabled:
            if velocity > 0:
                self.lib.fluid_synth_noteon( self.synth, channel, pitch, velocity );
            else:
                self.lib.fluid_synth_noteoff( self.synth, channel, pitch );

    def control( self, channel, number, value ):
        if self.enabled:
            self.lib.fluid_synth_cc( self.synth, channel, number, value );

    def volume( self, value ):
        if self.enabled:
            self.lib.fluid_synth_set_gain( self.synth, float( value ) );

    def panic( self ):
        if self.enabled:
            for channel in range( 16 ):
                self.lib.fluid_synth_cc( self.synth, channel, 64, 0 );
                self.lib.fluid_synth_all_sounds_off( self.synth, channel );

    def stop( self ):
        if self.lib:
            self.panic();
            for name, pointer in ( ( "delete_fluid_audio_driver", self.driver ), ( "delete_fluid_synth", self.synth ), ( "delete_fluid_settings", self.settings ) ):
                if pointer:
                    getattr( self.lib, name )( pointer );
        self.settings = self.synth = self.driver = None;
        self.enabled = False;
