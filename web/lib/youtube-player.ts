/** The part of a YouTube IFrame player that the controller uses. */
export type PlayerLike = {
  loadVideoById(options: { videoId: string; startSeconds: number }): void;
  seekTo(seconds: number, allowSeekAhead: boolean): void;
  playVideo(): void;
  destroy(): void;
};

export type PlayerEvents = {
  onReady: () => void;
  onError: (code: number) => void;
};

export type CreatePlayer = (videoId: string, startSeconds: number, events: PlayerEvents) => PlayerLike;

/** YouTube error codes when the owner does not allow the embed. */
const EMBED_BLOCKED = new Set([101, 150]);

/**
 * Keeps one player. A new video loads it at the start second; the same video
 * moves the player with `seekTo`, with no reload.
 *
 * A new YouTube player has no `seekTo` or `loadVideoById` before its
 * `onReady` event. Until then, the controller keeps the last citation and
 * shows it at `onReady`.
 */
export class PlayerController {
  private player: PlayerLike | null = null;
  private videoId: string | null = null;
  private ready = false;
  private pending: { videoId: string; seconds: number } | null = null;
  blocked = false;

  constructor(
    private readonly create: CreatePlayer,
    private readonly onBlocked: (blocked: boolean) => void = () => {},
  ) {}

  show(videoId: string, start: number | null): "create" | "wait" | "load" | "seek" {
    const seconds = Math.max(0, Math.floor(start ?? 0));
    if (!this.player) {
      this.videoId = videoId;
      this.ready = false;
      this.pending = null;
      this.setBlocked(false);
      this.player = this.create(videoId, seconds, {
        onReady: () => this.handleReady(),
        onError: (code) => this.handleError(code),
      });
      return "create";
    }
    if (!this.ready) {
      this.pending = { videoId, seconds };
      return "wait";
    }
    return this.move(this.player, videoId, seconds);
  }

  destroy(): void {
    this.player?.destroy();
    this.player = null;
    this.videoId = null;
    this.ready = false;
    this.pending = null;
  }

  private move(player: PlayerLike, videoId: string, seconds: number): "load" | "seek" {
    if (videoId === this.videoId) {
      player.seekTo(seconds, true);
      player.playVideo();
      return "seek";
    }
    this.videoId = videoId;
    this.setBlocked(false);
    player.loadVideoById({ videoId, startSeconds: seconds });
    return "load";
  }

  private handleReady(): void {
    // An event of a destroyed player does nothing.
    if (!this.player) return;
    this.ready = true;
    const pending = this.pending;
    this.pending = null;
    if (pending) this.move(this.player, pending.videoId, pending.seconds);
  }

  private handleError(code: number): void {
    if (EMBED_BLOCKED.has(code)) this.setBlocked(true);
  }

  private setBlocked(blocked: boolean): void {
    this.blocked = blocked;
    this.onBlocked(blocked);
  }
}

type YouTubeNamespace = {
  Player: new (
    element: HTMLElement,
    options: {
      videoId: string;
      playerVars: Record<string, number | string>;
      events: { onReady: () => void; onError: (event: { data: number }) => void };
    },
  ) => PlayerLike;
};

declare global {
  interface Window {
    YT?: YouTubeNamespace;
    onYouTubeIframeAPIReady?: () => void;
  }
}

let apiPromise: Promise<YouTubeNamespace> | null = null;

/** Loads the IFrame API script one time. */
export function loadYouTubeApi(): Promise<YouTubeNamespace> {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  apiPromise ??= new Promise((resolve) => {
    const previous = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      previous?.();
      resolve(window.YT as YouTubeNamespace);
    };
    const script = document.createElement("script");
    script.src = "https://www.youtube.com/iframe_api";
    document.head.appendChild(script);
  });
  return apiPromise;
}

/** A player factory for the browser, in `element`. */
export function iframePlayerFactory(yt: YouTubeNamespace, element: HTMLElement): CreatePlayer {
  return (videoId, startSeconds, events) =>
    new yt.Player(element, {
      videoId,
      playerVars: { start: startSeconds, autoplay: 1, rel: 0, playsinline: 1 },
      events: { onReady: () => events.onReady(), onError: (event) => events.onError(event.data) },
    });
}
