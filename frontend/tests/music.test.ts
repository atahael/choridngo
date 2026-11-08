import { describe, it, expect } from "vitest";
import {
  transposeChord,
  chordLabels,
  eventIndex,
  analysisTime,
  voicing,
  validTimeline,
  NOTES,
  QUALITIES,
} from "../lib/music";
describe("musical correctness", () => {
  it("transposes progression, accidentals and full octaves", () => {
    expect(["C", "G", "Am", "F"].map((c) => transposeChord(c, 2))).toEqual([
      "D",
      "A",
      "Bm",
      "G",
    ]);
    expect(transposeChord("Bbmaj7", -2)).toBe("G#maj7");
    expect(transposeChord("Am", -12)).toBe("Am");
    expect(transposeChord("N", 7)).toBe("N");
  });
  it("calculates capo shapes from sounding pitch", () => {
    expect(chordLabels("C", { transpose: 2, capo: 2, offset_ms: 0 })).toEqual({
      sounding: "D",
      shape: "C",
    });
  });
  it("handles uncommon but valid enharmonic roots", () => {
    expect(transposeChord("B#", 0)).toBe("C");
    expect(transposeChord("Cbmaj7", 1)).toBe("Cmaj7");
    expect(voicing("E#m")).toEqual(voicing("Fm"));
    expect(transposeChord("Fb", 2)).toBe("F#");
  });
  it("every generated voicing contains exactly the chord pitch classes", () => {
    const intervals: Record<string, number[]> = {
      "": [0, 4, 7],
      m: [0, 3, 7],
      "7": [0, 4, 7, 10],
      maj7: [0, 4, 7, 11],
      m7: [0, 3, 7, 10],
      sus2: [0, 2, 7],
      sus4: [0, 5, 7],
    };
    const tuning = [4, 9, 2, 7, 11, 4];
    for (const [root, n] of NOTES.entries())
      for (const q of QUALITIES) {
        const v = voicing(n + q)!;
        const actual = [
          ...new Set(
            v.flatMap((f, i) => (f < 0 ? [] : [(tuning[i] + f) % 12])),
          ),
        ].sort((a, b) => a - b);
        expect(actual, n + q).toEqual(
          intervals[q].map((i) => (root + i) % 12).sort((a, b) => a - b),
        );
      }
  });
});
describe("playback clock", () => {
  const events = [
    { start: 0, end: 2 },
    { start: 2, end: 4 },
    { start: 5, end: 7 },
  ];
  it("updates correctly after forward and backward seeks, boundaries and gaps", () => {
    expect([0, 2, 6, 1, 4, 7].map((t) => eventIndex(events, t))).toEqual([
      0, 1, 2, 0, -1, -1,
    ]);
  });
  it("positive offset delays an annotation to match a video introduction", () => {
    expect(analysisTime(12, 2000)).toBe(10);
    expect(eventIndex(events, analysisTime(3, 2000))).toBe(0);
  });
  it("rejects overlaps and out of range events", () => {
    expect(
      validTimeline(
        [
          { ...events[0], text: "a" },
          { start: 1, end: 3, text: "b" },
        ],
        7,
      ),
    ).toBe(false);
  });
});
