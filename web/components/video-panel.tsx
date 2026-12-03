"use client";

import { ExternalLink, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { formatTime, speakerLabel, type Source } from "@/lib/citations";
import { t } from "@/lib/strings";
import { iframePlayerFactory, loadYouTubeApi, PlayerController } from "@/lib/youtube-player";

/** The YouTube player at the cited second, and a short card of the source. */
export function VideoPanel({ source, onClose }: { source: Source; onClose?: () => void }) {
  const holder = useRef<HTMLDivElement>(null);
  const controller = useRef<PlayerController | null>(null);
  const [blocked, setBlocked] = useState(false);

  useEffect(() => {
    let cancelled = false;
    loadYouTubeApi().then((yt) => {
      if (cancelled || !holder.current) return;
      if (!controller.current) {
        // The player replaces this element, so it gets its own child.
        const element = document.createElement("div");
        holder.current.replaceChildren(element);
        controller.current = new PlayerController(iframePlayerFactory(yt, element), setBlocked);
      }
      controller.current.show(source.video_id, source.start);
    });
    return () => {
      cancelled = true;
    };
  }, [source]);

  useEffect(() => () => controller.current?.destroy(), []);

  return (
    <div className="flex h-full flex-col gap-4 p-4">
      {onClose && (
        <div className="flex justify-end">
          <Button variant="ghost" size="icon-sm" onClick={onClose} aria-label={t.closePanel}>
            <X />
          </Button>
        </div>
      )}
      <div className="relative aspect-video w-full overflow-hidden rounded-xl bg-muted">
        <div
          ref={holder}
          className={`absolute inset-0 [&_iframe]:h-full [&_iframe]:w-full ${blocked ? "hidden" : ""}`}
        />
        {blocked && (
          <p className="absolute inset-0 flex items-center justify-center p-6 text-center text-sm text-muted-foreground">
            {t.embedBlocked}
          </p>
        )}
      </div>
      <SourceCard source={source} />
    </div>
  );
}

function SourceCard({ source }: { source: Source }) {
  const who = speakerLabel(source);
  return (
    <div className="space-y-1 text-sm">
      {who && <p className="font-medium">{who}</p>}
      <p className="text-muted-foreground">{source.episode_title}</p>
      <p className="flex items-center gap-3 pt-1">
        <span className="text-muted-foreground tabular-nums">{t.minute(formatTime(source.start))}</span>
        <a
          href={source.url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 text-brand hover:underline"
        >
          {t.openOnYouTube}
          <ExternalLink className="size-3.5" />
        </a>
      </p>
    </div>
  );
}
