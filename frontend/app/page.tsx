"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  AudioLines,
  Check,
  ChevronRight,
  Clock3,
  FileAudio,
  Guitar,
  Headphones,
  Link2,
  LockKeyhole,
  Music2,
  Play,
  Sparkles,
  Upload,
  Waves as Waveform,
} from "lucide-react";
import { Brand } from "@/components/Brand";
import { AlbumArt } from "@/components/AlbumArt";
import { ChordDiagram } from "@/components/ChordDiagram";
import { api, ensureSession } from "@/lib/api";
import { clock } from "@/lib/music";
import type { HistoryItem } from "@/lib/types";
export default function Home() {
  const [url, setUrl] = useState("");
  const [history, setHistory] = useState<HistoryItem[]>([]);
  useEffect(() => {
    ensureSession()
      .then(() => api<HistoryItem[]>("/analyses"))
      .then((data) => setHistory(data.filter((a) => a.status === "completed")))
      .catch(() => {});
  }, []);
  return (
    <div className="home">
      <header className="home-nav">
        <Brand />
        <nav>
          <a href="#how-it-works">How it works</a>
          <a href="#features">The toolkit</a>
          <Link href="/studio?library=1">Your library</Link>
        </nav>
        <Link href="/studio" className="button ghost">
          Open studio <ArrowRight size={16} />
        </Link>
      </header>
      <main>
        <section className="hero">
          <div className="hero-copy">
            <div className="eyebrow">
              <span className="live-dot" /> LESS GUESSING. MORE PLAYING.
            </div>
            <h1>
              Turn music
              <br />
              into <span>chords.</span>
            </h1>
            <p className="hero-description">
              Find your way into any song. Discover the chords, follow the
              music, and make it your own.
            </p>
            <form
              className="url-form"
              onSubmit={(e) => {
                e.preventDefault();
                if (url.trim())
                  window.location.href =
                    "/studio?url=" + encodeURIComponent(url.trim());
              }}
            >
              <Link2 size={20} />
              <input
                aria-label="YouTube song URL"
                type="url"
                placeholder="Paste a YouTube link…"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                required
              />
              <button className="button primary" type="submit">
                Analyze song <ArrowRight size={17} />
              </button>
            </form>
            <div className="input-alternative">
              <span>Have a recording?</span>
              <Link href="/studio?upload=1">
                <Upload size={14} /> Upload your audio
              </Link>
              <span className="file-types">MP3 · WAV · FLAC · M4A</span>
            </div>
            <p className="input-note">
              <LockKeyhole size={13} /> Audio analysis uses recordings you have
              permission to process.
            </p>
            <div className="hero-proof">
              <span>
                <Check size={14} /> No credentials needed for the demo
              </span>
              <span>
                <Check size={14} /> Your recordings stay private
              </span>
            </div>
          </div>
          <div className="hero-preview">
            <div className="preview-window">
              <div className="window-top">
                <span>
                  <i />
                  <i />
                  <i />
                </span>
                <p>YOUR NEXT PRACTICE SESSION</p>
                <AudioLines size={15} />
              </div>
              <div className="preview-track">
                <AlbumArt mini />
                <div>
                  <span className="tiny-label">CHORIDNGO ORIGINAL</span>
                  <h3>Afterglow</h3>
                  <p>Acoustic session · 001</p>
                </div>
                <span className="tag">DEMO</span>
              </div>
              <div className="preview-chords">
                {["C", "G", "Am", "F"].map((c, i) => (
                  <div key={c} className={i === 0 ? "active" : ""}>
                    <span>
                      {i === 0
                        ? "NOW PLAYING"
                        : i === 1
                          ? "UP NEXT"
                          : `BAR ${i + 1}`}
                    </span>
                    <strong>{c}</strong>
                    <ChordDiagram chord={c} small />
                  </div>
                ))}
              </div>
              <div className="preview-wave">
                {Array.from({ length: 67 }, (_, i) => (
                  <i
                    key={i}
                    style={{
                      height:
                        12 +
                        Math.sin(i * 2.3) ** 2 * 27 +
                        Math.sin(i * 0.3) ** 2 * 22,
                    }}
                  />
                ))}
                <div className="preview-playhead" />
              </div>
              <Link className="preview-play" href="/studio?demo=1">
                <span className="circle-play">
                  <Play size={16} fill="currentColor" />
                </span>
                <div>
                  <strong>Hear it. See it. Play it.</strong>
                  <span>Try the interactive original demo</span>
                </div>
                <ArrowRight size={20} />
              </Link>
            </div>
            <div className="floating-note">
              <Guitar size={19} />
              <div>
                <b>A little less theory.</b>
                <span>A lot more playing.</span>
              </div>
            </div>
            <span className="preview-caption">
              A real recording. A progression you can explore.
            </span>
          </div>
        </section>
        <div className="feature-ribbon">
          <span>
            <Waveform /> REAL AUDIO ANALYSIS
          </span>
          <i />
          <span>
            <Guitar /> PLAYABLE CHORD SHAPES
          </span>
          <i />
          <span>
            <Headphones /> IN SYNC WITH YOUR MUSIC
          </span>
          <i />
          <span>
            <LockKeyhole /> PRIVATE BY DESIGN
          </span>
        </div>
        <section className="how-section" id="how-it-works">
          <div className="section-heading">
            <div>
              <span className="eyebrow">FROM FIRST LISTEN TO FIRST CHORD</span>
              <h2>Your song. Your pace.</h2>
            </div>
            <p>
              Everything you need to start playing.
              <br />
              Nothing between you and the music.
            </p>
          </div>
          <div className="steps">
            {[
              {
                n: "01",
                icon: Link2,
                title: "Bring a song",
                text: "Load a YouTube video, or upload an audio recording you own or have permission to use.",
              },
              {
                n: "02",
                icon: Sparkles,
                title: "Find the harmony",
                text: "Analyze the audio for chords, beats, and key. Add optional vocal transcription or your own timed lyrics.",
              },
              {
                n: "03",
                icon: Guitar,
                title: "Make it yours",
                text: "Follow each chord in time. Slow things down, loop a tricky part, or find a better key for your voice.",
              },
            ].map((s) => (
              <article key={s.n}>
                <span className="step-number">{s.n}</span>
                <div className="step-icon">
                  <s.icon size={24} />
                </div>
                <h3>{s.title}</h3>
                <p>{s.text}</p>
              </article>
            ))}
          </div>
        </section>
        <section className="toolkit" id="features">
          <div>
            <span className="eyebrow">BUILT FOR THE WAY YOU PRACTICE</span>
            <h2>Stay in the flow.</h2>
            <p>
              One workspace for listening, learning, and that
              <br className="desktop-break" /> one chord change you want to get
              just right.
            </p>
            <Link href="/studio" className="text-link">
              Find your next chord <ArrowRight size={17} />
            </Link>
          </div>
          <div className="toolkit-grid">
            {[
              {
                icon: Music2,
                title: "Chords that follow along",
                text: "Timestamped progressions and confidence you can inspect.",
              },
              {
                icon: Guitar,
                title: "Find your shape",
                text: "Real guitar voicings, transposition, and capo calculations.",
              },
              {
                icon: Clock3,
                title: "A moment on repeat",
                text: "Section loops, variable speed, and precise timing offsets.",
              },
              {
                icon: FileAudio,
                title: "Take your work with you",
                text: "Reopen private analyses. Export JSON, CSV, or a chord sheet.",
              },
            ].map((f) => (
              <article key={f.title}>
                <f.icon size={20} />
                <h3>{f.title}</h3>
                <p>{f.text}</p>
              </article>
            ))}
          </div>
        </section>
        {history.length > 0 && (
          <section className="history-home">
            <div className="section-heading">
              <h2>Pick up where you left off.</h2>
              <Link href="/studio?library=1" className="text-link">
                Your library <ChevronRight size={16} />
              </Link>
            </div>
            <div className="recent-grid">
              {history.slice(0, 3).map((a) => (
                <Link key={a.id} href={"/studio?id=" + a.id}>
                  <span className="recent-icon">
                    <Music2 />
                  </span>
                  <div>
                    <h3>{a.title}</h3>
                    <p>{clock(a.duration || 0)} · Private analysis</p>
                  </div>
                  <ArrowRight size={18} />
                </Link>
              ))}
            </div>
          </section>
        )}
        <section className="home-cta">
          <span className="eyebrow">YOUR NEXT SONG STARTS HERE</span>
          <h2>Let&apos;s play something.</h2>
          <Link href="/studio?demo=1" className="button primary">
            Explore the studio <ArrowRight size={17} />
          </Link>
        </section>
      </main>
      <footer>
        <Brand />
        <p>Made for the love of playing.</p>
        <span>Chords are estimates. Your ears have the final say.</span>
      </footer>
    </div>
  );
}
