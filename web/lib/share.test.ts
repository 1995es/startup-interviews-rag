import { describe, expect, it } from "vitest";
import type { Source } from "./citations";
import {
  linkedInUrl,
  pickSourceNumber,
  shareContent,
  shareText,
  xIntentUrl,
  xLength,
  xText,
} from "./share";

const DEMO = "https://demo.example";
const octavi: Source = {
  number: 2,
  chunk_id: "c2",
  video_id: "yOLw6ncCJwY",
  episode_title: "Alquiler de barcos",
  published: "2020-01-07",
  speaker: "Octavi Uyà",
  company: "Nautal",
  title: "T",
  start: 496,
  end: 600,
  url: "https://www.youtube.com/watch?v=yOLw6ncCJwY&t=493s",
};

describe("pickSourceNumber", () => {
  it("takes the first marker of the selection", () => {
    expect(pickSourceNumber([2, 3], [1])).toBe(2);
  });

  it("takes the last earlier marker of the paragraph", () => {
    expect(pickSourceNumber([], [3, 1])).toBe(1);
  });

  it("gives none without markers", () => {
    expect(pickSourceNumber([], [])).toBeNull();
  });
});

describe("shareContent", () => {
  it("names the speaker and the company and links to the cited second", () => {
    const content = shareContent("Puso su barco [2].", octavi, DEMO);
    expect(content.attribution).toBe("Fuente: Octavi Uyà (Nautal) en el podcast de Itnig");
    expect(content.link).toContain("t=493s");
  });

  it("removes the markers and adds no quotation marks", () => {
    const content = shareContent("Empezaron en mayo [1].", octavi, DEMO);
    expect(content.passage).toBe("Empezaron en mayo.");
    expect(shareText(content)).not.toMatch(/["“”«»]/);
  });

  it("has no attribution and links to the demo without a source", () => {
    const content = shareContent("Algo.", null, DEMO);
    expect(content.attribution).toBeNull();
    expect(content.link).toBe(DEMO);
  });
});

describe("X", () => {
  it("cuts a long passage so that the post fits in 280 characters", () => {
    const content = shareContent("palabra ".repeat(50).trim(), octavi, DEMO);
    const text = xText(content);
    expect(xLength(text, content.link)).toBeLessThanOrEqual(280);
    expect(text.split("\n\n")[0].endsWith("…")).toBe(true);
    expect(text).toContain(content.link);
  });

  it("keeps a short passage as it is", () => {
    const content = shareContent("Corto.", octavi, DEMO);
    expect(xText(content).startsWith("Corto.\n\nFuente:")).toBe(true);
  });

  it("encodes the text in the intent URL", () => {
    const content = shareContent("I+D & marketing #growth", null, DEMO);
    const url = new URL(xIntentUrl(content));
    expect(url.searchParams.get("text")).toContain("I+D & marketing #growth");
  });
});

describe("LinkedIn", () => {
  it("puts the full text in the post box of the feed", () => {
    const content = shareContent("Puso su barco [2]. I+D & más", octavi, DEMO);
    const url = new URL(linkedInUrl(content));
    expect(url.origin + url.pathname).toBe("https://www.linkedin.com/feed/");
    expect(url.searchParams.get("shareActive")).toBe("true");
    expect(url.searchParams.get("text")).toBe(shareText(content));
  });
});
