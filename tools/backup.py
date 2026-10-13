"""Dated source/config backups; keep 50 small or 25 large copies per source."""
from datetime import datetime, timezone;
from pathlib import Path;
import shutil;

ROOT = Path( __file__ ).resolve().parents[ 1 ];


def main():
    stamp = datetime.now( timezone.utc ).strftime( "%Y%m%dT%H%M%S%fZ" );
    sources = [ ROOT / "ARCHITECTURE.md", ROOT / "requirements.txt", ROOT / ".gitignore" ];
    for folder in ( "src", "tools", "tests" ):
        sources.extend( path for path in ( ROOT / folder ).rglob( "*" ) if path.is_file() and "__pycache__" not in path.parts and path.suffix in ( ".py", ".qml" ) );
    for source in sources:
        relative = source.relative_to( ROOT );
        folder = ROOT / "backup" / relative.parent;
        folder.mkdir( parents=True, exist_ok=True );
        destination = folder / f"{source.stem}.{stamp}{source.suffix}";
        shutil.copy2( source, destination );
        copies = sorted( folder.glob( f"{source.stem}.????????T*Z{source.suffix}" ) );
        limit = 25 if source.stat().st_size > 150_000 else 50;
        for old in copies[ :-limit ]:
            old.unlink();
        print( f"Backup: {destination.relative_to( ROOT )}" );


if __name__ == "__main__":
    main();
