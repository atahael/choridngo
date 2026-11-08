import { test, expect } from "@playwright/test";
import path from "node:path";
const sample = path.resolve("../sample-data/demo.wav");
test("original demo: real playback, seeks, capo, transpose, looping and preferences", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/studio?demo=1");
  await expect(page.getByRole("heading", { name: "Afterglow" })).toBeVisible();
  const audio = page.locator("audio");
  await expect
    .poll(() => audio.evaluate((a: HTMLAudioElement) => a.readyState))
    .toBeGreaterThan(0);
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect
    .poll(() => audio.evaluate((a: HTMLAudioElement) => a.currentTime))
    .toBeGreaterThan(0.2);
  await page.getByRole("button", { name: "Pause", exact: true }).click();
  await page.getByRole("button", { name: "Seek to Am at 0:05" }).click();
  await expect(page.locator(".big-chord")).toHaveText("Am");
  await page.getByRole("button", { name: "Transpose up" }).click();
  await expect(page.locator(".big-chord")).toHaveText("A#m");
  await page.getByLabel("Capo", { exact: true }).selectOption("1");
  await expect(page.locator(".big-chord")).toHaveText("Am");
  await expect(page.locator(".sounding-label")).toContainText("A#m");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByRole("status")).toContainText("saved");
  await page.reload();
  await expect(page.getByLabel("Capo", { exact: true })).toHaveValue("1");
  await expect.poll(()=>audio.evaluate((a:HTMLAudioElement)=>a.readyState)).toBeGreaterThanOrEqual(2);
  await page.getByRole("button", { name: "Reset", exact: true }).click();
  await page.getByLabel("Loop start in seconds").fill("1");
  await page.getByLabel("Loop end in seconds").fill("2");
  await page.getByRole("button", { name: "Enable section loop" }).click();
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect
    .poll(() => audio.evaluate((a: HTMLAudioElement) => a.currentTime), {
      timeout: 10000,intervals:[80,120,170,250],
    })
    .toBeGreaterThan(1.1);
  await page.waitForTimeout(1800);
  expect(
    await audio.evaluate((a: HTMLAudioElement) => a.currentTime),
  ).toBeLessThan(2.3);
  await page.getByRole("button", { name: "Pause", exact: true }).click();
  await page.getByRole("button", { name: "Reset", exact: true }).click();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: "../docs/screenshots/studio-desktop.png",
    fullPage: true,
  });
  expect(errors).toEqual([]);
});
test("authorized upload: background analysis, saved corrections, timed lyrics, private access and exports", async ({
  page,
  browser,
}) => {
  await page.goto("/studio?upload=1");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.locator("#audio-file").setInputFiles(sample);
  await page.getByLabel("Song title").fill("Browser test original");
  await page.getByLabel("I own this recording").check();
  await page
    .getByRole("button", { name: "Analyze audio", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Browser test original" }),
  ).toBeVisible({ timeout: 45_000 });
  const id = new URL(page.url()).searchParams.get("id")!;
  expect(id).toBeTruthy();
  await expect(page.locator(".chord-tile").first()).toBeVisible();
  await page
    .getByRole("button", { name: "Correct chord labels and timing" })
    .click();
  await page.locator(".editor-fields select").selectOption("Dm");
  await page.getByRole("button", { name: "Save corrections" }).click();
  await expect(page.getByRole("status")).toHaveText("Corrections saved.");
  await page.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("button", { name: "Lyrics", exact: true }).click();
  await page.getByRole("button", { name: "Add your lyrics" }).click();
  await page.getByRole("button", { name: "Lyrics & timing" }).click();
  await page.getByLabel("I have permission to use these lyrics.").check();
  await page.locator(".import-lyrics input").setInputFiles({
    name: "original.lrc",
    mimeType: "text/plain",
    buffer: Buffer.from(
      "[00:00.00]Follow the afterglow\n[00:03.00]Find a new way home",
    ),
  });
  await expect(page.getByLabel("Phrase 1 text")).toHaveValue(
    "Follow the afterglow",
  );
  await page.getByRole("button", { name: "Close dialog" }).click();
  await expect(page.locator(".lyric-line").first()).toContainText(
    "Follow the afterglow",
  );
  await page.reload();
  await page.getByRole("button", { name: "Lyrics", exact: true }).click();
  await expect(page.locator(".lyric-line").first()).toContainText(
    "Follow the afterglow",
  );
  const exported = await page.request.get(
    "/api/analysis/" + id + "/export?format=json",
  );
  expect(exported.ok()).toBeTruthy();
  const data = await exported.json();
  expect(data.chords[0].chord).toBe("Dm");
  expect(data.lyrics.segments[0].text).toBe("Follow the afterglow");
  const stranger = await browser.newContext();
  const denied = await stranger.request.get(
    new URL(page.url()).origin + "/api/analysis/" + id,
  );
  expect(denied.status()).toBe(401);
  await stranger.close();
  await page.getByRole("button", { name: "Your library", exact: true }).click();
  await expect(
    page.getByRole("dialog").getByText("Browser test original"),
  ).toBeVisible();
});
test("YouTube video requires authorized audio and invalid hosts report errors", async ({
  page,
}) => {
  await page.route("**/youtube.com/**", (route) => route.abort());
  await page.goto(
    "/studio?url=" + encodeURIComponent("https://youtu.be/M7lc1UVf-VE"),
  );
  await expect(
    page.getByText(
      "Video loaded. To analyze the chords and lyrics, upload an audio recording you have permission to use.",
      { exact: true },
    ),
  ).toBeVisible();
  await expect(page.locator(".chord-tile")).toHaveCount(0);
  await page.goto(
    "/studio?url=" +
      encodeURIComponent("https://evil.example/watch?v=M7lc1UVf-VE"),
  );
  await expect(page.locator(".notice[role=alert]")).toContainText(
    "valid YouTube",
  );
});
test("homepage and studio fit mobile without horizontal page overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Turn music into chords." }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.screenshot({
    path: "../docs/screenshots/home-mobile.png",
    fullPage: true,
  });
  await page.goto("/studio?demo=1");
  await expect(page.getByRole("heading", { name: "Afterglow" })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.screenshot({
    path: "../docs/screenshots/studio-mobile.png",
    fullPage: true,
  });
});
test("homepage desktop", async ({ page }) => {
  await page.goto("/");
  await page.screenshot({
    path: "../docs/screenshots/home-desktop.png",
    fullPage: true,
  });
});
test("linked video clock updates chords even when the embedded player seeks while paused", async ({
  page,
}) => {
  await page.route("https://www.youtube.com/iframe_api", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: `window.YT={Player:class {constructor(el,options){this.time=0;this.options=options;window.testVideoPlayer=this;setTimeout(()=>options.events.onReady(),10);}getCurrentTime(){return this.time;}getDuration(){return 40;}seekTo(t){this.time=t;}playVideo(){this.options.events.onStateChange({data:1});}pauseVideo(){this.options.events.onStateChange({data:2});}destroy(){}setPlaybackRate(){}}};window.onYouTubeIframeAPIReady();`,
    }),
  );
  await page.goto("/studio?demo=1");
  await expect(page.getByRole("heading", { name: "Afterglow" })).toBeVisible();
  const fs = await import("node:fs");
  const response = await page.request.post("/api/analysis/upload", {
    multipart: {
      file: {
        name: "demo.wav",
        mimeType: "audio/wav",
        buffer: fs.readFileSync(sample),
      },
      rights_confirmed: "true",
      youtube_video_id: "M7lc1UVf-VE",
      title: "Linked clock test",
    },
  });
  expect(response.ok()).toBeTruthy();
  const job = await response.json();
  let analysis: any;
  await expect
    .poll(
      async () => {
        const r = await page.request.get("/api/jobs/" + job.id);
        const j = await r.json();
        if (j.status === "completed") {
          analysis = await (
            await page.request.get("/api/analysis/" + j.analysis_id)
          ).json();
        }
        return j.status;
      },
      { timeout: 30000 },
    )
    .toBe("completed");
  await page.goto("/studio?id=" + analysis.id);
  await page
    .getByRole("button", { name: "Sync with linked YouTube video" })
    .click();
  await expect(page.getByText("Connecting to YouTube…")).toHaveCount(0);
  const target = analysis.chords.find((c: any) => c.chord === "Am");
  expect(target).toBeTruthy();
  await page.evaluate(
    (t) => {
      (window as any).testVideoPlayer.time = t;
    },
    (target.start + target.end) / 2,
  );
  await expect(page.locator(".big-chord")).toHaveText("Am");
  await expect(
    page.getByRole("button", { name: "Play", exact: true }),
  ).toBeVisible();
});
