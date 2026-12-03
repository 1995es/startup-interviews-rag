import { speakerLabel, stripMarkers, type Source } from "./citations";

/** X counts each link as 23 characters, whatever its length. */
const X_LINK_LENGTH = 23;
const X_LIMIT = 280;
const ELLIPSIS = "…";

export type ShareContent = {
  /** The passage, without markers and without quotation marks. */
  passage: string;
  /** "Fuente: <name> (<company>) en el podcast de Itnig", or null. */
  attribution: string | null;
  /** The video at the cited second, or the demo when there is no source. */
  link: string;
};

/**
 * The cited source of a selection: the first marker in it, else the last
 * marker before it in the same paragraph, else none.
 */
export function pickSourceNumber(inSelection: number[], beforeInParagraph: number[]): number | null {
  return inSelection[0] ?? beforeInParagraph.at(-1) ?? null;
}

/**
 * The content to share. The passage is generated text, so it is not shown
 * as the words of the founder: no quotation marks and no "said".
 */
export function shareContent(selected: string, source: Source | null, demoUrl: string): ShareContent {
  const passage = stripMarkers(selected).replace(/\s+/g, " ").trim();
  const who = source ? speakerLabel(source) : null;
  return {
    passage,
    attribution: who ? `Fuente: ${who} en el podcast de Itnig` : source ? "Fuente: podcast de Itnig" : null,
    link: source?.url || demoUrl,
  };
}

/** The full text: the passage, the attribution and the link. */
export function shareText(content: ShareContent): string {
  return [content.passage, content.attribution, content.link].filter(Boolean).join("\n\n");
}

/** The text for X, with the passage cut so that the post fits in 280 characters. */
export function xText(content: ShareContent): string {
  const tail = [content.attribution, content.link].filter(Boolean) as string[];
  // Two newlines before each part of the tail; the link counts as 23.
  const tailLength =
    tail.reduce((n, part) => n + 2 + (part === content.link ? X_LINK_LENGTH : [...part].length), 0);
  const room = X_LIMIT - tailLength;
  const chars = [...content.passage];
  let passage = content.passage;
  if (chars.length > room) {
    const cut = chars.slice(0, room - 1).join("");
    const atWord = cut.replace(/\s+\S*$/, "");
    passage = (atWord.length > room / 2 ? atWord : cut).trimEnd() + ELLIPSIS;
  }
  return [passage, ...tail].join("\n\n");
}

export function xIntentUrl(content: ShareContent): string {
  return `https://x.com/intent/post?text=${encodeURIComponent(xText(content))}`;
}

/**
 * The LinkedIn post box with the full text. The `share-offsite` URL takes only
 * a link, so it does not put the text in the post. The feed URL with
 * `shareActive` and `text` does, for a person who is signed in.
 */
export function linkedInUrl(content: ShareContent): string {
  return `https://www.linkedin.com/feed/?shareActive=true&text=${encodeURIComponent(shareText(content))}`;
}

/** The length of a post as X counts it. */
export function xLength(text: string, link: string): number {
  return [...text.replace(link, "x".repeat(X_LINK_LENGTH))].length;
}
