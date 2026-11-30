"""Deterministic practice clock; physical holds never become pedal-sustained holds."""
from bisect import bisect_left;
from collections import defaultdict, deque;

DIFFICULTIES = {
    "Easy": "One correct chord note advances. Other notes remain guidance; duration does not block. Rewards ×1.",
    "Medium": "Play every chord note; rolling the chord is fine. Duration gives feedback, not a block. Rewards ×1.5.",
    "Hard": "Play every chord note and hold/release within 85–115% (80 ms short-note allowance). Failed attempts retry locally. Rewards ×2.",
};


class Session:
    def __init__( self, score ):
        self.score = score;
        grouped = defaultdict( list );
        for note in score.notes:
            grouped[ round( note.start, 7 ) ].append( note );
        self.starts = sorted( grouped );
        self.groups = [ grouped[ start ] for start in self.starts ];
        self.group_for = { note.id: index for index, group in enumerate( self.groups ) for note in group };
        self.mode, self.difficulty, self.speed, self.tolerance = "Wait", "Medium", 1.0, 0.25;
        self.loop_on_error, self.reverse_notes = False, 3;
        self.playing, self.last_wall, self.points = False, None, 0;
        self.streak, self.best_streak = 0, 0;
        self.awarded = set();
        self.loop_start, self.loop_end, self.loop_enabled = 0.0, score.length, False;
        self.feedback, self.popup, self.retry_serial = "Press Play or play any key to begin. A–G are debug input; Shift = sharp, Alt = flat.", "", 0;
        self.seek( -2.0 );

    def seek( self, position ):
        self.position = max( -2.0, min( self.score.length, position ) );
        self.index = bisect_left( self.starts, self.position - 1e-7 );
        self.matched, self.valid_holds, self.released = set(), set(), set();
        self.hold_start, self.attempts, self.physical = {}, defaultdict( deque ), defaultdict( int );
        self.completed = set( range( self.index ) );
        self.last_wall = None;

    def restart( self ):
        self.points, self.streak, self.best_streak = 0, 0, 0;
        self.awarded.clear();
        self.seek( -2.0 );
        self.feedback = "Ready. Press Play or play any key to begin.";

    def clear_input( self ):
        self.attempts.clear();
        self.physical.clear();
        self.hold_start.clear();
        self.matched = { identity for identity in self.matched if identity in self.released };
        if self.mode == "Wait" and self.playing:
            self.seek( max( 0.0, self.starts[ min( self.index, len( self.starts ) - 1 ) ] - 0.8 ) );

    @property
    def waiting( self ):
        return self.playing and self.mode == "Wait" and self.index < len( self.groups ) and self.position >= self.starts[ self.index ] - 1e-7 and not self.group_complete( self.index );

    @property
    def multiplier( self ):
        return min( 4, 1 + self.streak // 10 );

    def group_complete( self, index ):
        identities = { note.id for note in self.groups[ index ] };
        return bool( identities & self.matched ) if self.difficulty == "Easy" else identities <= self.matched;

    def award( self, key ):
        if key in self.awarded:
            return;
        self.awarded.add( key );
        value = round( 50 * { "Easy": 1, "Medium": 1.5, "Hard": 2 }[ self.difficulty ] * self.multiplier );
        self.points += value;
        self.popup = f"+{value}" if self.multiplier == 1 else f"+{value} ({self.multiplier}×)";

    def advance_groups( self ):
        while self.index < len( self.groups ) and self.position >= self.starts[ self.index ] - 1e-7:
            if self.mode == "Wait" and not self.group_complete( self.index ):
                break;
            if self.mode != "Wait" and not self.group_complete( self.index ) and self.position < self.starts[ self.index ] + self.tolerance:
                break;
            if self.mode != "Wait" and not self.group_complete( self.index ):
                self.streak = 0;
            self.completed.add( self.index );
            self.index += 1;

    def tick( self, now ):
        if self.last_wall is None:
            self.last_wall = now;
            return;
        elapsed = max( 0, now - self.last_wall );
        self.last_wall = now;
        if not self.playing:
            return;
        self.advance_groups();
        target = self.position + elapsed * self.speed;
        if self.mode == "Wait" and self.index < len( self.starts ):
            target = min( target, self.starts[ self.index ] );
        self.position = target;
        self.advance_groups();
        if self.difficulty == "Hard":
            for identity in tuple( self.hold_start ):
                note = self.score.notes[ identity ];
                expected = note.end - note.start;
                actual = self.position - self.hold_start[ identity ];
                if actual > expected * 1.15 + self.speed * 0.08:
                    self.failed_hold( identity, "Held too long" );
                    break;
        if self.loop_enabled and self.position >= self.loop_end:
            self.seek( self.loop_start );
            self.retry_serial += 1;
            self.feedback = "Passage loop restarted.";
        elif self.position >= self.score.length and not ( self.difficulty == "Hard" and self.hold_start ):
            self.position = self.score.length;
            self.playing = False;
            self.feedback = f"Finished. {self.points} points. Best streak: {self.best_streak}. Restart to practise again.";
        elif self.waiting:
            self.feedback = "Waiting for " + " + ".join( dict.fromkeys( note.label for note in self.groups[ self.index ] if note.id not in self.matched ) );

    def note_on( self, pitch, channel=0 ):
        self.physical[ ( channel, pitch ) ] += 1;
        started = False;
        if not self.playing and self.index < len( self.groups ):
            self.playing = True;
            started = True;
            self.feedback = "Playing — follow the highlighted keys.";
        identities = [];
        if self.playing and self.index < len( self.groups ):
            group_index = self.index;
            if self.mode != "Wait":
                candidates = [ index for index in range( self.index, len( self.groups ) ) if abs( self.starts[ index ] - self.position ) <= self.tolerance and any( note.pitch == pitch and note.id not in self.matched for note in self.groups[ index ] ) ];
                if candidates:
                    group_index = min( candidates, key=lambda index: abs( self.starts[ index ] - self.position ) );
            group = self.groups[ group_index ];
            if abs( self.position - self.starts[ group_index ] ) <= self.tolerance or self.waiting:
                identities = [ note.id for note in group if note.pitch == pitch and note.id not in self.matched ];
        self.attempts[ ( channel, pitch ) ].append( identities );
        for identity in identities:
            self.matched.add( identity );
            self.hold_start[ identity ] = max( self.position, self.score.notes[ identity ].start );
        if identities:
            previous = self.streak;
            self.streak += len( identities );
            self.best_streak = max( self.best_streak, self.streak );
            group_index = self.group_for[ identities[ 0 ] ];
            if all( note.id in self.matched for note in self.groups[ group_index ] ):
                self.award( ( "chord", group_index ) );
                self.feedback = "Chord correct. Hold, then release along the bars.";
            if ( previous < 10 <= self.streak ) or ( previous < 20 <= self.streak ) or ( previous < 30 <= self.streak ) or ( self.streak >= 50 and self.streak // 50 > previous // 50 ):
                self.popup = f"{self.streak} note streak! {self.multiplier}×";
            self.advance_groups();
        elif self.playing and not started:
            self.feedback = "That key is not required yet. Follow the highlighted target keys.";
            if self.wrong_pitch( pitch ):
                self.streak = 0;
                if self.loop_on_error:
                    self.rewind_on_error();
        return bool( identities );

    def wrong_pitch( self, pitch ):
        """A pitch absent from the current step (and, in Continuous mode, nearby steps); early correct keys are not errors."""
        if self.index >= len( self.groups ):
            return False;
        horizon = max( self.position, self.starts[ self.index ] ) + self.tolerance;
        nearby = range( self.index, len( self.groups ) ) if self.mode != "Wait" else ( self.index, );
        return all( note.pitch != pitch for index in nearby if self.starts[ index ] <= horizon or index == self.index for note in self.groups[ index ] );

    def rewind_on_error( self ):
        """Back up the configured number of steps (a note or chord each); repeats on every further error."""
        target = max( 0, self.index - self.reverse_notes );
        self.seek( self.starts[ target ] - 0.8 );
        self.index, self.completed = target, set( range( target ) );
        self.retry_serial += 1;
        steps = self.reverse_notes if target else "to the first";
        self.feedback = f"Wrong key — backed up {steps} notes. Play the highlighted keys again.";

    def note_off( self, pitch, channel=0 ):
        key = ( channel, pitch );
        if self.physical.get( key ):
            self.physical[ key ] -= 1;
            if not self.physical[ key ]:
                del self.physical[ key ];
        identities = self.attempts[ key ].popleft() if self.attempts.get( key ) else [];
        for identity in identities:
            if identity not in self.hold_start:
                continue;
            note = self.score.notes[ identity ];
            actual = max( 0.0, self.position - self.hold_start.pop( identity ) );
            expected = note.end - note.start;
            allowance = self.speed * 0.08;
            correct = expected * 0.85 - allowance - 1e-7 <= actual <= expected * 1.15 + allowance + 1e-7;
            self.released.add( identity );
            if correct:
                self.valid_holds.add( identity );
                group_index = self.group_for[ identity ];
                if all( item.id in self.valid_holds for item in self.groups[ group_index ] ):
                    self.award( ( "hold", group_index ) );
                self.feedback = "Good hold and release.";
            elif self.difficulty == "Hard":
                self.failed_hold( identity, "Released too early" if actual < expected else "Held too long" );
                break;
            else:
                self.feedback = f"Hold feedback: {actual / expected:.0%} of target; keep practising.";

    def failed_hold( self, identity, reason ):
        self.streak = 0;
        if self.mode != "Wait":
            self.feedback = reason + "; continuous mode keeps moving.";
            self.hold_start.pop( identity, None );
            return;
        note = self.score.notes[ identity ];
        active = [ self.score.notes[ item ] for item in self.hold_start if self.score.notes[ item ].start <= note.start and self.score.notes[ item ].end > note.start ];
        checkpoint = min( [ note.start ] + [ item.start for item in active ] );
        self.seek( checkpoint - 0.8 );
        self.retry_serial += 1;
        self.feedback = reason + ". Release keys, then retry the highlighted passage.";

    def debug_pitch( self, letter, accidental=0 ):
        group = self.groups[ min( self.index, len( self.groups ) - 1 ) ];
        candidates = [ note for note in group if note.label.startswith( letter.upper() ) and note.id not in self.matched ];
        if candidates and accidental == 0:
            return candidates[ 0 ].pitch;
        natural = { "C": 60, "D": 62, "E": 64, "F": 65, "G": 67, "A": 69, "B": 71 }[ letter.upper() ];
        if candidates:
            natural = ( candidates[ 0 ].pitch // 12 ) * 12 + ( natural % 12 );
        return max( 21, min( 108, natural + accidental ) );
