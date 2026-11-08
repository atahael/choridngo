"use client";
import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
export type PlayerHandle = {
  play: () => void;
  pause: () => void;
  seek: (n: number) => void;
  getTime: () => number;
  getDuration: () => number;
  setRate: (n: number) => void;
};
type YTPlayer = {
  playVideo: () => void;
  pauseVideo: () => void;
  seekTo: (n: number, allow: boolean) => void;
  getCurrentTime: () => number;
  getDuration: () => number;
  setPlaybackRate: (n: number) => void;
  destroy: () => void;
};
declare global {
  interface Window {
    YT?: {
      Player: new (
        el: HTMLElement,
        config: Record<string, unknown>,
      ) => YTPlayer;
    };
    onYouTubeIframeAPIReady?: () => void;
  }
}
let ready: Promise<void> | null = null;
function loadAPI() {
  if (window.YT?.Player) return Promise.resolve();
  if (ready) return ready;
  ready = new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      ready = null;
      reject(
        new Error(
          "YouTube is taking too long to connect. Check your connection and reload the video.",
        ),
      );
    }, 15000);
    const previous = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      clearTimeout(timeout);
      previous?.();
      resolve();
    };
    const script = document.createElement("script");
    script.src = "https://www.youtube.com/iframe_api";
    script.onerror = () => {
      clearTimeout(timeout);
      ready = null;
      reject(new Error("YouTube could not be reached. Check your connection."));
    };
    document.head.appendChild(script);
  });
  return ready;
}
export const YouTubePlayer = forwardRef<
  PlayerHandle,
  { videoId: string; onPlaying: (v: boolean) => void }
>(({ videoId, onPlaying }, ref) => {
  const host = useRef<HTMLDivElement>(null),
    player = useRef<YTPlayer | null>(null),
    loaded = useRef(false),
    callback = useRef(onPlaying);
  callback.current = onPlaying;
  const [error, setError] = useState(""),
    [connecting, setConnecting] = useState(true);
  useImperativeHandle(
    ref,
    () => ({
      play: () => {
        if (loaded.current) player.current?.playVideo?.();
      },
      pause: () => {
        if (loaded.current) player.current?.pauseVideo?.();
      },
      seek: (n) => {
        if (loaded.current) player.current?.seekTo?.(n, true);
      },
      getTime: () =>
        loaded.current ? player.current?.getCurrentTime?.() || 0 : 0,
      getDuration: () =>
        loaded.current ? player.current?.getDuration?.() || 0 : 0,
      setRate: (n) => {
        if (loaded.current) player.current?.setPlaybackRate?.(n);
      },
    }),
    [],
  );
  useEffect(() => {
    let disposed = false;
    loaded.current = false;
    setConnecting(true);
    setError("");
    loadAPI()
      .then(() => {
        if (disposed || !host.current || !window.YT) return;
        const mount = document.createElement("div");
        host.current.appendChild(mount);
        player.current = new window.YT.Player(mount, {
          width: "100%",
          height: "100%",
          videoId,
          playerVars: {
            playsinline: 1,
            origin: window.location.origin,
            rel: 0,
          },
          events: {
            onReady: () => {
              loaded.current = true;
              setConnecting(false);
            },
            onStateChange: (e: { data: number }) =>
              callback.current(e.data === 1),
            onError: (e: { data: number }) => {
              const errors: Record<number, string> = {
                2: "This video ID is invalid.",
                5: "The video player could not play this format.",
                100: "This video is unavailable, private, or removed.",
                101: "This video does not allow embedded playback.",
                150: "This video does not allow embedded playback.",
                153: "YouTube could not verify this player. Open through the configured website origin.",
              };
              setError(errors[e.data] || "YouTube playback is unavailable.");
              setConnecting(false);
              callback.current(false);
            },
          },
        });
      })
      .catch((e) => {
        if (!disposed) {
          setError(e.message);
          setConnecting(false);
        }
      });
    return () => {
      disposed = true;
      loaded.current = false;
      player.current?.destroy?.();
      player.current = null;
    };
  }, [videoId]);
  return (
    <div className="youtube-player">
      <div ref={host} className="youtube-host" />
      {connecting && !error && (
        <div className="youtube-connecting" role="status">
          Connecting to YouTube…
        </div>
      )}
      {error && (
        <div className="player-error" role="alert">
          {error}
          <a
            href={"https://www.youtube.com/watch?v=" + videoId}
            target="_blank"
            rel="noreferrer"
          >
            Open on YouTube
          </a>
        </div>
      )}
    </div>
  );
});
YouTubePlayer.displayName = "YouTubePlayer";
