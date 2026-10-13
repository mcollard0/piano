"""Download the explicitly selected score edition and licensed piano soundfont."""
from datetime import datetime, timezone;
import hashlib;
import json;
from pathlib import Path;
import urllib.request;

ROOT = Path( __file__ ).resolve().parents[ 1 ];
FILES = {
    "scores/clair-de-lune.mxl": "https://noctavepiano.com/partitions/debussy-clair-de-lune/debussy-clair-de-lune.mxl",
    "scores/clair-de-lune.pdf": "https://noctavepiano.com/partitions/debussy-clair-de-lune/debussy-clair-de-lune.pdf",
    "audio/GeneralUser-GS.sf2": "https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/GeneralUser-GS.sf2",
    "audio/LICENSE.txt": "https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/documentation/LICENSE.txt",
};


def main():
    records = [];
    for name, url in FILES.items():
        destination = ROOT / "assets" / name;
        destination.parent.mkdir( parents=True, exist_ok=True );
        if destination.exists():
            data = destination.read_bytes();
            print( f"Keeping existing asset: {name}" );
        else:
            print( f"Downloading {name} from {url}", flush=True );
            request = urllib.request.Request( url, headers={ "User-Agent": "PianoTutor-local-setup/0.1" } );
            with urllib.request.urlopen( request, timeout=60 ) as response:
                data = response.read( 50_000_001 );
            if len( data ) > 50_000_000:
                raise ValueError( f"Asset too large: {name}" );
            if name.endswith( ".sf2" ) and ( data[ :4 ] != b"RIFF" or data[ 8:12 ] != b"sfbk" ):
                raise ValueError( "Downloaded soundfont is not an SF2 file" );
            if name.endswith( ".pdf" ) and not data.startswith( b"%PDF" ):
                raise ValueError( "Downloaded score is not a PDF" );
            if name.endswith( ".mxl" ) and not data.startswith( b"PK" ):
                raise ValueError( "Downloaded score is not compressed MusicXML" );
            destination.write_bytes( data );
        records.append( { "path": name, "source": url, "bytes": len( data ), "sha256": hashlib.sha256( data ).hexdigest() } );
        print( f"Ready: {name}, {len( data )} bytes" );
    metadata = {
        "retrieved_utc": datetime.now( timezone.utc ).isoformat(),
        "score": { "title": "Clair de lune", "composer": "Claude Debussy", "license": "CC0-1.0", "license_url": "https://creativecommons.org/publicdomain/zero/1.0/", "edition": "Noctave adaptation of Keith OHara's public-domain Mutopia / E. Fromont (1905) edition", "adaptation_notice": "Publisher documents adapted notes; this is not an unchanged original edition.", "source_page": "https://noctavepiano.com/en/sheet-music/debussy-clair-de-lune/" },
        "soundfont": { "name": "GeneralUser GS", "author": "S. Christian Collins", "license": "See audio/LICENSE.txt including its sample-provenance caveat" },
        "files": records,
    };
    ( ROOT / "assets" / "provenance.json" ).write_text( json.dumps( metadata, indent=2 ) + "\n", encoding="utf-8" );


if __name__ == "__main__":
    main();
