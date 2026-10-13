"""Shared 88-key geometry; coordinates in white-key widths."""
BLACK = { 1, 3, 6, 8, 10 };


def keyboard_geometry():
    keys, white = [], 0;
    for pitch in range( 21, 109 ):
        black = pitch % 12 in BLACK;
        x, width = ( white - 0.31, 0.62 ) if black else ( white, 1.0 );
        keys.append( { "pitch": pitch, "black": black, "x": x, "width": width, "label": ( "C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B" )[ pitch % 12 ] + str( pitch // 12 - 1 ) } );
        if not black:
            white += 1;
    return keys;
