import type { UIMessage } from "ai";
import { describe, expect, it } from "vitest";
import { chatRequestBody, MAX_MESSAGES } from "./chat-request";

const message = (i: number): UIMessage => ({
  id: `m${i}`,
  role: i % 2 === 0 ? "user" : "assistant",
  parts: [
    { type: "data-sources", data: [{ number: 1 }] },
    { type: "text", text: `t${i}` },
  ],
} as UIMessage);

describe("chatRequestBody", () => {
  it("keeps the last messages with their text parts only", () => {
    const body = chatRequestBody("c", Array.from({ length: 10 }, (_, i) => message(i)));
    expect(body.messages).toHaveLength(MAX_MESSAGES);
    expect(body.messages[0]).toEqual({ id: "m3", role: "assistant", parts: [{ type: "text", text: "t3" }] });
    expect(body.messages.at(-1)?.parts).toEqual([{ type: "text", text: "t9" }]);
  });
});
