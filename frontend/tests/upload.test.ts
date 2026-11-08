import { afterEach, describe, expect, it, vi } from "vitest";
import { uploadAudio } from "../lib/api";

const metadata = {
  title: "Original",
  rights_confirmed: true,
  transcribe: false,
};

function uploadService(status: number, responseText: string) {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        upload_url: "https://audio.example/api/analysis/upload-direct",
        token: "one-time-ticket",
      }),
    )
    .mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal("window", { location: { origin: "https://studio.example" } });
  class UploadRequest {
    upload = { onprogress: null };
    withCredentials = false;
    timeout = 0;
    status = status;
    responseText = responseText;
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    ontimeout: (() => void) | null = null;
    open = vi.fn();
    setRequestHeader = vi.fn();
    send() {
      this.onload?.();
    }
  }
  vi.stubGlobal("XMLHttpRequest", UploadRequest);
  return fetch;
}

afterEach(() => vi.unstubAllGlobals());

describe("scoped upload reservations", () => {
  it("releases a prepared ticket when the gateway returns an HTTP error", async () => {
    const fetch = uploadService(
      503,
      JSON.stringify({ detail: "The upload service is busy." }),
    );
    await expect(
      uploadAudio(new File(["audio"], "original.wav"), metadata, () => {}),
    ).rejects.toThrow("busy");
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls[1][0]).toBe("/api/analysis/cancel-upload");
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({
      token: "one-time-ticket",
    });
  });
  it("releases a prepared ticket for an invalid upload-service response", async () => {
    const fetch = uploadService(502, "<html>Gateway unavailable</html>");
    await expect(
      uploadAudio(new File(["audio"], "original.wav"), metadata, () => {}),
    ).rejects.toThrow("invalid response");
    expect(fetch.mock.calls[1][0]).toBe("/api/analysis/cancel-upload");
  });
  it("keeps a successful upload intact instead of cancelling its consumed ticket", async () => {
    const job = {
      id: "job-original",
      analysis_id: "analysis-original",
      status: "queued",
      stage: "Queued",
      progress: 0,
      retryable: false,
    };
    const fetch = uploadService(202, JSON.stringify(job));
    await expect(
      uploadAudio(new File(["audio"], "original.wav"), metadata, () => {}),
    ).resolves.toEqual(job);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
