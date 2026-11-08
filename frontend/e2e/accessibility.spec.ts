import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { writeFileSync, mkdirSync } from "node:fs";
test("homepage and studio satisfy automated WCAG A and AA checks", async ({
  page,
}) => {
  const report: Record<string, unknown> = {};
  for (const route of ["/", "/studio?demo=1"]) {
    await page.goto(route);
    if (route.includes("studio"))
      await expect(
        page.getByRole("heading", { name: "Afterglow" }),
      ).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    const results = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    report[route] = results.violations;
  }
  mkdirSync("test-results", { recursive: true });
  writeFileSync(
    "test-results/accessibility.json",
    JSON.stringify(report, null, 2),
  );
  expect(
    Object.values(report)
      .flat()
      .map((v: any) => ({
        id: v.id,
        help: v.help,
        nodes: v.nodes.map((n: any) => n.target),
      })),
  ).toEqual([]);
});
