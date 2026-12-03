import type { UIMessage } from "ai";

/** The API reads the last six messages of the history and the question. */
export const MAX_MESSAGES = 7;

/**
 * The body of a chat request: the last messages, with their text parts only.
 * The sources of earlier answers stay in the browser, so the body stays small.
 */
export function chatRequestBody(id: string, messages: UIMessage[]) {
  return {
    id,
    messages: messages.slice(-MAX_MESSAGES).map((m) => ({
      id: m.id,
      role: m.role,
      parts: m.parts.filter((p) => p.type === "text").map((p) => ({ type: "text", text: p.text })),
    })),
  };
}
