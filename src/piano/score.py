"""Bounded local score import; canonical quarter-note and seconds timelines."""
from collections import defaultdict, deque;
from dataclasses import dataclass;
import io;
from pathlib import Path, PurePosixPath;
import math;
import zipfile;

from defusedxml import ElementTree;

MAX_FILE = 8_000_000;
MAX_XML = 16_000_000;
MAX_NOTES = 100_000;


@dataclass( frozen=True )
class Note:
    id: int;
    pitch: int;
    label: str;
    onset: float;
    duration: float;
    start: float;
    end: float;
    staff: str = "";
    voice: str = "";


@dataclass( frozen=True )
class Score:
    title: str;
    composer: str;
    notes: tuple;
    tempos: tuple;
    meters: tuple;
    length: float;
    path: str = "";
    warnings: tuple = ();
    measures: tuple = ();


def tempo_seconds( quarter, tempos ):
    result, previous, bpm = 0.0, 0.0, 120.0;
    for onset, value in tempos:
        if onset > quarter:
            break;
        result += ( onset - previous ) * 60 / bpm;
        previous, bpm = onset, value;
    return result + ( quarter - previous ) * 60 / bpm;


def measure_bounds( total_quarters, meters, tempos ):
    parsed = [];
    for onset, signature in sorted( meters ):
        try:
            numerator, denominator = map( int, str( signature ).split( "/" ) );
            length = numerator * 4.0 / denominator if numerator > 0 and denominator > 0 else 4.0;
        except ( ValueError, ZeroDivisionError ):
            length = 4.0;
        parsed.append( ( float( onset ), length ) );
    if not parsed or parsed[ 0 ][ 0 ] > 1e-7:
        parsed.insert( 0, ( 0.0, 4.0 ) );
    bounds, quarter, index = [], 0.0, 0;
    while quarter < total_quarters - 1e-7:
        while index + 1 < len( parsed ) and parsed[ index + 1 ][ 0 ] <= quarter + 1e-7:
            index += 1;
        end = quarter + parsed[ index ][ 1 ];
        if index + 1 < len( parsed ) and parsed[ index + 1 ][ 0 ] < end - 1e-7:
            end = parsed[ index + 1 ][ 0 ];
        bounds.append( ( tempo_seconds( quarter, tempos ), tempo_seconds( end, tempos ) ) );
        quarter = end;
    return tuple( bounds ) or ( ( 0.0, tempo_seconds( total_quarters, tempos ) ), );


def make_score( title, events, tempos=( ( 0.0, 120.0 ), ), composer="", meters=(), path="", warnings=() ):
    if len( events ) > MAX_NOTES:
        raise ValueError( "Score exceeds the supported note count." );
    by_onset = { 0.0: 120.0 };
    for onset, bpm in tempos:
        if not math.isfinite( onset ) or onset < 0 or not math.isfinite( bpm ) or not 1 <= bpm <= 1000:
            raise ValueError( "Invalid tempo map." );
        by_onset[ float( onset ) ] = float( bpm );
    tempos = tuple( sorted( by_onset.items() ) );
    attacks = {};
    for pitch, label, onset, duration, staff, voice in events:
        key = ( pitch, round( onset, 9 ) );
        if key not in attacks:
            attacks[ key ] = [ pitch, label, onset, duration, { str( staff ) }, { str( voice ) } ];
        else:
            attack = attacks[ key ];
            attack[ 3 ] = max( attack[ 3 ], duration );
            attack[ 4 ].add( str( staff ) );
            attack[ 5 ].add( str( voice ) );
    normalized = [];
    by_pitch = defaultdict( list );
    for attack in attacks.values():
        by_pitch[ attack[ 0 ] ].append( attack );
    for sequence in by_pitch.values():
        sequence.sort( key=lambda event: event[ 2 ] );
        for index, attack in enumerate( sequence ):
            if index + 1 < len( sequence ):
                attack[ 3 ] = min( attack[ 3 ], sequence[ index + 1 ][ 2 ] - attack[ 2 ] );
            normalized.append( ( *attack[ :4 ], ",".join( sorted( attack[ 4 ] ) ), ",".join( sorted( attack[ 5 ] ) ) ) );
    if len( attacks ) < len( events ):
        warnings = tuple( warnings ) + ( "Notation unisons share one physical key attack; source staff/voice IDs are retained. Overlapping repeats of a pitch require release/restrike.", );
    notes = [];
    for pitch, label, onset, duration, staff, voice in sorted( normalized, key=lambda event: ( event[ 2 ], event[ 0 ] ) ):
        if not 21 <= pitch <= 108:
            raise ValueError( f"Pitch {pitch} is outside the 88-key piano (A0–C8)." );
        if not math.isfinite( onset ) or not math.isfinite( duration ) or onset < 0 or duration <= 0:
            raise ValueError( "Notes must have finite nonnegative onsets and positive durations." );
        notes.append( Note( len( notes ), pitch, label, onset, duration, tempo_seconds( onset, tempos ), tempo_seconds( onset + duration, tempos ), str( staff ), str( voice ) ) );
    if not notes:
        raise ValueError( "Score has no playable piano notes." );
    total_quarters = max( note.onset + note.duration for note in notes );
    return Score( title, composer, tuple( notes ), tempos, tuple( meters ), max( note.end for note in notes ), str( path ), tuple( warnings ), measure_bounds( total_quarters, meters, tempos ) );


def pitch_label( pitch ):
    return ( "C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B" )[ pitch % 12 ] + str( pitch // 12 - 1 );


def musicxml_text( data, compressed=False ):
    if compressed:
        with zipfile.ZipFile( io.BytesIO( data ) ) as archive:
            infos = archive.infolist();
            if len( infos ) > 1000 or sum( item.file_size for item in infos ) > MAX_XML:
                raise ValueError( "MusicXML archive exceeds decompression limits." );
            for item in infos:
                name = PurePosixPath( item.filename );
                if name.is_absolute() or ".." in name.parts or item.flag_bits & 1:
                    raise ValueError( "Unsafe or encrypted MusicXML archive." );
            container = ElementTree.fromstring( archive.read( "META-INF/container.xml" ), forbid_entities=True, forbid_external=True );
            roots = [ element.get( "full-path" ) for element in container.iter() if element.tag.rsplit( "}", 1 )[ -1 ] == "rootfile" ];
            if not roots or not roots[ 0 ]:
                raise ValueError( "MusicXML archive has no root score." );
            data = archive.read( roots[ 0 ] );
    if len( data ) > MAX_XML:
        raise ValueError( "MusicXML is too large." );
    root = ElementTree.fromstring( data, forbid_entities=True, forbid_external=True );
    if root.tag not in ( "score-partwise", "score-timewise" ):
        raise ValueError( "Not a MusicXML score." );
    return data;


def load_xml( data, path ):
    from music21 import converter, tempo, meter, stream;
    safe = musicxml_text( data, path.suffix.lower() == ".mxl" );
    parsed = converter.parseData( safe.decode( "utf-8-sig" ), format="musicxml" );
    parsed = parsed.expandRepeats();
    parsed = parsed.stripTies( inPlace=False, matchByPitch=True );
    tempos = [];
    meters = [];
    for mark in parsed.recurse().getElementsByClass( tempo.MetronomeMark ):
        bpm = mark.getQuarterBPM();
        if bpm is not None:
            tempos.append( ( float( mark.getOffsetInHierarchy( parsed ) ), float( bpm ) ) );
    for mark in parsed.recurse().getElementsByClass( meter.TimeSignature ):
        meters.append( ( float( mark.getOffsetInHierarchy( parsed ) ), mark.ratioString ) );
    events, warnings = [], [];
    for part_index, part in enumerate( parsed.parts ):
        for item in part.recurse().notes:
            if item.duration.isGrace or item.duration.quarterLength == 0:
                warnings.append( "Unmeasured grace notes are shown in the reference score but excluded from timing evaluation." );
                continue;
            onset = float( item.getOffsetInHierarchy( parsed ) );
            voice = item.getContextByClass( stream.Voice );
            pitches = item.pitches;
            for pitch in pitches:
                if abs( float( pitch.ps ) - round( float( pitch.ps ) ) ) > 1e-6:
                    raise ValueError( "Microtonal pitches are not supported by MIDI 1.0 piano input." );
                if pitch.accidental and pitch.accidental.name not in ( "sharp", "flat", "natural", "double-sharp", "double-flat" ):
                    raise ValueError( "Unsupported accidental." );
                accidental = { None: "", "sharp": "♯", "flat": "♭", "natural": "", "double-sharp": "♯♯", "double-flat": "♭♭" }.get( pitch.accidental.name if pitch.accidental else None, "" );
                events.append( ( int( pitch.midi ), f"{pitch.step}{accidental}{pitch.octave}", onset, float( item.duration.quarterLength ), str( part_index ), str( voice.id ) if voice else "" ) );
    metadata = parsed.metadata;
    return make_score( metadata.title if metadata and metadata.title else path.stem, events, tempos or ( ( 0, 120 ), ), metadata.composer if metadata and metadata.composer else "", sorted( set( meters ) ), path, sorted( set( warnings ) ) );


def load_midi( data, path ):
    import mido;
    midi = mido.MidiFile( file=io.BytesIO( data ) );
    if midi.type == 2 or midi.ticks_per_beat <= 0:
        raise ValueError( "Asynchronous/SMPTE MIDI files are not supported." );
    events, tempos, meters, active, warnings = [], [ ( 0, 120 ) ], [], defaultdict( deque ), [];
    ticks = 0;
    for message in mido.merge_tracks( midi.tracks ):
        ticks += message.time;
        onset = ticks / midi.ticks_per_beat;
        if message.type == "set_tempo":
            tempos.append( ( onset, mido.tempo2bpm( message.tempo ) ) );
        elif message.type == "time_signature":
            meters.append( ( onset, f"{message.numerator}/{message.denominator}" ) );
        elif message.type == "note_on" and message.velocity > 0:
            if message.channel == 9:
                warnings.append( "Percussion-channel notes were excluded." );
            else:
                active[ ( message.channel, message.note ) ].append( onset );
        elif message.type in ( "note_off", "note_on" ) and message.channel != 9:
            key = ( message.channel, message.note );
            if active[ key ]:
                start = active[ key ].popleft();
                if onset > start:
                    events.append( ( message.note, pitch_label( message.note ), start, onset - start, str( message.channel ), "" ) );
    if any( active.values() ):
        raise ValueError( "MIDI contains note presses without matching releases." );
    return make_score( path.stem, events, tempos, meters=meters, path=path, warnings=sorted( set( warnings ) ) );


def load_score( filename ):
    path = Path( filename );
    if path.stat().st_size > MAX_FILE:
        raise ValueError( "Score exceeds the 8 MB import limit." );
    data = path.read_bytes();
    suffix = path.suffix.lower();
    if suffix in ( ".mid", ".midi" ):
        return load_midi( data, path );
    if suffix in ( ".mxl", ".xml", ".musicxml" ):
        return load_xml( data, path );
    raise ValueError( "Choose MIDI or MusicXML; PDF is reference notation only." );


def write_midi( score, destination ):
    import mido;
    midi = mido.MidiFile( ticks_per_beat=960 );
    track = mido.MidiTrack();
    midi.tracks.append( track );
    events = [];
    for quarter, bpm in score.tempos:
        events.append( ( round( quarter * 960 ), 0, mido.MetaMessage( "set_tempo", tempo=mido.bpm2tempo( bpm ) ) ) );
    for quarter, signature in score.meters:
        numerator, denominator = map( int, signature.split( "/" ) );
        events.append( ( round( quarter * 960 ), 0, mido.MetaMessage( "time_signature", numerator=numerator, denominator=denominator ) ) );
    for note in score.notes:
        events.append( ( round( note.onset * 960 ), 2, mido.Message( "note_on", note=note.pitch, velocity=80 ) ) );
        events.append( ( round( ( note.onset + note.duration ) * 960 ), 1, mido.Message( "note_off", note=note.pitch, velocity=0 ) ) );
    previous = 0;
    for ticks, priority, message in sorted( events, key=lambda event: ( event[ 0 ], event[ 1 ] ) ):
        track.append( message.copy( time=ticks - previous ) );
        previous = ticks;
    midi.save( str( destination ) );
