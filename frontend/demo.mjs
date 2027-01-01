import { chromium } from "playwright-core";
import fs from "node:fs";
import path from "node:path";
import assert from "node:assert/strict";
const [port, fixture] = process.argv.slice(2);
const browser = await chromium.launch({
  channel: process.env.BROWSER_CHANNEL || "msedge",
  headless: true,
});
try {
  const p = await browser.newPage({ viewport: { width: 1280, height: 820 } });
  p.setDefaultTimeout(45000);
  await p.goto("http://127.0.0.1:" + port);
  await p.locator("[name=login]").fill("Avery");
  await p.locator("[name=password]").fill(fs.readFileSync(0, "utf8"));
  await p.getByText("Sign in", { exact: true }).click();
  await p.locator("[type=file]").setInputFiles(fixture);
  await p.getByText("1 ready").waitFor({ state: "attached" });
  const mode = p.getByLabel("Answer mode");
  assert.equal(await mode.inputValue(), "synthesis");
  await mode.selectOption("extract");
  let release;
  const gate = new Promise((resolve) => (release = resolve));
  let started;
  const seen = new Promise((resolve) => (started = resolve));
  await p.route("**/api/chat/stream", async (route) => {
    started();
    await gate;
    await route.continue();
  });
  await p.locator("[name=q]").fill("What is the Helios retention period?");
  await p.getByTitle("Send").click();
  await Promise.race([seen, p.waitForTimeout(3000)]);
  const upload = p.waitForResponse((response) =>
    response.url().includes("/api/upload?"),
  );
  await p
    .locator("[type=file]")
    .setInputFiles(path.join(path.dirname(fixture), "Assignment 3.pdf"));
  const { id } = await (await upload).json();
  await p.getByRole("status").filter({ hasText: "Assignment 3.pdf" }).waitFor();
  release();
  await p
    .locator("article p")
    .getByText(/47 days/)
    .first()
    .waitFor({ timeout: 5000 })
    .catch(async () => {
      await p
        .getByText(/47 days/)
        .first()
        .waitFor();
    });
  assert.equal(await p.locator("article").count(), 1);
  await p
    .getByRole("status")
    .filter({ hasText: "Assignment 3.pdf is ready" })
    .waitFor();
  await p.locator(".chip").first().click();
  await p.locator("dialog mark").waitFor();
  await p.screenshot({ path: "../docs/evidence.png" });
  await p.getByTitle("Close").click();
  await p.screenshot({ path: "../docs/workspace.png" });
  for (const width of [375, 320]) {
    await p.setViewportSize({ width, height: 750 });
    assert(
      await p.evaluate(
        () =>
          document.documentElement.scrollWidth <= innerWidth &&
          document.querySelector(".composer button").getBoundingClientRect()
            .right <= innerWidth,
      ),
    );
  }
  await p.screenshot({ path: "../docs/mobile.png", fullPage: true });
  await p.getByText("Library", { exact: true }).click();
  await p
    .locator("article small")
    .filter({ hasText: "ready" })
    .nth(1)
    .waitFor();
  await p.getByLabel("Select Assignment 3.pdf").check();
  await p.getByText("Ask", { exact: true }).click();
  await p.getByText("1 selected").waitFor();
  async function ask(question, expected, scope) {
    const request = p.waitForRequest((r) =>
      r.url().endsWith("/api/chat/stream"),
    );
    await p.locator("[name=q]").fill(question);
    await p.getByTitle("Send").click();
    assert.deepEqual((await request).postDataJSON().document_ids, scope);
    const turn = p.locator("article").last();
    await turn.locator("p").filter({ hasText: expected }).waitFor();
    await p.getByTitle("Send").waitFor();
    return turn;
  }
  for (const question of [
    "tell me about netapp",
    "What is this document about?",
    "What does this document say about NetApp?",
    "NetApp",
  ]) {
    const turn = await ask(question, "NetApp", [id]);
    assert.equal(await turn.locator(".chip").count(), 1);
    await turn.getByText(/Assignment 3.pdf · p. 1/).click();
    await p.locator("dialog mark").filter({ hasText: "NetApp" }).waitFor();
    await p.getByTitle("Close").click();
  }
  if (process.env.LIVE_MODEL === "1") {
    await mode.selectOption("synthesis");
    const turn = await ask("Summarize this document", "data protection", [id]);
    await turn
      .locator(".answer-mode")
      .filter({ hasText: "Local synthesis" })
      .waitFor();
    await turn.getByRole("heading", { name: "Overview" }).waitFor();
    assert(
      (await turn.locator(".answer-copy").innerText()).includes("\u00a0[S1]"),
    );
    await turn.locator(".cite").click();
    await p
      .locator("dialog mark")
      .filter({ hasText: "cloud storage" })
      .waitFor();
    await p.getByTitle("Close").click();
    await turn.screenshot({ path: "../docs/synthesis.png" });
    await mode.selectOption("extract");
  }
  const absent = await ask(
    "What is the Helios retention period?",
    "couldn't find",
    [id],
  );
  assert.equal(await absent.locator(".chip").count(), 0);
  await p.getByText("Library", { exact: true }).click();
  await p.getByLabel("Select Assignment 3.pdf").uncheck();
  await p.getByText("Ask", { exact: true }).click();
  const both = await ask("Compare Helios and NetApp", "NetApp", []);
  assert.equal(await both.locator(".chip").count(), 2);
  assert.equal(await both.locator(".cite").count(), 2);
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  await p.getByText("Library", { exact: true }).click();
  p.on("dialog", (d) => d.accept());
  await p.getByTitle("Delete").first().click();
  await p.getByText("1 ready").waitFor({ state: "attached" });
  await p.getByText("Activity", { exact: true }).click();
  await p.getByText(/Avery · delete/).waitFor();
  await p.getByTitle("Sign out").click();
  await p.locator("[name=login]").waitFor();
  console.log("Browser workflow passed");
} finally {
  await browser.close();
}
