/** A source of one answer, as the API sends it in the `data-sources` part. */
export type Source = {
  number: number;
  chunk_id: string;
  video_id: string;
  episode_title: string;
  published: string | null;
  speaker: string | null;
  company: string | null;
  title: string;
  start: number | null;
  end: number | null;
  url: string;
};

export type Segment =
  | { kind: "text"; text: string }
  | { kind: "citation"; source: Source };

const MARKER = /\[(\d+)\]/g;

/**
 * Splits the text of an answer into text and citations. A marker is a
 * citation only when its number is a source of this answer; other text in
 * brackets stays as it is.
 */
export function splitCitations(text: string, sources: Source[]): Segment[] {
  const byNumber = new Map(sources.map((s) => [s.number, s]));
  const segments: Segment[] = [];
  let last = 0;
  for (const match of text.matchAll(MARKER)) {
    const source = byNumber.get(Number(match[1]));
    if (!source) continue;
    const index = match.index ?? 0;
    if (index > last) segments.push({ kind: "text", text: text.slice(last, index) });
    segments.push({ kind: "citation", source });
    last = index + match[0].length;
  }
  if (last < text.length) segments.push({ kind: "text", text: text.slice(last) });
  return segments;
}

/** The text without its `[n]` markers and the spaces in front of them. */
export function stripMarkers(text: string): string {
  return text.replace(/\s*\[\d+\]/g, "");
}

/** `m:ss`, or `h:mm:ss` from one hour. */
export function formatTime(seconds: number | null): string {
  const total = Math.max(0, Math.floor(seconds ?? 0));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, "0");
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}

/** "Octavi Uyà (Nautal)", "Octavi Uyà", or null. */
export function speakerLabel(source: Source): string | null {
  if (!source.speaker) return null;
  return source.company ? `${source.speaker} (${source.company})` : source.speaker;
}
