import { describe, expect, it } from "vitest";
import { formatTime, splitCitations, stripMarkers, type Source } from "./citations";

const source = (number: number): Source => ({
  number,
  chunk_id: `c${number}`,
  video_id: "v",
  episode_title: "E",
  published: null,
  speaker: "Octavi Uyà",
  company: "Nautal",
  title: "T",
  start: 496,
  end: 600,
  url: "https://www.youtube.com/watch?v=v&t=493s",
});

const shape = (text: string, sources: Source[]) =>
  splitCitations(text, sources).map((s) => (s.kind === "text" ? s.text : s.source.number));

describe("splitCitations", () => {
  it("makes a citation of each known marker", () => {
    expect(shape("Empezaron en mayo [1]. Luego [3].", [source(1), source(3)])).toEqual([
      "Empezaron en mayo ",
      1,
      ". Luego ",
      3,
      ".",
    ]);
  });

  it("keeps an unknown number as plain text", () => {
    expect(shape("[4]", [source(1), source(2), source(3)])).toEqual(["[4]"]);
  });

  it("splits adjacent markers", () => {
    expect(shape("[1][2]", [source(1), source(2)])).toEqual([1, 2]);
  });

  it("finds a marker that arrived in two deltas once the text is joined", () => {
    const text = ["Lo cuenta ", "[", "1]", "."].join("");
    expect(shape(text, [source(1)])).toEqual(["Lo cuenta ", 1, "."]);
  });

  it("keeps text that only looks like a marker", () => {
    expect(shape("Paso [a] y [ 1 ]", [source(1)])).toEqual(["Paso [a] y [ 1 ]"]);
  });
});

describe("helpers", () => {
  it("strips markers and their spaces", () => {
    expect(stripMarkers("Empezaron en mayo [1].")).toBe("Empezaron en mayo.");
  });

  it("formats times", () => {
    expect(formatTime(496)).toBe("8:16");
    expect(formatTime(3725)).toBe("1:02:05");
    expect(formatTime(null)).toBe("0:00");
  });
});
