import { expect, test } from "@playwright/test";
import { encodeWav } from "../src/voice.mjs";

const project = { id: "p1", project_code: "PRJ-000001", name: "Atlas", status: "ACTIVE", due_date: "2026-12-30", lead_employee_id: "e1" };
const task = { id: "t1", task_code: "TSK-000001", title: "Prepare workshop", priority: "HIGH", status: "TO_DO", due_date: "2026-12-28", estimated_hours: "4" };
const totals = { status_counts: { TO_DO: 1, IN_PROGRESS: 0, IN_REVIEW: 0, DONE: 0, CANCELLED: 0 }, overdue_count: 0, estimated_hours: "4", completion_ratio: "0" };
const proposal = { id: "a1", action_type: "ASSIGN_TASK", status: "PENDING", proposal: { task_code: task.task_code, task_title: task.title, employee_name: "Test Employee", estimated_hours: "4", projected_remaining_hours: "20" } };

async function stub(page, role = "ADMIN") {
  let signedIn = false;
  let resolved = false;
  let timeAttempts = 0;
  const history = [{ id: "m1", role: "ASSISTANT", content: "Review the assignment proposal." }];
  const operations = { confirmations: 0, voice: 0, approvalsByVoice: 0 };
  const replyAudio = Buffer.from(await encodeWav(Float32Array.from({ length: 16000 * 12 }, (_, i) => Math.sin(i * 2 * Math.PI * 220 / 16000) * 0.12), 16000).arrayBuffer());
  await page.route("**/api/**", async (route) => {
    const { pathname } = new URL(route.request().url());
    const method = route.request().method();
    let data;
    if (pathname === "/api/auth/refresh") {
      if (!signedIn) return route.fulfill({ status: 401, json: { error: { message: "Sign in." } } });
      data = { access_token: "fixture" };
    } else if (pathname === "/api/auth/login") {
      signedIn = true; data = { access_token: "fixture" };
    } else if (pathname === "/api/auth/me") data = { user_id: "user", employee_id: "e1", role, must_change_password: false };
    else if (pathname === "/api/auth/logout") { signedIn = false; return route.fulfill({ status: 204 }); }
    else if (pathname === "/api/projects") data = [project];
    else if (pathname === "/api/projects/p1") data = project;
    else if (pathname === "/api/projects/p1/tasks") data = [task];
    else if (pathname.endsWith("/time-logs")) data = { total_hours: 0, entries: [] };
    else if (pathname === "/api/reports/tasks") data = { totals, entries: [task] };
    else if (pathname === "/api/reports/organization") {
      if (role !== "ADMIN") throw new Error("Employee requested an admin report");
      data = { active_employee_count: 3, project_status_counts: { ACTIVE: 1 }, tasks: totals };
    } else if (pathname === "/api/reports/workload/e1") data = { capacity: { positive_availability: "20" }, actual_hours: "1" };
    else if (pathname === "/api/reports/time") {
      if (timeAttempts++ === 0) return route.fulfill({ status: 503, json: { error: { message: "Report temporarily unavailable." } } });
      data = { actual_hours: "1", estimated_due_hours: "4", variance_hours: "-3", log_count: 1, days: [] };
    } else if (pathname === "/api/workforce/employees") data = [];
    else if (pathname === "/api/axi/sessions") data = [{ id: "s1", title: "Test session" }];
    else if (pathname === "/api/axi/sessions/s1/messages") {
      if (method === "POST") {
        history.push({ id: `m${history.length + 1}`, role: "USER", content: route.request().postDataJSON().content });
        history.push({ id: `m${history.length + 1}`, role: "ASSISTANT", content: "There is one active project." });
      }
      data = method === "POST" ? history.at(-1) : history;
    } else if (pathname === "/api/pending-actions") data = [{ ...proposal, status: resolved ? "EXECUTED" : "PENDING" }];
    else if (pathname === "/api/pending-actions/a1/confirm") { operations.confirmations++; resolved = true; data = { status: "EXECUTED" }; }
    else if (pathname === "/api/pending-actions/a1/voice-challenge") data = { nonce: "test-nonce", expires_at: new Date(Date.now() + 15000).toISOString() };
    else if (pathname === "/api/pending-actions/a1/voice-confirm") {
      expect(route.request().headers()["x-axi-voice-challenge"]).toBe("test-nonce");
      expect(route.request().headers()["content-type"]).toBe("audio/wav");
      operations.approvalsByVoice++;
      resolved = true;
      data = { status: "EXECUTED" };
    }
    else if (pathname === "/api/axi/sessions/s1/voice/transcribe") {
      operations.voice++;
      const bytes = route.request().postDataBuffer();
      expect(bytes.subarray(0, 4).toString()).toBe("RIFF");
      expect(bytes.readUInt32LE(24)).toBe(16000);
      expect(new URL(route.request().url()).searchParams.get("language")).toBe("en-IN");
      data = { transcript: operations.live ? (operations.voice === 1 ? "Hello" : "One active project?") : "Show active projects" };
    } else if (pathname.endsWith("/speech")) {
      operations.played = (operations.played || 0) + 1;
      return route.fulfill({ body: replyAudio, contentType: "audio/wav" });
    } else return route.fulfill({ status: 404, json: { error: { message: `Unhandled path ${pathname}` } } });
    return route.fulfill({ json: data });
  });
  return operations;
}

async function signIn(page) {
  await page.goto("/");
  await page.getByLabel("Email").fill("test@example.invalid");
  await page.getByLabel("Password").fill("fixture-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Workspace overview" })).toBeVisible();
}

test("administrator can navigate the board, recover a report, and confirm when microphone permission is denied", async ({ page }) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = async () => { throw new DOMException("Denied", "NotAllowedError"); };
  });
  const operations = await stub(page);
  await signIn(page);
  await expect(page.getByText("Active employees")).toBeVisible();
  await page.getByRole("link", { name: "Projects" }).click();
  await expect(page.getByRole("heading", { name: "Task board" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Prepare workshop/ })).toBeVisible();
  await page.getByRole("link", { name: "Reports" }).click();
  await page.getByRole("button", { name: "Time", exact: true }).click();
  await page.getByRole("button", { name: "Run report" }).click();
  await expect(page.getByRole("alert")).toContainText("temporarily unavailable");
  await page.getByRole("button", { name: "Retry", exact: true }).click();
  await expect(page.getByText("Actual hours", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "AXI assistant" }).click();
  await page.getByRole("button", { name: "Confirm by voice" }).click();
  await expect(page.getByRole("alert")).toContainText("Microphone access was denied");
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.getByText("Executed", { exact: true })).toBeVisible();
  expect(operations.confirmations).toBe(1);
});

test("live voice mutes input until the reply finishes and then accepts the next question", async ({ page }) => {
  await page.addInitScript(() => {
    const play = HTMLMediaElement.prototype.play;
    window.playbackStarts = 0;
    HTMLMediaElement.prototype.play = function () {
      window.playbackStarts++;
      return play.call(this);
    };
    navigator.mediaDevices.getUserMedia = async () => {
      const audio = new AudioContext();
      const source = audio.createOscillator();
      const gain = audio.createGain();
      gain.gain.value = 0;
      const target = audio.createMediaStreamDestination();
      source.connect(gain).connect(target);
      source.start();
      await audio.resume();
      window.liveTrack = target.stream.getAudioTracks()[0];
      window.speak = (frequency = 440) => {
        source.frequency.setValueAtTime(frequency, audio.currentTime);
        gain.gain.setValueAtTime(0.13, audio.currentTime);
        gain.gain.setValueAtTime(0, audio.currentTime + 0.3);
      };
      return target.stream;
    };
  });
  const operations = await stub(page);
  operations.live = true;
  await signIn(page);
  await page.getByRole("link", { name: "AXI assistant" }).click();
  await page.getByRole("button", { name: "Start live voice" }).click();
  await expect(page.getByRole("status")).toContainText("Listening");
  let releaseSpeech;
  const stalled = new Promise((resolve) => { releaseSpeech = resolve; });
  await page.route("**/messages/*/speech?*", async (route) => {
    await stalled;
    await route.fallback();
  }, { times: 1 });
  const status = page.getByRole("status");
  const player = page.locator("audio");
  await page.evaluate(() => window.speak());
  await expect(page.getByText("Hello", { exact: true })).toBeVisible();
  await expect(status).toContainText("Processing");
  expect(await page.evaluate(() => window.liveTrack.enabled)).toBe(false);
  await page.evaluate(() => window.speak());
  releaseSpeech();
  await expect(status).toContainText("Playing reply");
  expect(await page.evaluate(() => window.liveTrack.enabled)).toBe(false);
  await page.evaluate(() => window.speak());
  await expect.poll(() => player.evaluate((audio) => audio.currentTime)).toBeGreaterThan(1.3);
  expect(operations.voice).toBe(1);
  await player.evaluate((audio) => { audio.currentTime = audio.duration - 0.2; });
  await expect(status).toContainText("Listening");
  expect(await page.evaluate(() => window.liveTrack.enabled)).toBe(true);
  await page.evaluate(() => window.speak());
  await expect(page.getByText("One active project?", { exact: true })).toBeVisible();
  await expect(status).toContainText("Playing reply");
  expect(operations.voice).toBe(2);
  expect(await page.evaluate(() => window.playbackStarts)).toBe(2);
  await page.getByRole("button", { name: "End live voice" }).click();
  expect(await page.evaluate(() => window.liveTrack.readyState)).toBe("ended");
});

test("employee sees personal navigation, can restore the session, and can sign out", async ({ page }) => {
  await stub(page, "EMPLOYEE");
  await signIn(page);
  await expect(page.getByText("Available this week")).toBeVisible();
  await expect(page.getByRole("link", { name: "AXI assistant" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Workforce" })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Workspace overview" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in to your workspace" })).toBeVisible();
});

test("dictation produces a draft and navigation releases an active browser recording", async ({ page }) => {
  await page.addInitScript(() => {
    const play = HTMLMediaElement.prototype.play;
    window.playbackStarts = 0;
    HTMLMediaElement.prototype.play = function () {
      window.playbackStarts++;
      return play.call(this);
    };
    navigator.mediaDevices.getUserMedia = async () => {
      const audio = new AudioContext();
      const source = audio.createOscillator();
      const target = audio.createMediaStreamDestination();
      source.connect(target);
      source.start();
      await audio.resume();
      window.lastTestTrack = target.stream.getTracks()[0];
      window.lastTestTrack.addEventListener("ended", () => { void audio.close(); });
      return target.stream;
    };
  });
  const operations = await stub(page);
  await signIn(page);
  await page.getByRole("link", { name: "AXI assistant" }).click();
  await page.getByRole("button", { name: "Dictate message" }).click();
  await expect(page.getByRole("button", { name: "Finish recording" })).toBeVisible();
  await expect.poll(() => page.evaluate(() => window.lastTestTrack.readyState)).toBe("live");
  await page.getByRole("button", { name: "Finish recording" }).click();
  await expect(page.getByLabel("Message", { exact: true })).toHaveValue("Show active projects");
  expect(operations.voice).toBe(1);
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByText("There is one active project.")).toBeVisible();
  await page.getByRole("button", { name: "Confirm by voice" }).click();
  await expect(page.getByRole("button", { name: "Finish recording" })).toBeVisible();
  await page.getByRole("button", { name: "Finish recording" }).click();
  await expect(page.getByText("Executed", { exact: true })).toBeVisible();
  expect(operations.approvalsByVoice).toBe(1);
  await page.getByRole("button", { name: "Dictate message" }).click();
  await expect(page.getByRole("button", { name: "Finish recording" })).toBeVisible();
  await page.getByRole("link", { name: "Projects" }).click();
  await expect.poll(() => page.evaluate(() => window.lastTestTrack.readyState)).toBe("ended");
});
