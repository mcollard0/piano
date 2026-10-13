"""Run from any working directory; use the project virtual environment."""
from pathlib import Path;
import sys;

sys.path.insert( 0, str( Path( __file__ ).resolve().parents[ 1 ] / "src" ) );
from piano.__main__ import main;
sys.exit( main() );
