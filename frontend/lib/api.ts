export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch("/api" + path, {
    credentials: "same-origin",
    ...options,
    headers:
      options.body instanceof FormData
        ? options.headers
        : { "Content-Type": "application/json", ...options.headers },
  });
  if (!response.ok) {
    let message = "The request could not be completed.";
    try {
      const error = await response.json();
      message =
        typeof error.detail === "string"
          ? error.detail
          : error.error?.message || error.message || message;
    } catch {}
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}
export type SessionInfo = {
  max_upload_mb: number;
  max_duration_seconds: number;
  transcription_configured: boolean;
  direct_upload: boolean;
};
export const ensureSession = () => api<SessionInfo>("/session");

export async function uploadAudio(
  file: File,
  metadata: {
    title: string;
    rights_confirmed: boolean;
    transcribe: boolean;
    language?: string;
    youtube_video_id?: string;
  },
  onProgress: (n: number) => void,
) {
  const ticket = await api<{ upload_url: string; token: string }>(
    "/analysis/prepare-upload",
    {
      method: "POST",
      body: JSON.stringify({
        ...metadata,
        filename: file.name,
        size: file.size,
      }),
    },
  );
  const target = new URL(ticket.upload_url, window.location.origin);
  if (
    target.protocol !== "https:" &&
    !(
      target.protocol === "http:" &&
      ["127.0.0.1", "localhost"].includes(target.hostname)
    )
  )
    throw new Error("The upload destination must use HTTPS.");
  return new Promise<import("./types").Job>((resolve, reject) => {
    const cancel = () => {
      api("/analysis/cancel-upload", {
        method: "POST",
        body: JSON.stringify({ token: ticket.token }),
      }).catch(() => {});
    };
    const request = new XMLHttpRequest();
    request.open("POST", target.href);
    request.withCredentials = false;
    request.timeout = 540000;
    request.setRequestHeader("Authorization", "Bearer " + ticket.token);
    request.upload.onprogress = (e) => {
      if (e.lengthComputable)
        onProgress(Math.round((e.loaded / e.total) * 100));
    };
    request.onerror = () => {
      cancel();
      reject(
        new Error(
          "The upload connection was interrupted. Try again or reopen your library.",
        ),
      );
    };
    request.ontimeout = () => {
      cancel();
      reject(
        new Error(
          "The upload timed out. Please try a smaller recording or a faster connection.",
        ),
      );
    };
    request.onload = () => {
      let result;
      try {
        result = JSON.parse(request.responseText);
      } catch {
        cancel();
        reject(new Error("The upload service returned an invalid response."));
        return;
      }
      if (request.status >= 200 && request.status < 300) resolve(result);
      else {
        cancel();
        reject(
          new Error(
            typeof result.detail === "string"
              ? result.detail
              : "The recording could not be uploaded.",
          ),
        );
      }
    };
    const data = new FormData();
    data.set("file", file);
    request.send(data);
  });
}
