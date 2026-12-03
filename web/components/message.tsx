"use client";

import type { UIMessage } from "ai";
import { CitationButton } from "@/components/citation-button";
import { SourcesList } from "@/components/sources-list";
import { splitCitations, type Source } from "@/lib/citations";
import { t } from "@/lib/strings";

export function messageText(message: UIMessage): string {
  return message.parts.map((p) => (p.type === "text" ? p.text : "")).join("");
}

export function messageSources(message: UIMessage): Source[] {
  for (const part of message.parts) {
    if (part.type === "data-sources") return part.data as Source[];
  }
  return [];
}

export function UserMessage({ message }: { message: UIMessage }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[85%] rounded-2xl bg-muted px-4 py-2.5 whitespace-pre-wrap">
        {messageText(message)}
      </p>
    </div>
  );
}

export function AssistantMessage({
  message,
  streaming,
  onOpen,
}: {
  message: UIMessage;
  streaming: boolean;
  onOpen: (source: Source) => void;
}) {
  const sources = messageSources(message);
  const text = messageText(message);
  const paragraphs = text.split(/\n{2,}/).filter((p) => p.trim());

  return (
    <div data-answer className="leading-7">
      {paragraphs.length === 0 && streaming ? (
        <SearchingLine />
      ) : (
        paragraphs.map((paragraph, i) => (
          <p key={i} data-paragraph className="mb-4 whitespace-pre-line last:mb-0">
            {splitCitations(paragraph, sources).map((segment, j) =>
              segment.kind === "text" ? (
                <span key={j}>{segment.text}</span>
              ) : (
                <CitationButton key={j} source={segment.source} onOpen={onOpen} />
              ),
            )}
          </p>
        ))
      )}
      {!streaming && <SourcesList sources={sources} onOpen={onOpen} />}
    </div>
  );
}

export function SearchingLine() {
  return (
    <p className="animate-pulse text-sm text-muted-foreground" role="status">
      {t.searching}
    </p>
  );
}
