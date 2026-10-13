"""Generate edition-matched MIDI from the bundled, validated physical-key score."""
import hashlib;
import json;
from pathlib import Path;
import sys;

ROOT = Path( __file__ ).resolve().parents[ 1 ];
sys.path.insert( 0, str( ROOT / "src" ) );
from piano.score import load_score, write_midi;


def main():
    source = ROOT / "assets/scores/clair-de-lune.mxl";
    destination = source.with_suffix( ".mid" );
    score = load_score( source );
    write_midi( score, destination );
    provenance = ROOT / "assets/provenance.json";
    data = json.loads( provenance.read_text( encoding="utf-8" ) );
    data[ "derived_midi" ] = { "path": "scores/clair-de-lune.mid", "generated_from": "scores/clair-de-lune.mxl", "generator": "tools/build_midi.py", "physical_attacks": len( score.notes ), "duration_seconds": score.length, "sha256": hashlib.sha256( destination.read_bytes() ).hexdigest(), "normalization": "Merge simultaneous unisons; repeated attacks of the same physical pitch require release/restrike; unmeasured grace notes remain PDF reference only." };
    provenance.write_text( json.dumps( data, indent=2 ) + "\n", encoding="utf-8" );
    print( f"Generated {destination.relative_to( ROOT )}: {len( score.notes )} attacks, {score.length:.3f}s; provenance updated." );


if __name__ == "__main__":
    main();
