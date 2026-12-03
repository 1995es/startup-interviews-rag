import { describe, expect, it } from "vitest";
import { PlayerController, type PlayerEvents, type PlayerLike } from "./youtube-player";

/** A fake player that, as the YouTube player, has no methods before onReady. */
function setup() {
  const calls: string[] = [];
  let events: PlayerEvents = { onReady: () => {}, onError: () => {} };
  let isReady = false;
  const call = (text: string) => {
    if (!isReady) throw new TypeError("the player is not ready");
    calls.push(text);
  };
  const player: PlayerLike = {
    loadVideoById: ({ videoId, startSeconds }) => call(`load ${videoId} ${startSeconds}`),
    seekTo: (s) => call(`seek ${s}`),
    playVideo: () => call("play"),
    destroy: () => calls.push("destroy"),
  };
  const blocked: boolean[] = [];
  const controller = new PlayerController((videoId, start, playerEvents) => {
    calls.push(`create ${videoId} ${start}`);
    isReady = false;
    events = playerEvents;
    return player;
  }, (b) => blocked.push(b));
  const ready = () => {
    isReady = true;
    events.onReady();
  };
  return { controller, calls, blocked, ready, error: (code: number) => events.onError(code) };
}

describe("PlayerController", () => {
  it("creates the player at the start of the first citation", () => {
    const { controller, calls } = setup();
    expect(controller.show("A", 496)).toBe("create");
    expect(calls).toEqual(["create A 496"]);
  });

  it("moves the same video with seekTo and no reload", () => {
    const { controller, calls, ready } = setup();
    controller.show("A", 496);
    ready();
    expect(controller.show("A", 120)).toBe("seek");
    expect(calls.slice(1)).toEqual(["seek 120", "play"]);
  });

  it("loads another video by id", () => {
    const { controller, calls, ready } = setup();
    controller.show("A", 496);
    ready();
    expect(controller.show("B", 30.7)).toBe("load");
    expect(calls.at(-1)).toBe("load B 30");
  });

  it("keeps a citation before onReady and shows it at onReady", () => {
    const { controller, calls, ready } = setup();
    controller.show("A", 496);
    expect(controller.show("A", 120)).toBe("wait");
    expect(calls).toEqual(["create A 496"]);
    ready();
    expect(calls.slice(1)).toEqual(["seek 120", "play"]);
  });

  it("shows only the last citation before onReady", () => {
    const { controller, calls, ready } = setup();
    controller.show("A", 496);
    controller.show("A", 120);
    controller.show("B", 30);
    ready();
    expect(calls.slice(1)).toEqual(["load B 30"]);
    expect(controller.show("B", 60)).toBe("seek");
  });

  it("does nothing at onReady when no citation waits", () => {
    const { controller, calls, ready } = setup();
    controller.show("A", 496);
    ready();
    expect(calls).toEqual(["create A 496"]);
  });

  it("destroys a player that is not ready, and ignores its late onReady", () => {
    const { controller, calls, ready } = setup();
    controller.show("A", 496);
    controller.show("B", 30);
    controller.destroy();
    ready();
    expect(calls).toEqual(["create A 496", "destroy"]);
  });

  it("reports a blocked embed for errors 101 and 150 only", () => {
    const { controller, blocked, error } = setup();
    controller.show("A", 0);
    error(2);
    expect(controller.blocked).toBe(false);
    error(150);
    expect(controller.blocked).toBe(true);
    expect(blocked.at(-1)).toBe(true);
  });

  it("starts at 0 when the start is unknown", () => {
    const { controller, calls } = setup();
    controller.show("A", null);
    expect(calls).toEqual(["create A 0"]);
  });
});
