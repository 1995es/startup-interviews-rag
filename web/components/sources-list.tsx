"use client";

import { ChevronRight } from "lucide-react";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { formatTime, speakerLabel, type Source } from "@/lib/citations";
import { t } from "@/lib/strings";

/** One closed line under an answer; it opens the list of sources. */
export function SourcesList({
  sources,
  onOpen,
}: {
  sources: Source[];
  onOpen: (source: Source) => void;
}) {
  if (sources.length === 0) return null;
  return (
    <Collapsible className="mt-3">
      <CollapsibleTrigger className="group inline-flex items-center gap-1 text-xs text-muted-foreground transition-colors hover:text-foreground">
        <ChevronRight className="size-3.5 transition-transform group-data-[panel-open]:rotate-90" />
        {t.sources(sources.length)}
      </CollapsibleTrigger>
      <CollapsibleContent>
        <ol className="mt-2 space-y-1">
          {sources.map((source) => (
            <li key={source.chunk_id}>
              <button
                type="button"
                onClick={() => onOpen(source)}
                className="flex w-full items-baseline gap-2 rounded-md px-2 py-1 text-left text-xs transition-colors hover:bg-muted"
              >
                <span className="w-4 shrink-0 text-right font-semibold text-brand tabular-nums">
                  {source.number}
                </span>
                <span className="min-w-0 flex-1 truncate">
                  <span className="text-foreground">{source.title}</span>
                  <span className="text-muted-foreground">
                    {" · "}
                    {speakerLabel(source) ?? source.episode_title}
                  </span>
                </span>
                <span className="shrink-0 text-muted-foreground tabular-nums">
                  {formatTime(source.start)}
                </span>
              </button>
            </li>
          ))}
        </ol>
      </CollapsibleContent>
    </Collapsible>
  );
}
