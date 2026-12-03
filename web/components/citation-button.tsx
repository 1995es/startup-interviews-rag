"use client";

import { formatTime, speakerLabel, type Source } from "@/lib/citations";
import { t } from "@/lib/strings";

export function CitationButton({
  source,
  onOpen,
}: {
  source: Source;
  onOpen: (source: Source) => void;
}) {
  const label = t.citationLabel(source.number, speakerLabel(source), formatTime(source.start));
  return (
    <button
      type="button"
      data-citation={source.number}
      aria-label={label}
      title={label}
      onClick={() => onOpen(source)}
      className="mx-0.5 inline-flex h-[1.15rem] min-w-[1.15rem] -translate-y-[0.35em] items-center justify-center rounded-full bg-brand/12 px-1 align-baseline text-[0.68rem] font-semibold text-brand tabular-nums transition-colors select-none hover:bg-brand hover:text-white focus-visible:outline-2 focus-visible:outline-brand"
    >
      {source.number}
    </button>
  );
}
