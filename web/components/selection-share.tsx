"use client";

import { Check, Copy, Share2 } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useMediaQuery } from "@/hooks/use-media-query";
import type { Source } from "@/lib/citations";
import {
  linkedInUrl,
  pickSourceNumber,
  shareContent,
  shareText,
  xIntentUrl,
  type ShareContent,
} from "@/lib/share";
import { t } from "@/lib/strings";

type Selected = { content: ShareContent; top: number; left: number };

/**
 * A menu for a passage that a person selects in one answer. Nothing shows
 * until there is a selection. On a touch screen, the phone shows its own menu
 * over the selection, so this menu is a bar at the bottom of the screen.
 */
export function SelectionShare({ sourcesOf }: { sourcesOf: (answer: Element) => Source[] }) {
  const [selected, setSelected] = useState<Selected | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const touch = useMediaQuery("(pointer: coarse)");

  const read = useCallback(() => {
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || selection.rangeCount === 0) return setSelected(null);
    const range = selection.getRangeAt(0);
    const answer = closest(range.commonAncestorContainer, "[data-answer]");
    if (!answer) return setSelected(null);

    const markers = [...answer.querySelectorAll<HTMLElement>("[data-citation]")];
    const inSelection = markers.filter((m) => range.intersectsNode(m)).map(number);
    const paragraph = closest(range.startContainer, "[data-paragraph]");
    const before = markers
      .filter((m) => paragraph?.contains(m) && range.comparePoint(m, 0) < 0)
      .map(number);
    const cited = pickSourceNumber(inSelection, before);
    const source = sourcesOf(answer).find((s) => s.number === cited) ?? null;

    const content = shareContent(passageOf(range), source, window.location.origin);
    if (!content.passage) return setSelected(null);
    const rect = range.getBoundingClientRect();
    setSelected({ content, top: rect.top, left: rect.left + rect.width / 2 });
  }, [sourcesOf]);

  useEffect(() => {
    document.addEventListener("selectionchange", read);
    window.addEventListener("scroll", read, true);
    return () => {
      document.removeEventListener("selectionchange", read);
      window.removeEventListener("scroll", read, true);
    };
  }, [read]);

  if (!selected) return null;
  const { content } = selected;

  const copy = async (key: string, text: string) => {
    await navigator.clipboard.writeText(text);
    setCopied(key);
    setTimeout(() => setCopied(null), 1800);
  };

  const actions = (
    <>
      <Action label={t.shareX} onClick={() => open(xIntentUrl(content))}>
        <XLogo />
      </Action>
      <Action label={t.shareLinkedIn} onClick={() => open(linkedInUrl(content))}>
        <LinkedInLogo />
      </Action>
      {typeof navigator !== "undefined" && "share" in navigator && (
        <Action
          label={t.shareNative}
          onClick={() => navigator.share({ text: shareText(content) }).catch(() => {})}
        >
          <Share2 />
        </Action>
      )}
      <Action label={copied === "copy" ? t.copied : t.copy} onClick={() => copy("copy", shareText(content))}>
        {copied === "copy" ? <Check /> : <Copy />}
      </Action>
    </>
  );

  // mousedown would clear the selection before the click.
  const keepSelection = (e: React.MouseEvent) => e.preventDefault();

  if (touch) {
    return (
      <div
        role="toolbar"
        onMouseDown={keepSelection}
        className="fixed inset-x-0 bottom-0 z-40 flex justify-center gap-2 border-t bg-background/95 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] backdrop-blur"
      >
        {actions}
      </div>
    );
  }
  return (
    <div
      role="toolbar"
      onMouseDown={keepSelection}
      style={{ top: Math.max(8, selected.top - 48), left: selected.left }}
      className="fixed z-40 flex -translate-x-1/2 gap-0.5 rounded-lg border bg-popover p-1 shadow-md"
    >
      {actions}
    </div>
  );
}

function Action({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <button
            type="button"
            aria-label={label}
            onClick={onClick}
            className="inline-flex size-9 items-center justify-center rounded-md text-foreground transition-colors hover:bg-muted [&_svg]:size-4"
          />
        }
      >
        {children}
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

function open(url: string) {
  window.open(url, "_blank", "noopener,noreferrer");
}

function number(marker: HTMLElement): number {
  return Number(marker.dataset.citation);
}

function closest(node: Node, selector: string): Element | null {
  const element = node instanceof Element ? node : node.parentElement;
  return element?.closest(selector) ?? null;
}

/** The selected text, without the citation buttons, with paragraphs joined by a space. */
function passageOf(range: Range): string {
  const holder = document.createElement("div");
  holder.append(range.cloneContents());
  holder.querySelectorAll("[data-citation]").forEach((m) => m.remove());
  holder.querySelectorAll("[data-paragraph]").forEach((p) => p.append(" "));
  return holder.textContent ?? "";
}

function XLogo() {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
    </svg>
  );
}

function LinkedInLogo() {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path d="M20.45 20.45h-3.56v-5.57c0-1.33-.02-3.04-1.85-3.04-1.86 0-2.14 1.45-2.14 2.94v5.67H9.34V9h3.42v1.56h.05c.48-.9 1.64-1.85 3.37-1.85 3.6 0 4.27 2.37 4.27 5.46v6.28zM5.34 7.43a2.06 2.06 0 1 1 0-4.13 2.06 2.06 0 0 1 0 4.13zM7.12 20.45H3.56V9h3.56v11.45zM22.22 0H1.77C.79 0 0 .77 0 1.73v20.54C0 23.23.79 24 1.77 24h20.45c.98 0 1.78-.77 1.78-1.73V1.73C24 .77 23.2 0 22.22 0z" />
    </svg>
  );
}
