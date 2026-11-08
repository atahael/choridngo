import type { Chord, Lyric, Settings } from "./types";
export const NOTES = [
  "C",
  "C#",
  "D",
  "D#",
  "E",
  "F",
  "F#",
  "G",
  "G#",
  "A",
  "A#",
  "B",
];
export const QUALITIES = ["", "m", "7", "maj7", "m7", "sus2", "sus4"];
const FLATS: Record<string, string> = {
  Db: "C#",
  Eb: "D#",
  Gb: "F#",
  Ab: "G#",
  Bb: "A#",
  "B#": "C",
  Cb: "B",
  "E#": "F",
  Fb: "E",
};
export function transposeChord(chord: string, semitones: number) {
  if (chord === "N") return "N";
  const m = /^([A-G](?:#|b)?)(.*)$/.exec(chord);
  if (!m) return chord;
  const i = NOTES.indexOf(FLATS[m[1]] || m[1]);
  return NOTES[(((i + semitones) % 12) + 12) % 12] + m[2];
}
export function chordLabels(chord: string, settings: Settings) {
  return {
    sounding: transposeChord(chord, settings.transpose),
    shape: transposeChord(chord, settings.transpose - settings.capo),
  };
}
export function eventIndex<T extends { start: number; end: number }>(
  events: T[],
  time: number,
): number {
  let low = 0,
    high = events.length - 1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    if (time < events[mid].start) high = mid - 1;
    else if (time >= events[mid].end) low = mid + 1;
    else return mid;
  }
  return -1;
}
export function analysisTime(playerSeconds: number, offsetMs: number) {
  return playerSeconds - offsetMs / 1000;
}
export function clock(seconds: number) {
  const s = Math.max(0, Math.floor(seconds || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
const OPEN: Record<string, number[]> = {
  C: [-1, 3, 2, 0, 1, 0],
  D: [-1, -1, 0, 2, 3, 2],
  E: [0, 2, 2, 1, 0, 0],
  F: [1, 3, 3, 2, 1, 1],
  G: [3, 2, 0, 0, 0, 3],
  A: [-1, 0, 2, 2, 2, 0],
  B: [-1, 2, 4, 4, 4, 2],
  Am: [-1, 0, 2, 2, 1, 0],
  Dm: [-1, -1, 0, 2, 3, 1],
  Em: [0, 2, 2, 0, 0, 0],
  Cmaj7: [-1, 3, 2, 0, 0, 0],
  D7: [-1, -1, 0, 2, 1, 2],
  E7: [0, 2, 0, 1, 0, 0],
  G7: [3, 2, 0, 0, 0, 1],
  A7: [-1, 0, 2, 0, 2, 0],
  Am7: [-1, 0, 2, 0, 1, 0],
  Em7: [0, 2, 0, 0, 0, 0],
  Asus2: [-1, 0, 2, 2, 0, 0],
  Asus4: [-1, 0, 2, 2, 3, 0],
  Dsus2: [-1, -1, 0, 2, 3, 0],
  Dsus4: [-1, -1, 0, 2, 3, 3],
};
const A_SHAPES: Record<string, number[]> = {
  "": [-1, 0, 2, 2, 2, 0],
  m: [-1, 0, 2, 2, 1, 0],
  "7": [-1, 0, 2, 0, 2, 0],
  maj7: [-1, 0, 2, 1, 2, 0],
  m7: [-1, 0, 2, 0, 1, 0],
  sus2: [-1, 0, 2, 2, 0, 0],
  sus4: [-1, 0, 2, 2, 3, 0],
};
const E_SHAPES: Record<string, number[]> = {
  "": [0, 2, 2, 1, 0, 0],
  m: [0, 2, 2, 0, 0, 0],
  "7": [0, 2, 0, 1, 0, 0],
  maj7: [0, 2, 1, 1, 0, 0],
  m7: [0, 2, 0, 0, 0, 0],
  sus4: [0, 2, 2, 2, 0, 0],
};
export function voicing(chord: string): number[] | null {
  if (OPEN[chord]) return OPEN[chord];
  const m = /^([A-G](?:#|b)?)(.*)$/.exec(chord);
  if (!m) return null;
  const note = NOTES.indexOf(FLATS[m[1]] || m[1]);
  const a = A_SHAPES[m[2]],
    e = E_SHAPES[m[2]];
  if (!a) return null;
  const af = (note - 9 + 12) % 12,
    ef = (note - 4 + 12) % 12;
  const source = e && ef < af ? e : a,
    shift = e && ef < af ? ef : af;
  return source.map((f) => (f < 0 ? -1 : f + shift));
}
export function validTimeline(events: (Chord | Lyric)[], duration: number) {
  return events.every(
    (e, i) =>
      Number.isFinite(e.start) &&
      Number.isFinite(e.end) &&
      e.start >= 0 &&
      e.end > e.start &&
      e.end <= duration + 0.001 &&
      (!i || e.start >= events[i - 1].end),
  );
}
