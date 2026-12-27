import { Midi } from '@tonejs/midi';

/** Exact 20 diatonic steel blades of the Muro Box N20 (C Major, C3 to A5). */
export const N20_NOTES: readonly number[] = [
  48, 50, 52, 53, 55, 57, 59, // C3..B3
  60, 62, 64, 65, 67, 69, 71, // C4..B4
  72, 74, 76, 77, 79, 81,     // C5..A5
];

export const N20_NOTE_SET = new Set<number>(N20_NOTES);

/**
 * Ergonomic 3-row QWERTY keyboard mapping aligned vertically by octave:
 *  - Bottom row (Z..M): Octave 3 (C3..B3)
 *  - Home row   (A..J): Octave 4 (C4..B4)
 *  - Top row    (Q..Y): Octave 5 (C5..A5)
 */
export const N20_KEYBOARD_KEYS: readonly string[] = [
  'z', 'x', 'c', 'v', 'b', 'n', 'm', // C3..B3
  'a', 's', 'd', 'f', 'g', 'h', 'j', // C4..B4
  'q', 'w', 'e', 'r', 't', 'y',      // C5..A5
];

export const N20_KEY_TO_MIDI: Readonly<Record<string, number>> = Object.fromEntries(
  N20_KEYBOARD_KEYS.map((key, idx) => [key, N20_NOTES[idx]])
);

export const N20_MIDI_TO_KEY: Readonly<Record<number, string>> = Object.fromEntries(
  N20_NOTES.map((midi, idx) => [midi, N20_KEYBOARD_KEYS[idx].toUpperCase()])
);
export const MIN_N20_NOTE = 48; // C3
export const MAX_N20_NOTE = 81; // A5
export const MIN_SAME_TINE_GAP_MS = 180;
export const MAX_N20_POLYPHONY = 6;
export const CONCURRENT_WINDOW_MS = 20;

const NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];

export interface NoteEvent {
  note: number;
  startMs: number;
  durationMs: number;
  velocity: number; // 1..127
}

export interface SongData {
  id: string;
  title: string;
  bpm: number;
  durationMs: number;
  events: NoteEvent[];
  source: 'demo' | 'uploaded' | 'duet-pack';
  duet?: boolean;
  offsetMs?: number;
}

export interface BrowserValidationReport {
  isValid: boolean;
  totalNotes: number;
  validN20Notes: number;
  outOfRangeCount: number;
  nonDiatonicCount: number;
  sameTineCollisions: number;
  polyphonyViolations: number;
  maxPolyphony: number;
  minSameGapMs: number | null;
}

export function midiToName(midi: number): string {
  const octave = Math.floor(midi / 12) - 1;
  return `${NOTE_NAMES[midi % 12]}${octave}`;
}

export function midiToFreq(midi: number): number {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

export function isN20Note(midi: number): boolean {
  return N20_NOTE_SET.has(midi);
}

export function validateNoteEvents(events: NoteEvent[]): BrowserValidationReport {
  const sorted = [...events].sort((a, b) => a.startMs - b.startMs || a.note - b.note);
  let validN20Notes = 0;
  let outOfRangeCount = 0;
  let nonDiatonicCount = 0;
  let sameTineCollisions = 0;
  let polyphonyViolations = 0;
  let maxPolyphony = 0;
  let minSameGapMs: number | null = null;

  const lastOnset = new Map<number, number>();

  for (const ev of sorted) {
    if (ev.note < MIN_N20_NOTE || ev.note > MAX_N20_NOTE) {
      outOfRangeCount++;
    } else if (!N20_NOTE_SET.has(ev.note)) {
      nonDiatonicCount++;
    } else {
      validN20Notes++;
    }

    const prev = lastOnset.get(ev.note);
    if (prev !== undefined) {
      const gap = ev.startMs - prev;
      if (minSameGapMs === null || gap < minSameGapMs) minSameGapMs = gap;
      if (gap < MIN_SAME_TINE_GAP_MS) sameTineCollisions++;
    }
    lastOnset.set(ev.note, ev.startMs);
  }

  let left = 0;
  let lastWindowEnd = -1;
  for (let right = 0; right < sorted.length; right++) {
    while (sorted[right].startMs - sorted[left].startMs > CONCURRENT_WINDOW_MS) {
      left++;
    }
    const count = right - left + 1;
    if (count > maxPolyphony) maxPolyphony = count;
    if (count > MAX_N20_POLYPHONY && sorted[left].startMs > lastWindowEnd) {
      polyphonyViolations++;
      lastWindowEnd = sorted[right].startMs;
    }
  }

  const isValid =
    outOfRangeCount === 0 &&
    nonDiatonicCount === 0 &&
    sameTineCollisions === 0 &&
    polyphonyViolations === 0;

  return {
    isValid,
    totalNotes: sorted.length,
    validN20Notes,
    outOfRangeCount,
    nonDiatonicCount,
    sameTineCollisions,
    polyphonyViolations,
    maxPolyphony,
    minSameGapMs: minSameGapMs !== null ? Math.round(minSameGapMs) : null,
  };
}

/** In-browser quick N20 adaptation (transpose -> clamp -> snap -> filter collisions). */
export function adaptEventsForN20(events: NoteEvent[]): { events: NoteEvent[]; shift: number } {
  if (events.length === 0) return { events: [], shift: 0 };

  const cMajorPC = new Set([0, 2, 4, 5, 7, 9, 11]);
  let bestShift = 0;
  let bestScore = -1;

  for (let shift = -6; shift <= 5; shift++) {
    let score = 0;
    for (const ev of events) {
      const n = ev.note + shift;
      if (cMajorPC.has(((n % 12) + 12) % 12)) score += 1;
    }
    score -= Math.abs(shift) * 0.001;
    if (score > bestScore) {
      bestScore = score;
      bestShift = shift;
    }
  }

  const mapped: NoteEvent[] = events
    .map((ev) => {
      let n = ev.note + bestShift;
      while (n < MIN_N20_NOTE) n += 12;
      while (n > MAX_N20_NOTE) n -= 12;
      n = Math.max(MIN_N20_NOTE, Math.min(MAX_N20_NOTE, n));
      if (!N20_NOTE_SET.has(n)) {
        // Snap to nearest N20 diatonic tine
        let closest = N20_NOTES[0];
        let minDist = 999;
        for (const cand of N20_NOTES) {
          const d = Math.abs(cand - n);
          if (d < minDist) {
            minDist = d;
            closest = cand;
          }
        }
        n = closest;
      }
      return {
        ...ev,
        note: n,
        durationMs: Math.min(40, Math.max(20, ev.durationMs)),
      };
    })
    .sort((a, b) => a.startMs - b.startMs || b.velocity - a.velocity || b.note - a.note);

  // Filter same-tine collisions
  const lastOnset = new Map<number, number>();
  const filtered: NoteEvent[] = [];
  for (const ev of mapped) {
    const prev = lastOnset.get(ev.note);
    if (prev !== undefined && ev.startMs - prev < MIN_SAME_TINE_GAP_MS) continue;
    lastOnset.set(ev.note, ev.startMs);
    filtered.push(ev);
  }

  return { events: filtered, shift: bestShift };
}

export async function parseMidiFile(file: File): Promise<SongData> {
  const buf = await file.arrayBuffer();
  const midi = new Midi(buf);
  const bpm = midi.header.tempos.length > 0 ? Math.round(midi.header.tempos[0].bpm) : 100;
  const events: NoteEvent[] = [];

  for (const track of midi.tracks) {
    for (const note of track.notes) {
      events.push({
        note: note.midi,
        startMs: note.time * 1000,
        durationMs: Math.max(20, note.duration * 1000),
        velocity: Math.max(1, Math.min(127, Math.round(note.velocity * 127))),
      });
    }
  }
  events.sort((a, b) => a.startMs - b.startMs || a.note - b.note);
  const durationMs =
    events.length > 0
      ? Math.max(...events.map((e) => e.startMs + e.durationMs)) + 500
      : 0;

  return {
    id: `local-${Date.now()}`,
    title: file.name.replace(/\.(mid|midi)$/i, ''),
    bpm,
    durationMs,
    events,
    source: 'uploaded',
  };
}

/** Built-in N20-compliant demo tracks for immediate testing on BLE or Simulator. */
export function getDemoSongs(): SongData[] {
  const beatMs = (bpm: number) => 60000 / bpm;

  // 1. Twinkle Twinkle (100 BPM)
  const b1 = beatMs(100);
  const twinklePairs: [number, number, number][] = [
    [0, 60, 96], [0, 48, 70], [1, 60, 92], [2, 67, 98], [2, 52, 70], [3, 67, 94],
    [4, 69, 100], [4, 53, 72], [5, 69, 94], [6, 67, 98], [6, 52, 72],
    [8, 65, 96], [8, 53, 70], [9, 65, 90], [10, 64, 96], [10, 48, 70], [11, 64, 90],
    [12, 62, 96], [12, 55, 72], [13, 62, 90], [14, 60, 102], [14, 48, 76],
  ];
  const twinkleEvents: NoteEvent[] = twinklePairs.map(([beat, note, vel]) => ({
    note,
    startMs: beat * b1,
    durationMs: 40,
    velocity: vel,
  }));

  // 2. Clair de Lune - N20 C Major Arpeggio Excerpt (84 BPM)
  const b2 = beatMs(84);
  const clairNotes: [number, number, number][] = [
    [0, 52, 72], [0.5, 60, 82], [1, 64, 88], [1.5, 67, 95], [2.5, 64, 86], [3, 60, 80],
    [4, 53, 74], [4.5, 60, 84], [5, 65, 90], [5.5, 69, 98], [6.5, 65, 86], [7, 60, 80],
    [8, 55, 74], [8.5, 62, 84], [9, 67, 92], [9.5, 71, 98], [10.5, 67, 88], [11, 62, 80],
    [12, 48, 78], [12.5, 55, 84], [13, 60, 90], [13.5, 64, 95], [14, 67, 98], [14.5, 72, 104],
  ];
  const clairEvents: NoteEvent[] = clairNotes.map(([beat, note, vel]) => ({
    note,
    startMs: beat * b2,
    durationMs: 40,
    velocity: vel,
  }));

  // 3. 20-Tine Hardware Sweep Test (C3 -> A5 -> C3)
  const sweepEvents: NoteEvent[] = [
    ...N20_NOTES.map((note, idx) => ({
      note,
      startMs: idx * 240,
      durationMs: 40,
      velocity: 92,
    })),
    ...[...N20_NOTES].reverse().slice(1).map((note, idx) => ({
      note,
      startMs: (N20_NOTES.length + idx) * 240,
      durationMs: 40,
      velocity: 84,
    })),
  ];

  return [
    {
      id: 'demo-twinkle',
      title: 'Twinkle Twinkle (N20 Demo)',
      bpm: 100,
      durationMs: 15.5 * b1,
      events: twinkleEvents,
      source: 'demo',
    },
    {
      id: 'demo-clair',
      title: 'Clair de Lune — Arpeggio N20',
      bpm: 84,
      durationMs: 16 * b2,
      events: clairEvents,
      source: 'demo',
      duet: true,
    },
    {
      id: 'demo-sweep',
      title: 'Test 20 Lamelle (C3 -> A5)',
      bpm: 125,
      durationMs: sweepEvents.length * 240 + 600,
      events: sweepEvents,
      source: 'demo',
    },
  ];
}
