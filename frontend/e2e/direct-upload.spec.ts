import { test, expect } from "@playwright/test";
import path from "node:path";
test("large audio bypasses the gateway and remains privately playable", async ({
  page,
}) => {
  const large = process.env.E2E_LARGE_AUDIO;
  test.skip(
    !large,
    "Set E2E_LARGE_AUDIO to an original WAV larger than 4.5 MB and PUBLIC_API_URL on the backend.",
  );
  await page.goto("/studio?upload=1");
  await page.locator("#audio-file").setInputFiles(path.resolve(large!));
  await page.getByLabel("Song title").fill("Large authorized recording");
  await page.getByLabel("I own this recording").check();
  const posted = page.waitForRequest(
    (r) =>
      r.method() === "POST" && r.url().includes("/api/analysis/upload-direct"),
  );
  await page
    .getByRole("button", { name: "Analyze audio", exact: true })
    .click();
  const request = await posted;
  expect(new URL(request.url()).origin).not.toBe(new URL(page.url()).origin);
  if (process.env.E2E_CROSS_SITE === "1") {
    expect(await request.headerValue("sec-fetch-site")).toBe("cross-site");
  }
  await expect(
    page.getByRole("heading", { name: "Large authorized recording" }),
  ).toBeVisible({ timeout: 60000 });
  const audio = page.locator("audio");
  await expect
    .poll(() => audio.evaluate((a: HTMLAudioElement) => a.readyState))
    .toBeGreaterThan(0);
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect
    .poll(() => audio.evaluate((a: HTMLAudioElement) => a.currentTime))
    .toBeGreaterThan(0.2);
  await page.getByRole("button", { name: "Pause", exact: true }).click();
  const id = new URL(page.url()).searchParams.get("id");
  const link = await page.request.get("/api/analysis/" + id + "/audio", {
    maxRedirects: 0,
  });
  expect(link.status()).toBe(307);
  expect(new URL(link.headers().location).origin).toBe(
    new URL(request.url()).origin,
  );
});
