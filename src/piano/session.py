"""Deterministic practice clock; physical holds never become pedal-sustained holds."""
from bisect import bisect_left;
from collections import defaultdict, deque;

DIFFICULTIES = {
    "Easy": "One correct chord note advances. Pedal-sustained holds are trimmed to fit your hands; duration does not block. Rewards ×1.",
    "Medium": "Play every chord note; rolling is fine. Pedal-sustained holds are trimmed to fit your hands (up to max active fingers). Rewards ×1.5.",
    "Hard": "Full original holds (use sustain pedal for wide bass leaps) within 85–115%. Failed holds retry locally. Rewards ×2.",
};


class Session:
    def __init__( self, score ):
        self.score = score;
        staves = { part for note in score.notes for part in note.staff.split( "," ) if part };
        has_two = "0" in staves and "1" in staves;
        self.note_hands = { note.id: ( "L" if "1" in note.staff.split( "," ) and "0" not in note.staff.split( "," ) else "R" ) if has_two else ( "R" if note.pitch >= 60 else "L" ) for note in score.notes };
        self.mode, self.difficulty, self.speed, self.tolerance = "Wait", "Medium", 1.0, 0.25;
        self.hands, self.melody_only, self.max_fingers = "Both", False, 10;
        self.sustain_down, self.sustained_holds = False, set();
        self.effective_ends = {};
        self.rebuild_groups();
        self.loop_on_error, self.reverse_notes = False, 3;
        self.repeat_mistakes, self.repeat_measures, self.speed_ladder = False, 2, True;
        self.mistake_tolerance, self.error_count = 2, 0;
        self.playing, self.last_wall, self.points = False, None, 0;
        self.streak, self.best_streak = 0, 0;
        self.hits, self.mistakes, self.missed = 0, 0, 0;
        self.hit_serial, self.miss_serial, self.streak_lost_serial = 0, 0, 0;
        self.learning_loop, self.pass_hits, self.pass_errors, self.speed_changed = None, 0, 0, False;
        self.awarded = set();
        self.loop_start, self.loop_end, self.loop_enabled = 0.0, score.length, False;
        self.feedback, self.popup, self.retry_serial, self.rewind_from = "Press Play or play any key to begin. A–G are debug input; Shift = sharp, Alt = flat.", "", 0, 0.0;
        self.seek( -2.0 );

    def _simplify_group( self, group ):
        rh = sorted( ( item for item in group if self.note_hands[ item.id ] == "R" ), key=lambda item: item.pitch, reverse=True );
        lh = sorted( ( item for item in group if self.note_hands[ item.id ] == "L" ), key=lambda item: item.pitch );
        kept = [];
        if rh:
            kept.append( rh[ 0 ] );
            for item in rh[ 1: ]:
                if rh[ 0 ].pitch - item.pitch <= 9:
                    kept.append( item );
                    break;
        if lh:
            kept.append( lh[ 0 ] );
            if not rh:
                for item in lh[ 1: ]:
                    if item.pitch - lh[ 0 ].pitch <= 9:
                        kept.append( item );
                        break;
        return sorted( kept, key=lambda item: item.pitch );

    def rebuild_groups( self ):
        grouped = defaultdict( list );
        for note in self.score.notes:
            hand = self.note_hands[ note.id ];
            if self.hands == "Right" and hand != "R":
                continue;
            if self.hands == "Left" and hand != "L":
                continue;
            grouped[ round( note.start, 7 ) ].append( note );
        self.starts = sorted( grouped );
        if self.melody_only:
            self.groups = [ self._simplify_group( grouped[ start ] ) for start in self.starts ];
        else:
            self.groups = [ grouped[ start ] for start in self.starts ];
        self.group_for = { note.id: index for index, group in enumerate( self.groups ) for note in group };
        self.active_ids = set( self.group_for );
        self.hand_ids = { note.id for note in self.score.notes if self.hands == "Both" or ( self.hands == "Right" and self.note_hands[ note.id ] == "R" ) or ( self.hands == "Left" and self.note_hands[ note.id ] == "L" ) };
        self.compute_effective_ends();

    def compute_effective_ends( self ):
        ends = { note.id: note.end for note in self.score.notes };
        if self.difficulty == "Hard":
            self.effective_ends = ends;
            return;
        active = [];
        for start, group in zip( self.starts, self.groups ):
            active = [ note for note in active if ends[ note.id ] > start + 1e-6 ];
            for hand in ( "L", "R" ):
                new_hand = [ note for note in group if self.note_hands[ note.id ] == hand ];
                if not new_hand:
                    continue;
                old_hand = sorted( ( note for note in active if self.note_hands[ note.id ] == hand ), key=lambda note: note.start );
                while old_hand:
                    combined = old_hand + new_hand;
                    span = max( note.pitch for note in combined ) - min( note.pitch for note in combined );
                    if span > 12 or len( combined ) > 5:
                        drop = old_hand.pop( 0 );
                        ends[ drop.id ] = max( drop.start + 0.08, start );
                        active.remove( drop );
                    else:
                        break;
            while len( active ) + len( group ) > self.max_fingers and active:
                active.sort( key=lambda note: note.start );
                drop = active.pop( 0 );
                ends[ drop.id ] = max( drop.start + 0.08, start );
            active.extend( group );
        self.effective_ends = ends;

    def seek( self, position ):
        self.position = max( -2.0, min( self.score.length, position ) );
        self.index = bisect_left( self.starts, self.position - 1e-7 );
        self.matched, self.valid_holds, self.released = set(), set(), set();
        self.sustained_holds.clear();
        self.hold_start, self.attempts, self.physical = {}, defaultdict( deque ), defaultdict( int );
        self.completed = set( range( self.index ) );
        self.last_wall = None;

    def restart( self ):
        self.points, self.streak, self.best_streak = 0, 0, 0;
        self.hits, self.mistakes, self.missed, self.error_count = 0, 0, 0, 0;
        self.learning_loop, self.pass_hits, self.pass_errors = None, 0, 0;
        self.sustain_down = False;
        self.sustained_holds.clear();
        self.awarded.clear();
        self.seek( -2.0 );
        self.feedback = "Ready. Press Play or play any key to begin.";

    def clear_input( self ):
        self.attempts.clear();
        self.physical.clear();
        self.hold_start.clear();
        self.sustained_holds.clear();
        self.sustain_down = False;
        self.matched = { identity for identity in self.matched if identity in self.released };
        if self.mode == "Wait" and self.playing and self.starts:
            self.seek( max( 0.0, self.starts[ min( self.index, len( self.starts ) - 1 ) ] - 0.8 ) );

    @property
    def waiting( self ):
        return self.playing and self.mode == "Wait" and self.index < len( self.groups ) and self.position >= self.starts[ self.index ] - 1e-7 and not self.group_complete( self.index );

    @property
    def multiplier( self ):
        return min( 4, 1 + self.streak // 10 );

    @property
    def accuracy( self ):
        total = self.hits + self.mistakes + self.missed;
        return round( 100 * self.hits / total ) if total else 100;

    def measure_index( self, position ):
        measures = self.score.measures;
        if not measures:
            return 0;
        for index, ( start, end ) in enumerate( measures ):
            if position < end - 1e-7:
                return index;
        return len( measures ) - 1;

    def record_error( self, missed=False ):
        if missed:
            self.missed += 1;
        else:
            self.mistakes += 1;
        self.miss_serial += 1;
        if self.streak > 0:
            self.streak_lost_serial += 1;
        self.streak = 0;
        self.error_count += 1;
        if self.learning_loop is not None or self.loop_enabled:
            self.pass_errors += 1;
        count = self.pass_errors if self.learning_loop is not None else self.error_count;
        exceeded = count > self.mistake_tolerance;
        if not exceeded and ( self.repeat_mistakes or self.loop_on_error ):
            self.feedback = f"Mistake {count}/{self.mistake_tolerance} tolerated — keep going.";
        return exceeded;

    def start_learning_loop( self ):
        measures = self.score.measures;
        if not measures:
            return;
        anchor = self.starts[ min( self.index, len( self.starts ) - 1 ) ] if self.starts else max( 0.0, self.position );
        current = self.measure_index( anchor );
        if self.learning_loop is not None:
            start_m, end_m, start_sec, end_sec = self.learning_loop;
            if current > end_m:
                end_m, end_sec = current, measures[ current ][ 1 ];
                self.learning_loop = ( start_m, end_m, start_sec, end_sec );
        else:
            start_m = max( 0, current - self.repeat_measures + 1 );
            end_m = current;
            start_sec, end_sec = measures[ start_m ][ 0 ], measures[ end_m ][ 1 ];
            self.learning_loop = ( start_m, end_m, start_sec, end_sec );
        self.pass_hits, self.pass_errors, self.error_count = 0, 0, 0;
        self.rewind_from = self.position;
        self.seek( start_sec - 0.8 );
        self.index = bisect_left( self.starts, start_sec - 1e-7 );
        self.completed = set( range( self.index ) );
        self.retry_serial += 1;
        span = f"m. {start_m + 1}" if start_m == end_m else f"m. {start_m + 1}–{end_m + 1}";
        self.feedback = f"Mistake loop {span} — play cleanly to advance.";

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
                if self.record_error( missed=True ) and self.repeat_mistakes:
                    self.start_learning_loop();
                    return;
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
        if self.learning_loop is not None:
            start_m, end_m, start_sec, end_sec = self.learning_loop;
            if self.position >= end_sec - 1e-7 or self.position >= self.score.length - 1e-7:
                clean = self.pass_errors <= self.mistake_tolerance;
                span = f"m. {start_m + 1}" if start_m == end_m else f"m. {start_m + 1}–{end_m + 1}";
                self.pass_hits, self.pass_errors, self.error_count = 0, 0, 0;
                if clean and self.speed_ladder and self.speed < 1.0 - 1e-6:
                    self.speed = min( 1.0, round( self.speed + 0.1, 2 ) );
                    self.speed_changed = True;
                    self.popup = f"Clean pass! Speed → {round( self.speed * 100 )}%";
                    self.feedback = f"Clean pass on {span}! Speed bumped to {round( self.speed * 100 )}%.";
                    self.rewind_from = self.position;
                    self.seek( start_sec - 0.8 );
                    self.index = bisect_left( self.starts, start_sec - 1e-7 );
                    self.completed = set( range( self.index ) );
                    self.retry_serial += 1;
                elif clean:
                    self.learning_loop = None;
                    self.popup = "Section mastered!";
                    self.feedback = f"Mastered {span}! Continuing…";
                else:
                    self.rewind_from = self.position;
                    self.seek( start_sec - 0.8 );
                    self.index = bisect_left( self.starts, start_sec - 1e-7 );
                    self.completed = set( range( self.index ) );
                    self.retry_serial += 1;
                    self.feedback = f"Repeating {span} — aim for a clean pass.";
        elif self.loop_enabled and self.position >= self.loop_end:
            total = self.pass_hits + self.pass_errors;
            clean = total > 0 and self.pass_hits / total >= 0.9;
            self.pass_hits, self.pass_errors = 0, 0;
            if clean and self.speed_ladder and self.speed < 1.0 - 1e-6:
                self.speed = min( 1.0, round( self.speed + 0.1, 2 ) );
                self.speed_changed = True;
                self.popup = f"Clean pass! Speed → {round( self.speed * 100 )}%";
                self.feedback = f"Passage loop clean! Speed → {round( self.speed * 100 )}%.";
            else:
                self.feedback = "Passage loop restarted.";
            self.rewind_from = self.position;
            self.seek( self.loop_start );
            self.retry_serial += 1;
        elif self.position >= self.score.length and not ( self.difficulty == "Hard" and self.hold_start ):
            self.position = self.score.length;
            self.playing = False;
            self.feedback = f"Finished. {self.points} points · {self.accuracy}% accuracy · Best streak: {self.best_streak}. Restart to practise again.";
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
            self.hits += len( identities );
            self.hit_serial += 1;
            if self.learning_loop is not None or self.loop_enabled:
                self.pass_hits += len( identities );
            self.streak += len( identities );
            self.best_streak = max( self.best_streak, self.streak );
            if self.streak % 10 == 0:
                self.error_count = 0;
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
                if self.record_error():
                    if self.repeat_mistakes:
                        self.start_learning_loop();
                    elif self.loop_on_error:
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
        self.error_count = 0;
        self.rewind_from = self.position;
        target = max( 0, self.index - self.reverse_notes );
        self.seek( self.starts[ target ] - 0.8 );
        self.index, self.completed = target, set( range( target ) );
        self.retry_serial += 1;
        steps = self.reverse_notes if target else "to the first";
        self.feedback = f"Wrong key — backed up {steps} notes. Play the highlighted keys again.";

    def _finish_hold( self, identity ):
        if identity not in self.hold_start:
            return True;
        note = self.score.notes[ identity ];
        actual = max( 0.0, self.position - self.hold_start.pop( identity ) );
        end_time = note.end if self.difficulty == "Hard" else self.effective_ends.get( identity, note.end );
        expected = max( 0.05, end_time - note.start );
        allowance = self.speed * 0.08;
        correct = expected * 0.85 - allowance - 1e-7 <= actual <= expected * 1.15 + allowance + 1e-7;
        self.released.add( identity );
        if correct:
            self.valid_holds.add( identity );
            group_index = self.group_for.get( identity );
            if group_index is not None and all( item.id in self.valid_holds for item in self.groups[ group_index ] ):
                self.award( ( "hold", group_index ) );
            self.feedback = "Good hold and release.";
            return True;
        elif self.difficulty == "Hard":
            self.failed_hold( identity, "Released too early" if actual < expected else "Held too long" );
            return False;
        else:
            self.feedback = f"Hold feedback: {actual / expected:.0%} of target; keep practising.";
            return True;

    def control_change( self, control, value, channel=0 ):
        if control != 64:
            return;
        down = value >= 64;
        if down == self.sustain_down:
            return;
        self.sustain_down = down;
        if not down:
            pending = tuple( self.sustained_holds );
            self.sustained_holds.clear();
            for identity in pending:
                if not self._finish_hold( identity ):
                    break;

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
            if self.sustain_down:
                self.sustained_holds.add( identity );
                continue;
            if not self._finish_hold( identity ):
                break;

    def failed_hold( self, identity, reason ):
        if self.record_error() and self.repeat_mistakes:
            self.start_learning_loop();
            return;
        if self.mode != "Wait":
            self.feedback = reason + "; continuous mode keeps moving.";
            self.hold_start.pop( identity, None );
            return;
        note = self.score.notes[ identity ];
        active = [ self.score.notes[ item ] for item in self.hold_start if self.score.notes[ item ].start <= note.start and self.score.notes[ item ].end > note.start ];
        checkpoint = min( [ note.start ] + [ item.start for item in active ] );
        self.rewind_from = self.position;
        self.seek( checkpoint - 0.8 );
        self.retry_serial += 1;
        self.feedback = reason + ". Release keys, then retry the highlighted passage.";

    def debug_pitch( self, letter, accidental=0 ):
        if not self.groups:
            return 60;
        group = self.groups[ min( self.index, len( self.groups ) - 1 ) ];
        candidates = [ note for note in group if note.label.startswith( letter.upper() ) and note.id not in self.matched ];
        if candidates and accidental == 0:
            return candidates[ 0 ].pitch;
        natural = { "C": 60, "D": 62, "E": 64, "F": 65, "G": 67, "A": 69, "B": 71 }[ letter.upper() ];
        if candidates:
            natural = ( candidates[ 0 ].pitch // 12 ) * 12 + ( natural % 12 );
        return max( 21, min( 108, natural + accidental ) );
