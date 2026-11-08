export type Chord = {
  start: number;
  end: number;
  chord: string;
  confidence: number;
};
export type Word = {
  start: number;
  end: number;
  word: string;
  confidence?: number;
};
export type Lyric = {
  start: number;
  end: number;
  text: string;
  confidence?: number;
  words?: Word[];
  alignment?: "estimated" | "provided" | "model" | "user" | null;
};
export type Settings = { transpose: number; capo: number; offset_ms: number };
export type Analysis = {
  id: string;
  title: string;
  source: string;
  created_at?: string;
  duration: number;
  audio_url: string;
  youtube_video_id?: string | null;
  settings: Settings;
  classification: {
    label: string;
    confidence: number;
    method?: string;
    message?: string;
  };
  chords: Chord[];
  beats: number[];
  tempo: { bpm: number | null; confidence: number };
  key: { label: string | null; confidence: number };
  lyrics: {
    status: string;
    language?: string | null;
    segments: Lyric[];
    message?: string;
  };
  waveform: number[];
  warnings: string[];
  method?: string;
};
export type Job = {
  id: string;
  analysis_id: string;
  status: string;
  stage: string;
  progress: number;
  error?: string;
  retryable: boolean;
};
export type HistoryItem = {
  id: string;
  title: string;
  source: string;
  created_at?: string;
  duration: number | null;
  status: string;
  job_id: string | null;
};
export type Video = {
  video_id: string;
  title?: string | null;
  channel?: string | null;
  channel_title?: string | null;
  duration?: number | null;
  thumbnail?: string | null;
  description?: string | null;
  message?: string;
  metadata_message?: string;
  metadata_status?: string;
};
