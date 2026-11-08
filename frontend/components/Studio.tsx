"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  ArrowDownToLine,
  ArrowLeft,
  ArrowRight,
  AudioLines,
  BookOpen,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Disc3,
  Ellipsis,
  FileAudio,
  Guitar,
  Headphones,
  HelpCircle,
  Library,
  Link2,
  LoaderCircle,
  LockKeyhole,
  Repeat2 as Loop,
  Maximize2,
  Menu,
  Minus,
  Music2,
  Pause,
  Pencil,
  Play,
  Plus,
  RotateCcw,
  Save,
  Settings2,
  SkipBack,
  SkipForward,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Upload,
  Volume2,
  Waves as Waveform,
  X,
} from "lucide-react";
import { Brand } from "./Brand";
import { AlbumArt } from "./AlbumArt";
import { ChordDiagram } from "./ChordDiagram";
import { YouTubePlayer, type PlayerHandle } from "./YouTubePlayer";
import { api, ensureSession, uploadAudio, type SessionInfo } from "@/lib/api";
import {
  analysisTime,
  chordLabels,
  clock,
  eventIndex,
  transposeChord,
  validTimeline,
  NOTES,
  QUALITIES,
} from "@/lib/music";
import type {
  Analysis,
  Chord,
  Job,
  Lyric,
  Settings,
  Video,
  HistoryItem,
} from "@/lib/types";
const defaultSettings: Settings = { transpose: 0, capo: 0, offset_ms: 0 };
type Modal = "input" | "library" | "export" | "edit" | "help" | null;
const stageNames: Record<string, string> = {
  queued: "Waiting for the analysis worker",
  validating: "Validating audio",
  classifying: "Checking music content",
  musical: "Detecting beats and key",
  chords: "Detecting chords",
  transcribing: "Transcribing vocals",
  aligning: "Aligning lyrics",
  finalizing: "Finalizing analysis",
  completed: "Ready to play",
};
export function Studio() {
  const [analysis, setAnalysis] = useState<Analysis | null>(null),
    [video, setVideo] = useState<Video | null>(null),
    [useVideo, setUseVideo] = useState(false),
    [job, setJob] = useState<Job | null>(null),
    [modal, setModal] = useState<Modal>(null),
    [error, setError] = useState(""),
    [toast, setToast] = useState(""),
    [loading, setLoading] = useState(true),
    [playing, setPlaying] = useState(false),
    [time, setTime] = useState(0),
    [duration, setDuration] = useState(0),
    [settings, setSettings] = useState<Settings>(defaultSettings),
    [rate, setRate] = useState(1),
    [loop, setLoop] = useState(false),
    [loopA, setLoopA] = useState(0),
    [loopB, setLoopB] = useState(8),
    [tab, setTab] = useState<"chords" | "lyrics">("chords"),
    [menu, setMenu] = useState(false),
    [history, setHistory] = useState<HistoryItem[]>([]),
    [editIndex, setEditIndex] = useState(0);
  const audio = useRef<HTMLAudioElement>(null),
    yt = useRef<PlayerHandle>(null),
    timeline = useRef<HTMLDivElement>(null),
    lyricNodes = useRef<(HTMLButtonElement | null)[]>([]),
    chordNodes = useRef<(HTMLButtonElement | null)[]>([]),
    initialized = useRef(false),
    lastLoopSeek = useRef(0),
    clockRef = useRef({
      playing: false,
      loop: false,
      loopA: 0,
      loopB: 8,
      useVideo: false,
    });
  clockRef.current = { playing, loop, loopA, loopB, useVideo };
  const notify = (message: string) => {
    setToast(message);
  };
  const applyAnalysis = useCallback((a: Analysis) => {
    a = {
      ...a,
      beats: a.beats || [],
      waveform: a.waveform || [],
      warnings: a.warnings || [],
      settings: a.settings || defaultSettings,
    };
    if (a.id === "demo") {
      try {
        const saved = JSON.parse(
          localStorage.getItem("choridngo-demo-settings") || "null",
        );
        if (
          saved &&
          Number.isInteger(saved.transpose) &&
          Math.abs(saved.transpose) <= 12 &&
          Number.isInteger(saved.capo) &&
          saved.capo >= 0 &&
          saved.capo <= 12 &&
          Number.isFinite(saved.offset_ms) &&
          Math.abs(saved.offset_ms) <= 300000
        )
          a.settings = saved;
      } catch {}
    }
    setAnalysis(a);
    setSettings(a.settings);
    setTime(0);
    setDuration(a.duration);
    setLoopA(0);
    setLoopB(Math.min(8, a.duration));
    setPlaying(false);
    setLoading(false);
    setJob(null);
  }, []);
  const loadHistory = useCallback(async () => {
    try {
      setHistory(await api<HistoryItem[]>("/analyses"));
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);
  const loadAnalysis = useCallback(
    async (id: string) => {
      setLoading(true);
      setError("");
      try {
        const a = await api<Analysis>(
          id === "demo" ? "/demo" : "/analysis/" + id,
        );
        applyAnalysis(a);
        if (id !== "demo" && a.youtube_video_id) {
          setVideo({ video_id: a.youtube_video_id, title: a.title });
        }
        setUseVideo(false);
        window.history.replaceState(
          null,
          "",
          "/studio?" + (id === "demo" ? "demo=1" : "id=" + id),
        );
      } catch (e) {
        setError((e as Error).message);
        setLoading(false);
      }
    },
    [applyAnalysis],
  );
  const resolveVideo = useCallback(async (url: string) => {
    setLoading(true);
    setError("");
    try {
      const v = await api<Video>("/youtube/resolve", {
        method: "POST",
        body: JSON.stringify({ url }),
      });
      setVideo(v);
      setUseVideo(true);
      setAnalysis(null);
      setTime(0);
      setDuration(v.duration || 0);
      setSettings(defaultSettings);
      window.history.replaceState(
        null,
        "",
        "/studio?url=" + encodeURIComponent(url),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);
  const loadJob = useCallback(
    async (jobId: string) => {
      setLoading(true);
      setError("");
      try {
        const j = await api<Job>("/jobs/" + jobId);
        if (j.status === "completed") {
          await loadAnalysis(j.analysis_id);
          return;
        }
        setJob(j);
        setAnalysis(null);
        setUseVideo(false);
        setPlaying(false);
        setLoading(false);
        window.history.replaceState(null, "", "/studio?job=" + jobId);
      } catch (e) {
        setError((e as Error).message);
        setLoading(false);
      }
    },
    [loadAnalysis],
  );
  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    const query = new URLSearchParams(window.location.search);
    ensureSession()
      .then(async () => {
        if (query.has("url")) await resolveVideo(query.get("url")!);
        else if (query.has("id")) await loadAnalysis(query.get("id")!);
        else if (query.has("job")) await loadJob(query.get("job")!);
        else await loadAnalysis("demo");
        if (query.has("upload")) setModal("input");
        if (query.has("library")) {
          await loadHistory();
          setModal("library");
        }
      })
      .catch((e) => {
        setError(e.message);
        setLoading(false);
      });
  }, [loadAnalysis, resolveVideo, loadHistory, loadJob]);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(""), 4500);
    return () => clearTimeout(t);
  }, [toast]);
  useEffect(() => {
    if (!modal) return;
    const previous = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const dialog = document.querySelector<HTMLElement>('[role="dialog"]');
    const focusable = () =>
      Array.from(
        dialog?.querySelectorAll<HTMLElement>(
          'button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex="0"]',
        ) || [],
      );
    focusable()[0]?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setModal(null);
      }
      if (e.key === "Tab") {
        const elements = focusable();
        const first = elements[0],
          last = elements.at(-1);
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last?.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("keydown", key);
      document.body.style.overflow = previousOverflow;
      previous?.focus();
    };
  }, [modal]);
  useEffect(() => {
    if (!job || ["completed", "failed"].includes(job.status)) return;
    let stopped = false;
    const id = setInterval(async () => {
      try {
        const next = await api<Job>("/jobs/" + job.id);
        if (stopped) return;
        setJob(next);
        if (next.status === "completed") {
          await loadAnalysis(next.analysis_id);
          notify("Your analysis is ready. Let’s play.");
        }
      } catch (e) {
        if (!stopped) {
          setError((e as Error).message);
        }
      }
    }, 1500);
    return () => {
      stopped = true;
      clearInterval(id);
    };
  }, [job?.id, job?.status, loadAnalysis]);
  const seek = useCallback(
    (n: number) => {
      const max = useVideo
        ? yt.current?.getDuration() || duration
        : audio.current?.duration || duration;
      const v = Math.max(0, Math.min(n, max || n));
      if (useVideo) yt.current?.seek(v);
      else if (audio.current) audio.current.currentTime = v;
      setTime(v);
    },
    [duration, useVideo],
  );
  const toggle = useCallback(() => {
    if (useVideo) {
      if (playing) yt.current?.pause();
      else yt.current?.play();
    } else if (audio.current) {
      if (playing) audio.current.pause();
      else
        audio.current
          .play()
          .catch(() =>
            setError(
              "Playback could not start. Check the audio file and try again.",
            ),
          );
    }
  }, [playing, useVideo]);
  useEffect(() => {
    const timer = setInterval(() => {
      const c = clockRef.current;
      if (!c.playing && !c.useVideo) return;
      let t = c.useVideo
        ? yt.current?.getTime() || 0
        : audio.current?.currentTime || 0;
      const d = c.useVideo
        ? yt.current?.getDuration() || 0
        : audio.current?.duration || 0;
      if (
        c.playing &&
        c.loop &&
        c.loopB > c.loopA &&
        t >= c.loopB &&
        (c.useVideo
          ? Date.now() - lastLoopSeek.current > 1500
          : !audio.current?.seeking)
      ) {
        lastLoopSeek.current = Date.now();
        t = c.loopA;
        if (c.useVideo) yt.current?.seek(t);
        else if (audio.current) audio.current.currentTime = t;
      }
      setTime(t);
      if (Number.isFinite(d) && d > 0) setDuration(d);
    }, 60);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement;
      if (
        modal ||
        ["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(target.tagName) ||
        target.isContentEditable
      )
        return;
      if (e.code === "Space") {
        e.preventDefault();
        toggle();
      }
      if (e.code === "ArrowLeft") {
        e.preventDefault();
        seek(time - 5);
      }
      if (e.code === "ArrowRight") {
        e.preventDefault();
        seek(time + 5);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [modal, toggle, seek, time]);
  useEffect(() => {
    if (!useVideo && audio.current) {
      audio.current.playbackRate = rate;
      audio.current.preservesPitch = true;
    }
  }, [rate, useVideo]);
  const adjusted = analysisTime(time, settings.offset_ms),
    chords = analysis?.chords || [],
    lyrics = analysis?.lyrics.segments || [],
    ci = eventIndex(chords, adjusted),
    rawLi = eventIndex(lyrics, adjusted),
    li = rawLi >= 0 && lyrics[rawLi].alignment !== "estimated" ? rawLi : -1,
    current = ci >= 0 ? chords[ci] : null,
    next = ci >= 0 ? chords[ci + 1] : chords.find((c) => c.start > adjusted),
    labels = chordLabels(current?.chord || "N", settings);
  useEffect(() => {
    const node = chordNodes.current[ci];
    const parent = node?.parentElement;
    if (node && parent)
      parent.scrollTo({
        left:
          node.offsetLeft -
          parent.offsetLeft -
          parent.clientWidth / 2 +
          node.offsetWidth / 2,
        behavior: "smooth",
      });
  }, [ci, tab]);
  useEffect(() => {
    const node = lyricNodes.current[li],
      parent = node?.parentElement;
    if (node && parent)
      parent.scrollTo({
        top: node.offsetTop - parent.offsetTop - parent.clientHeight / 3,
        behavior: "smooth",
      });
  }, [li, tab]);
  useEffect(() => {
    const el = timeline.current;
    if (!el || !playing || !analysis) return;
    const left = (adjusted / analysis.duration) * (el.scrollWidth - 36);
    if (left > el.scrollLeft + el.clientWidth - 60 || left < el.scrollLeft + 20)
      el.scrollTo({
        left: Math.max(0, left - el.clientWidth / 3),
        behavior: "smooth",
      });
  }, [adjusted, playing, analysis]);
  const save = async () => {
    if (!analysis) return;
    try {
      if (analysis.id === "demo") {
        localStorage.setItem(
          "choridngo-demo-settings",
          JSON.stringify(settings),
        );
        notify("Demo preferences saved in this browser.");
      } else {
        const a = await api<Analysis>("/analysis/" + analysis.id + "/timing", {
          method: "PATCH",
          body: JSON.stringify(settings),
        });
        setAnalysis(a);
        notify("Practice settings saved.");
      }
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const beginUpload = (newJob: Job) => {
    setJob(newJob);
    setModal(null);
    setAnalysis(null);
    setLoading(false);
    setPlaying(false);
    audio.current?.pause();
    yt.current?.pause();
    setError("");
    window.history.replaceState(null, "", "/studio?job=" + newJob.id);
  };
  const retry = async () => {
    if (!job) return;
    try {
      setJob(await api<Job>("/jobs/" + job.id + "/retry", { method: "POST" }));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const isBusy = !!job && !["completed", "failed"].includes(job.status);
  const hasMedia = useVideo ? !!video : !!analysis;
  return (
    <div className="studio-shell">
      <aside className={"sidebar " + (menu ? "mobile-open" : "")}>
        <Brand />
        <button
          className="button primary new-analysis"
          onClick={() => {
            setModal("input");
            setMenu(false);
          }}
        >
          <Plus size={18} /> New analysis
        </button>
        <span className="nav-section">YOUR WORKSPACE</span>
        <button className="side-link selected" onClick={() => setMenu(false)}>
          <AudioLines size={18} /> Song studio{" "}
          <span className="nav-indicator" />
        </button>
        <button
          className="side-link"
          onClick={() => {
            loadHistory();
            setModal("library");
            setMenu(false);
          }}
        >
          <Library size={18} /> Your library
        </button>
        <button
          className="side-link"
          onClick={() => {
            loadAnalysis("demo");
            setMenu(false);
          }}
        >
          <Disc3 size={18} /> Explore the demo{" "}
          <span className="small-tag">FREE</span>
        </button>
        <div className="sidebar-practice">
          <span className="small-icon">
            <Guitar size={22} />
          </span>
          <h4>
            A little practice.
            <br />A lot of progress.
          </h4>
          <p>
            Take a breath. Pick a song.
            <br />
            Make it your own.
          </p>
          <button className="text-link" onClick={() => setModal("help")}>
            A few studio tips <ArrowRight size={14} />
          </button>
        </div>
        <div className="sidebar-bottom">
          <button className="side-link" onClick={() => setModal("help")}>
            <HelpCircle size={17} /> Help & shortcuts
          </button>
          <div className="private-profile">
            <span>YO</span>
            <div>
              <strong>Your workspace</strong>
              <p>
                <LockKeyhole size={10} /> Private · this browser
              </p>
            </div>
            <Check size={14} />
          </div>
        </div>
      </aside>
      <div className="studio-main">
        <header className="studio-header">
          <div className="breadcrumbs">
            <button
              className="icon-button mobile-menu"
              aria-label="Open navigation"
              onClick={() => setMenu(!menu)}
            >
              <Menu size={20} />
            </button>
            <span>Workspace</span>
            <ChevronRight size={13} />
            <strong>Song studio</strong>
          </div>
          <div className="header-right">
            <span className="private-badge">
              <LockKeyhole size={12} /> Private session
            </span>
            <Link href="/" className="icon-button" aria-label="Go to homepage">
              <ArrowLeft size={18} />
            </Link>
          </div>
        </header>
        <main className="workspace">
          <div className="workspace-heading">
            <div>
              <div className="eyebrow">LISTEN. LEARN. PLAY.</div>
              <h1>
                Your song studio<span>.</span>
              </h1>
              <p>A closer listen. A better way to play.</p>
            </div>
            <button
              className="button secondary"
              onClick={() => setModal("input")}
            >
              <Upload size={16} /> Add a song
            </button>
          </div>
          {error && (
            <div className="notice error" role="alert">
              <span>{error}</span>
              <button
                aria-label="Dismiss error"
                className="icon-button"
                onClick={() => setError("")}
              >
                <X size={16} />
              </button>
            </div>
          )}
          {analysis &&
            ["uncertain", "mixed_or_uncertain"].includes(
              analysis.classification.label,
            ) && (
              <div className="notice uncertainty" role="status">
                <Activity size={18} />
                <span>
                  {analysis.classification.message ||
                    "Music classification is uncertain. These chord estimates are provisional."}
                </span>
              </div>
            )}
          {isBusy && (
            <section className="processing-card" aria-live="polite">
              <LoaderCircle className="spin" size={26} />
              <div>
                <h3>{stageNames[job!.stage] || job!.stage}</h3>
                <p>
                  Listening carefully. You can keep this tab open while your
                  audio is processed.
                </p>
                <progress value={job!.progress} max="100" />
              </div>
              <strong>{job!.progress}%</strong>
            </section>
          )}
          {job?.status === "failed" && (
            <div className="notice error">
              <div>
                <strong>Analysis could not be completed</strong>
                <p>{job.error}</p>
              </div>
              {job.retryable && (
                <button className="button secondary" onClick={retry}>
                  <RotateCcw size={15} /> Retry analysis
                </button>
              )}
            </div>
          )}
          {loading && (
            <div className="loading-state">
              <LoaderCircle className="spin" />
              <p>Opening your workspace…</p>
            </div>
          )}
          {!loading && !isBusy && (
            <>
              <div className="workspace-grid">
                <section className="player-card panel">
                  <div className="panel-heading">
                    <span>
                      <Headphones size={16} /> THE LISTENING ROOM
                    </span>
                    <span
                      className={
                        analysis?.source === "demo" ? "tag purple" : "tag"
                      }
                    >
                      {analysis?.source === "demo"
                        ? "ORIGINAL DEMO"
                        : useVideo
                          ? "YOUTUBE"
                          : "YOUR RECORDING"}
                    </span>
                  </div>
                  {useVideo && video ? (
                    <YouTubePlayer
                      key={video.video_id}
                      ref={yt}
                      videoId={video.video_id}
                      onPlaying={setPlaying}
                    />
                  ) : (
                    <AlbumArt />
                  )}
                  <div className="track-info">
                    <div>
                      <h2>
                        {useVideo
                          ? video?.title || "YouTube video"
                          : analysis?.title || "Bring your next song"}
                      </h2>
                      <p>
                        {useVideo
                          ? video?.channel ||
                            video?.channel_title ||
                            "YouTube metadata unavailable"
                          : analysis?.source === "demo"
                            ? "Choridngo Sessions · Original instrumental"
                            : "Your private audio recording"}
                      </p>
                    </div>
                    {analysis && (
                      <button
                        className="icon-button"
                        aria-label="Export recording analysis"
                        onClick={() => setModal("export")}
                      >
                        <Ellipsis size={20} />
                      </button>
                    )}
                  </div>
                  {analysis && (
                    <div className="track-stats">
                      <div>
                        <span>EST. TEMPO</span>
                        <strong>
                          {analysis.tempo.bpm
                            ? Math.round(analysis.tempo.bpm)
                            : "—"}{" "}
                          <small>BPM</small>
                        </strong>
                      </div>
                      <div>
                        <span>
                          {settings.transpose ? "DISPLAY KEY" : "EST. KEY"}
                        </span>
                        <strong>
                          {analysis.key.label
                            ? transposeChord(
                                analysis.key.label,
                                settings.transpose,
                              )
                            : "Uncertain"}
                        </strong>
                      </div>
                      <div>
                        <span>DURATION</span>
                        <strong>{clock(analysis.duration)}</strong>
                      </div>
                    </div>
                  )}
                  <div className="player-progress">
                    <input
                      aria-label="Playback position"
                      type="range"
                      min="0"
                      max={duration || 1}
                      step="0.01"
                      value={Math.min(time, duration || 1)}
                      onChange={(e) => seek(+e.target.value)}
                      style={
                        {
                          "--progress": `${(time / (duration || 1)) * 100}%`,
                        } as React.CSSProperties
                      }
                    />
                    <div>
                      <span>{clock(time)}</span>
                      <span>{clock(duration)}</span>
                    </div>
                  </div>
                  <div className="transport">
                    <button
                      className={"icon-button " + (loop ? "is-on" : "")}
                      aria-label={
                        loop ? "Disable section loop" : "Enable section loop"
                      }
                      title="Loop selected section"
                      onClick={() => setLoop(!loop)}
                      disabled={!hasMedia}
                    >
                      <Loop size={18} />
                    </button>
                    <div>
                      <button
                        className="icon-button"
                        aria-label="Back five seconds"
                        onClick={() => seek(time - 5)}
                        disabled={!hasMedia}
                      >
                        <SkipBack size={20} />
                      </button>
                      <button
                        className="play-button"
                        aria-label={playing ? "Pause" : "Play"}
                        onClick={toggle}
                        disabled={!hasMedia}
                      >
                        {playing ? (
                          <Pause size={22} fill="currentColor" />
                        ) : (
                          <Play size={22} fill="currentColor" />
                        )}
                      </button>
                      <button
                        className="icon-button"
                        aria-label="Forward five seconds"
                        onClick={() => seek(time + 5)}
                        disabled={!hasMedia}
                      >
                        <SkipForward size={20} />
                      </button>
                    </div>
                    <button
                      className="speed-mini"
                      title="Change local playback speed"
                      onClick={() =>
                        !useVideo &&
                        setRate(rate === 1 ? 0.75 : rate === 0.75 ? 0.5 : 1)
                      }
                      disabled={useVideo}
                    >
                      {rate}×
                    </button>
                  </div>
                  {analysis?.youtube_video_id && (
                    <button
                      className="text-link source-toggle"
                      onClick={() => {
                        setPlaying(false);
                        audio.current?.pause();
                        yt.current?.pause();
                        setUseVideo(!useVideo);
                        setTime(0);
                      }}
                    >
                      <Link2 size={14} />
                      {useVideo
                        ? "Listen to uploaded audio"
                        : "Sync with linked YouTube video"}
                    </button>
                  )}
                  <div className="status-line">
                    <span className="live-dot" />
                    <span>
                      {analysis
                        ? "Ready for practice"
                        : video
                          ? "Video loaded · audio needed"
                          : "Add a recording to begin"}
                    </span>
                    <span>
                      <LockKeyhole size={11} /> Private
                    </span>
                  </div>
                </section>
                <section className="chords-card panel">
                  <div className="panel-heading">
                    <div className="panel-tabs">
                      <button
                        className={tab === "chords" ? "active" : ""}
                        onClick={() => setTab("chords")}
                      >
                        <Guitar size={16} /> Chords
                      </button>
                      <button
                        className={tab === "lyrics" ? "active" : ""}
                        onClick={() => setTab("lyrics")}
                      >
                        <Music2 size={16} /> Lyrics
                      </button>
                    </div>
                    <span className="sync-indicator">
                      <span className="live-dot" />
                      {playing ? "FOLLOWING PLAYBACK" : "SYNC READY"}
                    </span>
                  </div>
                  {analysis ? (
                    tab === "chords" ? (
                      <>
                        <div className="current-chord-area">
                          <div className="chord-focus">
                            <span className="tiny-label">
                              {settings.capo ? "GUITAR SHAPE" : "CURRENT CHORD"}
                            </span>
                            <div className="big-chord">
                              {labels.shape === "N" ? "—" : labels.shape}
                            </div>
                            <span className="chord-long-name">
                              {current
                                ? labels.shape === "N"
                                  ? "No chord / uncertain"
                                  : `${labels.shape} · ${settings.capo ? `capo ${settings.capo}` : "standard tuning"}`
                                : "Press play. Find your first chord."}
                            </span>
                            <div className="confidence">
                              <span
                                style={{
                                  width: `${(current?.confidence || 0) * 100}%`,
                                }}
                              />
                            </div>
                            <span className="confidence-text">
                              {current
                                ? analysis.source === "demo"
                                  ? "Known score annotation"
                                  : `${Math.round(current.confidence * 100)}% acoustic support`
                                : "Waiting for playback"}
                            </span>
                            {settings.capo > 0 && (
                              <span className="sounding-label">
                                Sounding chord: {labels.sounding}
                              </span>
                            )}
                          </div>
                          <div className="focus-diagram">
                            <ChordDiagram chord={labels.shape} />
                            <span>STANDARD · E A D G B e</span>
                          </div>
                          <div className="next-chord">
                            <span className="tiny-label">UP NEXT</span>
                            <strong>
                              {next
                                ? chordLabels(next.chord, settings).shape
                                : "—"}
                            </strong>
                            <span>
                              {next
                                ? `at ${clock(next.start + settings.offset_ms / 1000)}`
                                : "End of progression"}
                            </span>
                            <ArrowRight size={18} />
                          </div>
                        </div>
                        <div className="progression-heading">
                          <span>THE PROGRESSION</span>
                          <span>
                            {chords.length} chord segments{" "}
                            <button
                              className="icon-button"
                              aria-label="Correct chord labels and timing"
                              onClick={() => {
                                setEditIndex(Math.max(0, ci));
                                setModal("edit");
                              }}
                            >
                              <Pencil size={13} />
                            </button>
                          </span>
                        </div>
                        <div className="chord-strip">
                          {chords.map((c, i) => (
                            <button
                              key={i}
                              ref={(el) => {
                                chordNodes.current[i] = el;
                              }}
                              className={
                                "chord-tile " + (i === ci ? "active" : "")
                              }
                              onClick={() =>
                                seek(c.start + settings.offset_ms / 1000)
                              }
                              aria-label={`Seek to ${chordLabels(c.chord, settings).shape} at ${clock(c.start)}`}
                            >
                              <span>{clock(c.start)}</span>
                              <strong>
                                {chordLabels(c.chord, settings).shape}
                              </strong>
                              <span>{(c.end - c.start).toFixed(1)}s</span>
                            </button>
                          ))}
                        </div>
                        <div className="chord-footer">
                          <Sparkles size={14} />
                          <p>
                            {analysis.source === "demo"
                              ? "Known composition · hand-annotated demo chords"
                              : "Detected from your audio · estimates you can edit"}
                          </p>
                          <button
                            className="text-link"
                            onClick={() => {
                              setEditIndex(Math.max(0, ci));
                              setModal("edit");
                            }}
                          >
                            Edit <Pencil size={12} />
                          </button>
                        </div>
                      </>
                    ) : (
                      <div className="lyrics-view">
                        {lyrics.length ? (
                          <>
                            <div className="lyrics-toolbar">
                              <span>
                                {analysis.lyrics.language || "USER PROVIDED"} ·{" "}
                                {lyrics.length} phrases
                              </span>
                              <button
                                className="text-link"
                                onClick={() => setModal("edit")}
                              >
                                <Pencil size={13} /> Edit lyrics
                              </button>
                            </div>
                            {lyrics.some(
                              (l) => l.alignment === "estimated",
                            ) && (
                              <p className="lyrics-timing-note">
                                TXT timings are placeholders. Edit phrase times
                                to enable synchronized highlighting.
                              </p>
                            )}
                            <div className="lyric-scroll">
                              {lyrics.map((l, i) => (
                                <button
                                  ref={(el) => {
                                    lyricNodes.current[i] = el;
                                  }}
                                  className={
                                    "lyric-line " + (li === i ? "active" : "")
                                  }
                                  key={i}
                                  onClick={() =>
                                    seek(l.start + settings.offset_ms / 1000)
                                  }
                                >
                                  <span>{clock(l.start)}</span>
                                  <p dir="auto">
                                    {l.words?.length
                                      ? l.words.map((w, j) => (
                                          <span
                                            key={j}
                                            className={
                                              adjusted >= w.start &&
                                              adjusted < w.end &&
                                              (w.confidence ?? 1) >= 0.5
                                                ? "active-word"
                                                : ""
                                            }
                                          >
                                            {w.word}{" "}
                                          </span>
                                        ))
                                      : l.text}
                                  </p>
                                </button>
                              ))}
                            </div>
                          </>
                        ) : (
                          <div className="empty-lyrics">
                            <span className="empty-icon">
                              <Music2 size={27} />
                            </span>
                            <h3>
                              {analysis.lyrics.status === "instrumental"
                                ? "Just the music."
                                : ["disabled", "not_requested"].includes(
                                      analysis.lyrics.status,
                                    )
                                  ? "Bring words to the music."
                                  : "No synchronized lyrics yet."}
                            </h3>
                            <p>
                              {analysis.lyrics.message ||
                                "Import authorized LRC or SRT lyrics, or add and time your own words."}
                            </p>
                            <button
                              className="button secondary"
                              onClick={() => setModal("edit")}
                            >
                              <Upload size={15} /> Add your lyrics
                            </button>
                          </div>
                        )}
                      </div>
                    )
                  ) : (
                    <div className="empty-analysis">
                      <span className="empty-icon">
                        <Waveform size={30} />
                      </span>
                      <span className="tiny-label">
                        LET&apos;S FIND THE CHORDS
                      </span>
                      <h3>Your music goes here.</h3>
                      <p>
                        {video
                          ? "Video loaded. To analyze the chords and lyrics, upload an audio recording you have permission to use."
                          : "Upload an authorized recording to see its real chord progression and musical analysis."}
                      </p>
                      <button
                        className="button primary"
                        onClick={() => setModal("input")}
                      >
                        <Upload size={16} /> Upload audio
                      </button>
                      {video?.metadata_message && (
                        <small>{video.metadata_message}</small>
                      )}
                    </div>
                  )}
                </section>
              </div>
              {analysis && (
                <section className="timeline-panel panel">
                  <div className="panel-heading">
                    <span>
                      <Waveform size={16} /> THE WHOLE PICTURE
                    </span>
                    <div>
                      <span className="timeline-legend">
                        <i /> Chord changes
                      </span>
                      <button
                        className="icon-button"
                        aria-label="Show timing editor"
                        onClick={() => {
                          setEditIndex(Math.max(0, ci));
                          setModal("edit");
                        }}
                      >
                        <SlidersHorizontal size={15} />
                      </button>
                    </div>
                  </div>
                  <div className="timeline-scroll" ref={timeline}>
                    <div
                      className="timeline-inner"
                      style={{
                        width: `${Math.max(780, analysis.duration * 14)}px`,
                      }}
                    >
                      <div className="ruler">
                        {Array.from(
                          { length: Math.ceil(analysis.duration / 4) + 1 },
                          (_, i) => (
                            <span
                              key={i}
                              style={{
                                left: `${((i * 4) / analysis.duration) * 100}%`,
                              }}
                            >
                              {clock(i * 4)}
                            </span>
                          ),
                        )}
                      </div>
                      <div className="timeline-chords">
                        {chords.map((c, i) => (
                          <button
                            key={i}
                            style={{
                              left: `${(c.start / analysis.duration) * 100}%`,
                              width: `${((c.end - c.start) / analysis.duration) * 100}%`,
                            }}
                            className={
                              "timeline-chord quality-" +
                              (c.chord.includes("m") ? "minor" : "major") +
                              (i === ci ? " active" : "")
                            }
                            onClick={() =>
                              seek(c.start + settings.offset_ms / 1000)
                            }
                            title={`${c.chord}: ${c.start.toFixed(2)}–${c.end.toFixed(2)}s, ${Math.round(c.confidence * 100)}%`}
                          >
                            <strong>
                              {chordLabels(c.chord, settings).shape}
                            </strong>
                          </button>
                        ))}
                      </div>
                      <div
                        className="waveform-track"
                        onClick={(e) => {
                          const rect = e.currentTarget.getBoundingClientRect();
                          seek(
                            ((e.clientX - rect.left) / rect.width) *
                              analysis.duration +
                              settings.offset_ms / 1000,
                          );
                        }}
                      >
                        <svg
                          viewBox="0 0 1000 55"
                          preserveAspectRatio="none"
                          role="img"
                          aria-label="Audio amplitude waveform"
                        >
                          {analysis.waveform.map((n, i) => (
                            <line
                              key={i}
                              x1={(i / analysis.waveform.length) * 1000}
                              x2={(i / analysis.waveform.length) * 1000}
                              y1={27.5 - Math.max(0.02, n) * 24}
                              y2={27.5 + Math.max(0.02, n) * 24}
                              stroke={
                                i / analysis.waveform.length <=
                                adjusted / analysis.duration
                                  ? "#aa92f6"
                                  : "#49405f"
                              }
                              strokeWidth={Math.max(
                                1,
                                700 / analysis.waveform.length,
                              )}
                            />
                          ))}
                        </svg>
                        {analysis.beats.map((b, i) => (
                          <i
                            className="beat-marker"
                            key={i}
                            style={{
                              left: `${(b / analysis.duration) * 100}%`,
                            }}
                          />
                        ))}
                      </div>
                      {adjusted >= 0 && adjusted <= analysis.duration && (
                        <div
                          className="timeline-playhead"
                          style={{
                            left: `${(adjusted / analysis.duration) * 100}%`,
                          }}
                        >
                          <span />
                        </div>
                      )}
                    </div>
                  </div>
                  <div className="timeline-footer">
                    <span>Click a chord or waveform to seek</span>
                    <span>
                      {clock(adjusted)} / {clock(analysis.duration)}{" "}
                      <span className="subtle">
                        · {analysis.beats.length} estimated beats
                      </span>
                    </span>
                  </div>
                </section>
              )}
              {analysis && (
                <section className="practice-panel panel">
                  <div className="practice-title">
                    <Settings2 size={17} />
                    <span>MAKE IT YOURS</span>
                  </div>
                  <div className="practice-controls">
                    <div className="practice-control">
                      <label>
                        Transpose <span>semitones</span>
                      </label>
                      <div className="stepper">
                        <button
                          aria-label="Transpose down"
                          disabled={settings.transpose <= -12}
                          onClick={() =>
                            setSettings({
                              ...settings,
                              transpose: settings.transpose - 1,
                            })
                          }
                        >
                          <Minus size={15} />
                        </button>
                        <strong>
                          {settings.transpose > 0 ? "+" : ""}
                          {settings.transpose}
                        </strong>
                        <button
                          aria-label="Transpose up"
                          disabled={settings.transpose >= 12}
                          onClick={() =>
                            setSettings({
                              ...settings,
                              transpose: settings.transpose + 1,
                            })
                          }
                        >
                          <Plus size={15} />
                        </button>
                      </div>
                    </div>
                    <div className="practice-control">
                      <label htmlFor="capo">
                        Capo <span>fret</span>
                      </label>
                      <select
                        id="capo"
                        aria-label="Capo"
                        value={settings.capo}
                        onChange={(e) =>
                          setSettings({ ...settings, capo: +e.target.value })
                        }
                      >
                        {Array.from({ length: 13 }, (_, i) => (
                          <option value={i} key={i}>
                            {i === 0 ? "No capo" : `Fret ${i}`}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="practice-control">
                      <label htmlFor="speed">
                        Playback speed{" "}
                        <span>
                          {useVideo ? "local audio only" : "preserves pitch"}
                        </span>
                      </label>
                      <select
                        id="speed"
                        value={rate}
                        disabled={useVideo}
                        onChange={(e) => setRate(+e.target.value)}
                      >
                        {[0.5, 0.75, 1, 1.25, 1.5].map((n) => (
                          <option key={n} value={n}>
                            {n}× {n === 1 ? "Normal" : ""}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="practice-control">
                      <label htmlFor="offset">
                        Sync offset <span>positive = delay chords</span>
                      </label>
                      <div className="unit-input">
                        <input
                          id="offset"
                          type="number"
                          step="50"
                          min="-300000"
                          max="300000"
                          value={settings.offset_ms}
                          onChange={(e) =>
                            setSettings({
                              ...settings,
                              offset_ms: Math.max(
                                -300000,
                                Math.min(300000, +e.target.value),
                              ),
                            })
                          }
                        />
                        <span>ms</span>
                      </div>
                    </div>
                    <div className="practice-control loop-control">
                      <label>
                        <button
                          className={"loop-label " + (loop ? "is-on" : "")}
                          onClick={() => setLoop(!loop)}
                        >
                          <Loop size={13} /> Loop section
                        </button>
                        <span>{loop ? "on" : "off"}</span>
                      </label>
                      <div className="loop-inputs">
                        <input
                          aria-label="Loop start in seconds"
                          type="number"
                          step=".1"
                          min="0"
                          max={Math.max(0, loopB - 0.1)}
                          value={loopA}
                          onChange={(e) =>
                            setLoopA(
                              Math.max(
                                0,
                                Math.min(+e.target.value, loopB - 0.1),
                              ),
                            )
                          }
                        />
                        <span>→</span>
                        <input
                          aria-label="Loop end in seconds"
                          type="number"
                          step=".1"
                          min={loopA + 0.1}
                          max={duration}
                          value={loopB}
                          onChange={(e) =>
                            setLoopB(
                              Math.max(
                                loopA + 0.1,
                                Math.min(+e.target.value, duration),
                              ),
                            )
                          }
                        />
                        <button
                          title="Set loop start to playhead"
                          aria-label="Set loop start to playhead"
                          onClick={() => {
                            setLoopA(Math.min(time, duration - 0.1));
                            setLoopB(
                              Math.min(duration, Math.max(time + 0.1, loopB)),
                            );
                          }}
                        >
                          A
                        </button>
                        <button
                          title="Set loop end to playhead"
                          aria-label="Set loop end to playhead"
                          onClick={() =>
                            setLoopB(
                              Math.min(duration, Math.max(loopA + 0.1, time)),
                            )
                          }
                        >
                          B
                        </button>
                      </div>
                    </div>
                  </div>
                  <div className="practice-footer">
                    <span>
                      <Headphones size={14} />
                      {settings.transpose !== 0
                        ? "Transposition changes chord labels and shapes; the recording stays at its original pitch."
                        : "A good song deserves another listen."}
                    </span>
                    <div>
                      <button
                        className="button ghost"
                        onClick={() => {
                          setSettings(defaultSettings);
                          setRate(1);
                          setLoop(false);
                        }}
                      >
                        <RotateCcw size={14} /> Reset
                      </button>
                      <button
                        className="button secondary"
                        onClick={() => setModal("export")}
                      >
                        <ArrowDownToLine size={15} /> Export
                      </button>
                      <button className="button primary" onClick={save}>
                        <Save size={15} /> Save settings
                      </button>
                    </div>
                  </div>
                </section>
              )}
              {analysis && analysis.warnings.length > 0 && (
                <details className="analysis-notes">
                  <summary>
                    <Activity size={14} /> About this analysis · confidence &
                    limitations <ChevronDown size={14} />
                  </summary>
                  <ul>
                    {analysis.warnings.map((w, i) => (
                      <li key={i}>{w}</li>
                    ))}
                  </ul>
                  <p>
                    {analysis.classification.message} Method:{" "}
                    {analysis.method ||
                      analysis.classification.method ||
                      "Audio signal processing baseline"}
                    .
                  </p>
                </details>
              )}
              <div className="workspace-footnote">
                <span>
                  <LockKeyhole size={11} /> Your recordings are stored privately
                  for this browser workspace.
                </span>
                <span>
                  <span className="keycap">space</span> Play / pause{" "}
                  <span className="keycap">← →</span> Seek 5s
                </span>
              </div>
            </>
          )}
        </main>
      </div>
      {analysis && !useVideo && (
        <audio
          ref={audio}
          src={analysis.audio_url}
          preload="metadata"
          onLoadedMetadata={() => {
            if (audio.current) {
              setDuration(audio.current.duration);
              audio.current.playbackRate = rate;
            }
          }}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
          onSeeked={() => setTime(audio.current?.currentTime || 0)}
          onError={() =>
            setError(
              "The audio could not be loaded. Your session may have expired, or the file may have been removed.",
            )
          }
        />
      )}
      {toast && (
        <div className="toast" role="status">
          <Check size={17} />
          {toast}
        </div>
      )}
      {modal && (
        <div
          className="modal-backdrop"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setModal(null);
          }}
        >
          <div
            className={"modal " + (modal === "edit" ? "wide" : "")}
            role="dialog"
            aria-modal="true"
            aria-label={
              modal === "input"
                ? "Add a song"
                : modal === "library"
                  ? "Your library"
                  : modal === "export"
                    ? "Export analysis"
                    : modal === "edit"
                      ? "Edit analysis"
                      : "Studio help"
            }
          >
            <button
              className="modal-close icon-button"
              aria-label="Close dialog"
              onClick={() => setModal(null)}
            >
              <X size={21} />
            </button>
            {modal === "input" && (
              <InputPanel
                videoId={video?.video_id}
                onVideo={async (url) => {
                  setModal(null);
                  await resolveVideo(url);
                }}
                onUpload={beginUpload}
              />
            )}
            {modal === "library" && (
              <>
                <span className="eyebrow">YOUR PRIVATE COLLECTION</span>
                <h2>
                  Your library<span>.</span>
                </h2>
                <p>
                  Saved analyses belong to this browser session. Keep the
                  session cookie to return to them.
                </p>
                <div className="library-list">
                  {history.length ? (
                    history.map((a) => (
                      <div key={a.id}>
                        <button
                          onClick={() => {
                            setModal(null);
                            if (a.status === "completed" || !a.job_id)
                              loadAnalysis(a.id);
                            else loadJob(a.job_id);
                          }}
                        >
                          <span className="recent-icon">
                            <Music2 size={20} />
                          </span>
                          <span>
                            <strong>{a.title}</strong>
                            <small>
                              {a.status === "completed"
                                ? clock(a.duration || 0)
                                : a.status}{" "}
                              ·{" "}
                              {a.created_at
                                ? new Date(a.created_at).toLocaleDateString()
                                : "Private analysis"}
                            </small>
                          </span>
                          <ArrowRight size={17} />
                        </button>
                        <button
                          className="icon-button delete"
                          aria-label={"Delete " + a.title}
                          onClick={async () => {
                            try {
                              await api("/analysis/" + a.id, {
                                method: "DELETE",
                              });
                              await loadHistory();
                              notify("Analysis and private recording deleted.");
                            } catch (e) {
                              setError((e as Error).message);
                            }
                          }}
                        >
                          <Trash2 size={16} />
                        </button>
                      </div>
                    ))
                  ) : (
                    <div className="empty-library">
                      <Library size={32} />
                      <h3>A few good songs belong here.</h3>
                      <p>
                        Upload your first recording. Completed analyses are
                        saved automatically.
                      </p>
                      <button
                        className="button primary"
                        onClick={() => setModal("input")}
                      >
                        Add a song <Plus size={16} />
                      </button>
                    </div>
                  )}
                </div>
              </>
            )}
            {modal === "export" && analysis && (
              <>
                <span className="eyebrow">TAKE IT WITH YOU</span>
                <h2>
                  Export your session<span>.</span>
                </h2>
                <p>
                  Chord exports preserve source timestamps. The current
                  transposition and capo settings are included in JSON.
                </p>
                <div className="export-options">
                  {[
                    {
                      format: "json",
                      title: "Analysis JSON",
                      text: "Chords, lyrics, confidence, beats, and preferences.",
                    },
                    {
                      format: "csv",
                      title: "Chord timeline CSV",
                      text: "Timestamps and chord labels for your spreadsheet.",
                    },
                    {
                      format: "txt",
                      title: "Practice chord sheet",
                      text: "A simple, printable text document.",
                    },
                  ].map((f) => (
                    <button
                      key={f.format}
                      onClick={() => {
                        if (analysis.id !== "demo") {
                          window.location.href = `/api/analysis/${analysis.id}/export?format=${f.format}`;
                          return;
                        }
                        const display_chords = chords.map((c) => ({
                          ...c,
                          sounding_chord: chordLabels(c.chord, settings)
                            .sounding,
                          shape_chord: chordLabels(c.chord, settings).shape,
                          playback_start: c.start + settings.offset_ms / 1000,
                          playback_end: c.end + settings.offset_ms / 1000,
                        }));
                        const content =
                          f.format === "json"
                            ? JSON.stringify(
                                { ...analysis, settings, display_chords },
                                null,
                                2,
                              )
                            : f.format === "csv"
                              ? "start,end,chord,confidence,sounding_chord,shape_chord,playback_start,playback_end\n" +
                                display_chords
                                  .map(
                                    (c) =>
                                      `${c.start},${c.end},${c.chord},${c.confidence},${c.sounding_chord},${c.shape_chord},${c.playback_start},${c.playback_end}`,
                                  )
                                  .join("\n")
                              : `${analysis.title}\nOriginal demo · CC0\nTranspose: ${settings.transpose} · Capo: ${settings.capo}\n\n` +
                                chords
                                  .map(
                                    (c) =>
                                      `${clock(c.start)}  ${chordLabels(c.chord, settings).shape}${settings.capo ? ` (sounds ${chordLabels(c.chord, settings).sounding})` : ""}`,
                                  )
                                  .join("\n");
                        const url = URL.createObjectURL(
                          new Blob([content], {
                            type:
                              f.format === "json"
                                ? "application/json"
                                : "text/plain",
                          }),
                        );
                        const a = document.createElement("a");
                        a.href = url;
                        a.download = `choridngo-demo.${f.format}`;
                        a.click();
                        setTimeout(() => URL.revokeObjectURL(url), 1000);
                      }}
                    >
                      <FileAudio size={22} />
                      <span>
                        <strong>{f.title}</strong>
                        <small>{f.text}</small>
                      </span>
                      <ArrowDownToLine size={18} />
                    </button>
                  ))}
                </div>
                <p className="fine-print">
                  <LockKeyhole size={12} /> Only share recordings and lyrics you
                  have rights to share.
                </p>
              </>
            )}
            {modal === "edit" && analysis && (
              <CorrectionEditor
                analysis={analysis}
                index={editIndex}
                onChange={(a) => {
                  setAnalysis(a);
                  notify(
                    a.source === "demo"
                      ? "Demo edits applied for this session."
                      : "Corrections saved.",
                  );
                }}
              />
            )}
            {modal === "help" && (
              <>
                <span className="eyebrow">A FEW GOOD SHORTCUTS</span>
                <h2>
                  Find your flow<span>.</span>
                </h2>
                <div className="help-list">
                  <p>
                    <span className="keycap">space</span>
                    <span>Play or pause, outside form fields.</span>
                  </p>
                  <p>
                    <span className="keycap">← →</span>
                    <span>Jump back or forward five seconds.</span>
                  </p>
                  <p>
                    <Loop size={18} />
                    <span>
                      Set loop points in seconds, or press A / B beside the loop
                      inputs to use the current playhead.
                    </span>
                  </p>
                  <p>
                    <Guitar size={18} />
                    <span>
                      Transpose changes the sounding chord labels. A capo
                      subtracts its fret count to find the guitar shape. The
                      recording&apos;s pitch stays unchanged.
                    </span>
                  </p>
                  <p>
                    <Clock3 size={18} />
                    <span>
                      Positive sync offset delays the annotation. If a video has
                      a two-second intro before your uploaded audio begins, use
                      +2000 ms.
                    </span>
                  </p>
                  <p>
                    <Pencil size={18} />
                    <span>
                      Chord recognition is an estimate. Use Edit to correct
                      labels and timestamps. TXT lyrics need manual timing; LRC
                      and SRT preserve their timings.
                    </span>
                  </p>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function InputPanel({
  videoId,
  onVideo,
  onUpload,
}: {
  videoId?: string;
  onVideo: (url: string) => Promise<void>;
  onUpload: (job: Job) => void;
}) {
  const [url, setUrl] = useState(""),
    [file, setFile] = useState<File | null>(null),
    [title, setTitle] = useState(""),
    [rights, setRights] = useState(false),
    [transcribe, setTranscribe] = useState(false),
    [language, setLanguage] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [uploadProgress, setUploadProgress] = useState<number | null>(null),
    [session, setSession] = useState<SessionInfo | null>(null);
  useEffect(() => {
    ensureSession()
      .then(setSession)
      .catch((e) => setError(e.message));
  }, []);
  async function upload(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    if (file.size > (session?.max_upload_mb || 100) * 1024 * 1024) {
      setError(
        `Please choose an audio file smaller than ${session?.max_upload_mb || 100} MB.`,
      );
      return;
    }
    setBusy(true);
    setError("");
    setUploadProgress(null);
    try {
      await ensureSession();
      onUpload(
        await uploadAudio(
          file,
          {
            title: title || file.name.replace(/\.[^.]+$/, ""),
            rights_confirmed: rights,
            transcribe,
            language: language || undefined,
            youtube_video_id: videoId,
          },
          setUploadProgress,
        ),
      );
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <>
      <span className="eyebrow">EVERY SONG IS A NEW START</span>
      <h2>
        Bring your music<span>.</span>
      </h2>
      <p>
        Open a video, or analyze an audio recording you have permission to
        process.
      </p>
      <form
        className="modal-url"
        onSubmit={(e) => {
          e.preventDefault();
          onVideo(url);
        }}
      >
        <label htmlFor="video-url">YouTube video</label>
        <div>
          <input
            id="video-url"
            type="url"
            placeholder="https://www.youtube.com/watch?v=…"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            required
          />
          <button type="submit" className="button secondary" disabled={busy}>
            Load <ArrowRight size={15} />
          </button>
        </div>
      </form>
      <div className="or-divider">
        <span />
        OR UPLOAD YOUR AUDIO
        <span />
      </div>
      <form onSubmit={upload}>
        <label
          className={"file-drop " + (file ? "has-file" : "")}
          htmlFor="audio-file"
        >
          <span className="empty-icon">
            <Upload size={24} />
          </span>
          <strong>{file ? file.name : "Choose an audio recording"}</strong>
          <span>
            {file
              ? `${(file.size / 1024 / 1024).toFixed(1)} MB · click to replace`
              : `MP3, WAV, FLAC, M4A, OGG · up to ${session?.max_upload_mb || 100} MB / ${clock(session?.max_duration_seconds || 1200)}`}
          </span>
          <input
            id="audio-file"
            type="file"
            accept=".mp3,.wav,.flac,.m4a,.ogg,audio/*"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
            required
            disabled={busy}
          />
        </label>
        <label className="form-label" htmlFor="song-title">
          Song title <span>optional</span>
        </label>
        <input
          className="full-input"
          id="song-title"
          maxLength={200}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder={
            file?.name.replace(/\.[^.]+$/, "") || "Give this session a name"
          }
        />
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={rights}
            onChange={(e) => setRights(e.target.checked)}
            required
          />
          <span>
            I own this recording or have permission to analyze it and transcribe
            its lyrics.
          </span>
        </label>
        <div className="transcription-option">
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={transcribe}
              onChange={(e) => setTranscribe(e.target.checked)}
            />
            <span>
              Transcribe vocals{" "}
              <small>Requires the optional Whisper model on the server.</small>
            </span>
          </label>
          {transcribe && (
            <select
              aria-label="Transcription language"
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
            >
              <option value="">Auto-detect</option>
              <option value="en">English</option>
              <option value="fr">French</option>
              <option value="ar">Arabic</option>
            </select>
          )}
        </div>
        {videoId && (
          <p className="fine-print">
            This recording will be linked to your loaded video. Matching is
            manual; adjust the offset after analysis.
          </p>
        )}
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <button
          type="submit"
          className="button primary full-button"
          disabled={!file || !rights || busy}
        >
          {busy ? (
            <>
              <LoaderCircle size={17} className="spin" />{" "}
              {uploadProgress === null
                ? "Authorizing upload…"
                : uploadProgress < 100
                  ? `Uploading recording ${uploadProgress}%`
                  : "Finalizing upload…"}
            </>
          ) : (
            <>
              <Sparkles size={17} /> Analyze audio
            </>
          )}
        </button>
        <p className="fine-print">
          <LockKeyhole size={12} /> YouTube audio is never extracted. Your
          uploads stay private.
        </p>
      </form>
    </>
  );
}

function CorrectionEditor({
  analysis,
  index,
  onChange,
}: {
  analysis: Analysis;
  index: number;
  onChange: (a: Analysis) => void;
}) {
  const [mode, setMode] = useState<"chords" | "lyrics">("chords"),
    [chords, setChords] = useState<Chord[]>(
      analysis.chords.map((c) => ({ ...c })),
    ),
    [lyrics, setLyrics] = useState<Lyric[]>(
      analysis.lyrics.segments.map((l) => ({ ...l })),
    ),
    [selected, setSelected] = useState(
      Math.min(index, Math.max(0, analysis.chords.length - 1)),
    ),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [authorized, setAuthorized] = useState(false);
  const event = chords[selected];
  async function save() {
    setError("");
    if (
      !validTimeline(chords, analysis.duration) ||
      !validTimeline(lyrics, analysis.duration)
    ) {
      setError(
        "Times must be within the recording, end after start, and appear in order without overlaps.",
      );
      return;
    }
    setBusy(true);
    try {
      if (analysis.id === "demo") {
        onChange({
          ...analysis,
          chords,
          lyrics: {
            ...analysis.lyrics,
            status: lyrics.length ? "provided" : analysis.lyrics.status,
            segments: lyrics,
          },
        });
      } else
        onChange(
          await api<Analysis>("/analysis/" + analysis.id + "/corrections", {
            method: "PATCH",
            body: JSON.stringify({ chords, lyrics }),
          }),
        );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function importLyrics(file: File) {
    setError("");
    if (!authorized) {
      setError("Please confirm that you have permission to use these lyrics.");
      return;
    }
    if (analysis.id === "demo") {
      setError(
        "Import is available for uploaded recordings. You can add demo phrases manually below.",
      );
      return;
    }
    const data = new FormData();
    data.set("file", file);
    data.set("rights_confirmed", "true");
    try {
      const a = await api<Analysis>("/analysis/" + analysis.id + "/lyrics", {
        method: "POST",
        body: data,
      });
      setLyrics(a.lyrics.segments);
      onChange(a);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <>
      <span className="eyebrow">TRUST YOUR EARS</span>
      <h2>
        Fine-tune the session<span>.</span>
      </h2>
      <p>
        Correct the original concert-pitch chord labels and recording-relative
        timestamps. Your capo and transposition are applied afterward.
      </p>
      <div className="editor-tabs">
        <button
          className={mode === "chords" ? "active" : ""}
          onClick={() => setMode("chords")}
        >
          <Guitar size={16} /> Chords
        </button>
        <button
          className={mode === "lyrics" ? "active" : ""}
          onClick={() => setMode("lyrics")}
        >
          <Music2 size={16} /> Lyrics & timing
        </button>
      </div>
      {mode === "chords" ? (
        <div className="chord-editor">
          <label className="form-label" htmlFor="segment">
            Choose a segment
          </label>
          <select
            id="segment"
            className="full-input"
            value={selected}
            onChange={(e) => setSelected(+e.target.value)}
          >
            {chords.map((c, i) => (
              <option key={i} value={i}>
                {clock(c.start)} – {clock(c.end)} · {c.chord}
              </option>
            ))}
          </select>
          {event && (
            <div className="editor-fields">
              <label>
                Chord label
                <select
                  value={event.chord}
                  onChange={(e) =>
                    setChords(
                      chords.map((c, i) =>
                        i === selected
                          ? { ...c, chord: e.target.value, confidence: 1 }
                          : c,
                      ),
                    )
                  }
                >
                  <option>N</option>
                  {NOTES.flatMap((n) =>
                    QUALITIES.map((q) => <option key={n + q}>{n + q}</option>),
                  )}
                </select>
              </label>
              <label>
                Start (seconds)
                <input
                  type="number"
                  min="0"
                  max={analysis.duration}
                  step=".01"
                  value={event.start}
                  onChange={(e) =>
                    setChords(
                      chords.map((c, i) =>
                        i === selected ? { ...c, start: +e.target.value } : c,
                      ),
                    )
                  }
                />
              </label>
              <label>
                End (seconds)
                <input
                  type="number"
                  min="0"
                  max={analysis.duration}
                  step=".01"
                  value={event.end}
                  onChange={(e) =>
                    setChords(
                      chords.map((c, i) =>
                        i === selected ? { ...c, end: +e.target.value } : c,
                      ),
                    )
                  }
                />
              </label>
            </div>
          )}
        </div>
      ) : (
        <div className="lyric-editor">
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={authorized}
              onChange={(e) => setAuthorized(e.target.checked)}
            />
            <span>I have permission to use these lyrics.</span>
          </label>
          <label className="button secondary import-lyrics">
            <Upload size={15} /> Import TXT, LRC, or SRT
            <input
              type="file"
              accept=".txt,.lrc,.srt"
              disabled={!authorized}
              onChange={(e) => {
                if (e.target.files?.[0]) importLyrics(e.target.files[0]);
              }}
            />
          </label>
          <p className="fine-print">
            TXT timings are evenly spaced placeholders. Set each phrase&apos;s
            actual start and end before using live highlighting.
          </p>
          <div className="lyric-edit-list">
            {lyrics.map((l, i) => (
              <div key={i}>
                <input
                  aria-label={`Phrase ${i + 1} start seconds`}
                  type="number"
                  step=".01"
                  value={l.start}
                  onChange={(e) =>
                    setLyrics(
                      lyrics.map((s, j) =>
                        j === i
                          ? {
                              ...s,
                              start: +e.target.value,
                              words: undefined,
                              alignment: "user",
                            }
                          : s,
                      ),
                    )
                  }
                />
                <input
                  aria-label={`Phrase ${i + 1} end seconds`}
                  type="number"
                  step=".01"
                  value={l.end}
                  onChange={(e) =>
                    setLyrics(
                      lyrics.map((s, j) =>
                        j === i
                          ? {
                              ...s,
                              end: +e.target.value,
                              words: undefined,
                              alignment: "user",
                            }
                          : s,
                      ),
                    )
                  }
                />
                <input
                  dir="auto"
                  aria-label={`Phrase ${i + 1} text`}
                  value={l.text}
                  onChange={(e) =>
                    setLyrics(
                      lyrics.map((s, j) =>
                        j === i
                          ? { ...s, text: e.target.value, words: undefined }
                          : s,
                      ),
                    )
                  }
                />
                <button
                  className="icon-button"
                  aria-label={`Remove phrase ${i + 1}`}
                  onClick={() => setLyrics(lyrics.filter((_, j) => j !== i))}
                >
                  <X size={15} />
                </button>
              </div>
            ))}
          </div>
          <button
            className="text-link"
            onClick={() => {
              const start = lyrics.at(-1)?.end || 0;
              if (start >= analysis.duration) {
                setError("There is no remaining time for another phrase.");
                return;
              }
              setLyrics([
                ...lyrics,
                {
                  start,
                  end: Math.min(analysis.duration, start + 2),
                  text: "",
                  confidence: 1,
                  alignment: "user",
                },
              ]);
            }}
          >
            <Plus size={14} /> Add a phrase
          </button>
        </div>
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="editor-footer">
        <span className="fine-print">
          {analysis.source === "demo"
            ? "Demo edits last for this studio session."
            : "Edits stay private and replace the saved annotations."}
        </span>
        <button className="button primary" onClick={save} disabled={busy}>
          {busy ? (
            <LoaderCircle size={15} className="spin" />
          ) : (
            <Save size={15} />
          )}{" "}
          Save corrections
        </button>
      </div>
    </>
  );
}
