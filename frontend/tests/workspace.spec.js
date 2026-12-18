import { expect, test } from "@playwright/test";
import { encodeWav } from "../src/voice.mjs";

const project = { id: "p1", project_code: "PRJ-000001", name: "Atlas", status: "ACTIVE", due_date: "2026-12-30", lead_employee_id: "e1" };
const task = { id: "t1", project_id: "p1", task_code: "TSK-000001", title: "Prepare workshop", priority: "HIGH", status: "TO_DO", due_date: "2026-12-28", estimated_hours: "4", assigned_employee_id: "e1", assigned_employee_name: "Test Lead" };
const totals = { status_counts: { TO_DO: 1, IN_PROGRESS: 0, IN_REVIEW: 0, DONE: 0, CANCELLED: 0 }, overdue_count: 0, estimated_hours: "4", completion_ratio: "0" };
const proposal = { id: "a1", action_type: "ASSIGN_TASK", status: "PENDING", proposal: { task_code: task.task_code, task_title: task.title, employee_name: "Test Employee", estimated_hours: "4", projected_remaining_hours: "20" } };
const candidates = [
  { employee_id: "e1", full_name: "Test Lead", project_member: true, reasons: [], remaining_hours: "28" },
  { employee_id: "e2", full_name: "Test Employee", project_member: false, reasons: ["PROJECT_MEMBERSHIP_REQUIRED"], remaining_hours: "24" },
  { employee_id: "e3", full_name: "Unavailable Employee", project_member: true, reasons: ["INSUFFICIENT_CAPACITY"], remaining_hours: "0" },
];

async function stub(page, role = "ADMIN") {
  let signedIn = false;
  let resolved = false;
  let timeAttempts = 0;
  const history = [{ id: "m1", role: "ASSISTANT", content: "Review the assignment proposal." }];
  const operations = { confirmations: 0, voice: 0, approvalsByVoice: 0, existingProposal: true, drafts: [], assignments: [], statuses: [] };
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
    else if (pathname.endsWith("/status")) {
      operations.statuses.push(route.request().postDataJSON());
      data = { status: "CANCELLED" };
    }
    else if (pathname.endsWith("/recommendations")) data = candidates;
    else if (pathname.endsWith("/assignment")) {
      operations.assignments.push(route.request().postDataJSON());
      data = task;
    }
    else if (pathname.endsWith("/time-logs")) data = { total_hours: 0, entries: [] };
    else if (pathname === "/api/reports/tasks") data = { totals, entries: [task] };
    else if (pathname === "/api/reports/organization") {
      if (role !== "ADMIN") throw new Error("Employee requested an admin report");
      data = { active_employee_count: 3, project_status_counts: { ACTIVE: 1 }, tasks: totals };
    } else if (pathname === "/api/reports/workload/e1") data = { capacity: { positive_availability: "20" }, actual_hours: "1" };
    else if (pathname === "/api/reports/time") {
      if (timeAttempts++ === 0) return route.fulfill({ status: 503, json: { error: { message: "Report temporarily unavailable." } } });
      data = { actual_hours: "1", estimated_due_hours: "4", variance_hours: "-3", log_count: 1, days: [] };
    } else if (pathname === "/api/workforce/employees") data = [
      { id: "e1", full_name: "Test Lead", employee_code: "EMP-000001", is_active: true },
      { id: "e3", full_name: "Inactive Lead", employee_code: "EMP-000003", is_active: false },
    ];
    else if (pathname === "/api/axi/capabilities") data = operations.capabilities || { proposals: true, text: true, voice: true, voice_confirmation: true };
    else if (pathname === "/api/axi/sessions") data = operations.deletedChat ? [] : (operations.sessions || [{ id: "s1", title: "Test session" }]);
    else if (pathname === "/api/axi/sessions/s1" && method === "DELETE") { operations.deletedChat = true; return route.fulfill({ status: 204 }); }
    else if (pathname === "/api/accounts") data = [{ id: "u2", email: "employee@example.invalid", role: operations.changedRole || "EMPLOYEE", is_active: true }];
    else if (pathname === "/api/accounts/u2/role") { operations.changedRole = route.request().postDataJSON().role; data = {}; }
    else if (pathname === "/api/accounts/u2/reset-password") { operations.passwordReset = true; return route.fulfill({ status: 204 }); }
    else if (pathname === "/api/admin/audit") data = [{ id: "log1", actor_email: "admin@example.invalid", created_at: "2026-12-09T02:00:00Z", action: "ACCOUNT_ROLE_CHANGED", source: "MANUAL", entity_type: "user" }];
    else if (["/api/workforce/departments", "/api/workforce/skills"].includes(pathname)) data = [];
    else if (pathname === "/api/axi/sessions/s1/messages") {
      if (method === "POST") {
        const turn = route.request().postDataJSON();
        if (turn.proposal) {
          operations.drafts.push(turn);
          if (!operations.existingProposal && operations.drafts.length === 1) {
            return route.fulfill({ status: 503, json: { error: { message: "Try the proposal again." } } });
          }
          operations.existingProposal = true;
        }
        history.push({ id: `m${history.length + 1}`, role: "USER", content: turn.content });
        history.push({ id: `m${history.length + 1}`, role: "ASSISTANT", content: "There is one active project." });
      }
      data = method === "POST" ? history.at(-1) : (operations.history || history);
    } else if (pathname === "/api/pending-actions") data = operations.existingProposal ? [{ ...proposal, status: resolved ? "EXECUTED" : "PENDING" }] : [];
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

test("managers can edit project details, tasks and time entries", async ({ page }) => {
  await stub(page);
  const writes = new Map();
  const log = { id: "log1", employee_id: "e1", work_date: "2026-11-30", hours: "2", description: "Original note" };
  await page.route("**/api/projects/p1**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (route.request().method() === "PUT") {
      writes.set(path, route.request().postDataJSON());
      return route.fulfill({ json: {} });
    }
    if (path.endsWith("/time-logs")) return route.fulfill({ json: { total_hours: 2, entries: [log] } });
    if (path === "/api/projects/p1") return route.fulfill({ json: { ...project, start_date: "2026-11-01" } });
    return route.fallback();
  });
  await page.route("**/api/workforce/skills?*", (route) => route.fulfill({ json: [] }));
  await signIn(page);
  await page.getByRole("link", { name: "Projects" }).click();
  await page.getByRole("button", { name: "Edit project", exact: true }).click();
  await page.getByLabel("Project name").fill("Atlas Release");
  await page.getByRole("button", { name: "Save project" }).click();
  await expect.poll(() => writes.get("/api/projects/p1")?.name).toBe("Atlas Release");
  await page.getByRole("button", { name: /Prepare workshop/ }).click();
  await page.getByRole("button", { name: "Edit task", exact: true }).click();
  await page.getByLabel("Estimate (hours)").fill("5");
  await page.getByRole("button", { name: "Save task" }).click();
  await expect.poll(() => writes.get("/api/projects/p1/tasks/t1")?.estimated_hours).toBe("5");
  await page.getByRole("button", { name: "Edit time entry" }).click();
  await page.getByLabel("Reason for correction").fill("Verified original timesheet");
  await page.getByRole("button", { name: "Save time correction" }).click();
  await expect.poll(() => writes.get("/api/projects/p1/tasks/t1/time-logs/log1")?.correction_reason).toBe("Verified original timesheet");
});

test("long chat history fits at all audited widths and keeps its controls reachable", async ({ page }) => {
  const operations = await stub(page);
  operations.existingProposal = false;
  operations.sessions = Array.from({ length: 19 }, (_, index) => ({ id: `s${index + 1}`, title: `Session ${index + 1}` }));
  operations.history = Array.from({ length: 45 }, (_, index) => ({ id: `long${index}`, role: index % 2 ? "USER" : "ASSISTANT", content: "മലയാളം".repeat(100) }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  await page.getByRole("link", { name: "AXI assistant" }).click();
  await expect(page.locator(".bubble")).toHaveCount(45);
  await page.getByRole("button", { name: "Draft assignment", exact: true }).click();
  await expect(page.getByRole("button", { name: "Close draft" })).toBeVisible();
  for (const [width, height] of [[1440, 900], [1280, 800], [768, 1024], [390, 844]]) {
    await page.setViewportSize({ width, height });
    const layout = await page.evaluate(() => {
      const stage = document.querySelector(".chat-stage");
      const stream = document.querySelector(".chat-stream");
      const close = document.querySelector(".assignment-draft button").getBoundingClientRect();
      return { pageWidth: document.documentElement.scrollWidth, innerWidth: stage.clientWidth, stageWidth: stage.scrollWidth, streamHeight: stream.scrollHeight, visibleHeight: stream.clientHeight, draftRight: close.right, stageRight: stage.getBoundingClientRect().right };
    });
    expect(layout.pageWidth).toBeLessThanOrEqual(width);
    expect(layout.stageWidth).toBeLessThanOrEqual(layout.innerWidth + 1);
    expect(layout.streamHeight).toBeGreaterThan(layout.visibleHeight);
    expect(layout.draftRight).toBeLessThanOrEqual(layout.stageRight);
  }
  await expect(page.locator(".conversation-list")).toBeHidden();
  await page.getByRole("button", { name: "Browse chats" }).click();
  await expect(page.getByRole("button", { name: "Session 19", exact: true })).toBeVisible();
});

test("chat deletion needs confirmation and removes the selected chat", async ({ page }) => {
  const operations = await stub(page);
  await signIn(page);
  await page.getByRole("link", { name: "AXI assistant" }).click();
  await page.getByRole("button", { name: "Delete Test session" }).click();
  await page.getByRole("button", { name: "Keep chat" }).click();
  expect(operations.deletedChat).toBeUndefined();
  await page.getByRole("button", { name: "Delete Test session" }).click();
  await page.getByRole("button", { name: "Delete conversation", exact: true }).click();
  await expect(page.getByText("No conversations yet.")).toBeVisible();
  expect(operations.deletedChat).toBe(true);
});

test("an admin can manage accounts and inspect the audit summary", async ({ page }) => {
  const operations = await stub(page);
  await signIn(page);
  await page.getByRole("link", { name: "Workforce" }).click();
  await page.getByRole("button", { name: "Change role", exact: true }).click();
  await page.getByRole("combobox", { name: "Account role" }).selectOption("TEAM_LEAD");
  await page.getByRole("button", { name: "Save role" }).click();
  await expect(page.getByRole("row", { name: /employee@example.invalid/ })).toContainText("Team Lead");
  expect(operations.changedRole).toBe("TEAM_LEAD");
  await page.getByRole("button", { name: "Reset password", exact: true }).click();
  await page.getByLabel("Temporary password").fill("fixture-password-reset");
  await page.getByRole("button", { name: "Set temporary password" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Password reset" })).toBeVisible();
  expect(operations.passwordReset).toBe(true);
  await page.getByRole("button", { name: "Audit history" }).click();
  await expect(page.getByText("Account Role Changed")).toBeVisible();
});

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
    navigator.mediaDevices.enumerateDevices = async () => [{ kind: "audioinput", deviceId: "fixture-mic", label: "Fixture microphone" }];
    const play = HTMLMediaElement.prototype.play;
    window.playbackStarts = 0;
    HTMLMediaElement.prototype.play = function () {
      window.playbackStarts++;
      return play.call(this);
    };
    navigator.mediaDevices.getUserMedia = async (constraints) => {
      window.selectedMicrophone = constraints.audio.deviceId?.exact;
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
  await page.getByText("Voice settings", { exact: true }).click();
  await page.getByRole("combobox", { name: "Microphone" }).selectOption("fixture-mic");
  await page.reload();
  await page.getByRole("button", { name: "Start live voice" }).click();
  await expect(page.getByRole("button", { name: "Send voice now" })).toBeDisabled();
  await expect(page.getByRole("status")).toContainText("Listening");
  expect(await page.evaluate(() => window.selectedMicrophone)).toBe("fixture-mic");
  await expect(page.getByRole("region", { name: "AXI live voice" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Message" })).toHaveCount(0);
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
  await expect(status).toContainText("Preparing a reply");
  expect(await page.evaluate(() => window.liveTrack.enabled)).toBe(false);
  await page.evaluate(() => window.speak());
  releaseSpeech();
  await expect(status).toContainText("Playing reply");
  await expect(player).toBeHidden();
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

test("project forms use names and preserve the current assignment on a narrow screen", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const operations = await stub(page);
  await signIn(page);
  const skip = page.getByRole("button", { name: "Skip to content" });
  await skip.focus();
  await skip.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  await page.getByRole("link", { name: "Projects" }).click();
  await page.getByRole("button", { name: "New project", exact: true }).click();
  const lead = page.getByLabel("Project lead");
  await expect(lead.getByRole("option", { name: /Test Lead/ })).toHaveCount(1);
  await expect(lead.getByRole("option", { name: /Inactive Lead/ })).toHaveCount(0);
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await page.getByRole("button", { name: /Prepare workshop/ }).click();
  await expect(page.getByRole("button", { name: "Close task" })).toBeFocused();
  await page.getByRole("button", { name: "Assignment options" }).click();
  await expect(page.getByLabel("Assignee")).toHaveValue("e1");
  await page.getByRole("button", { name: "Update assignment" }).click();
  expect(operations.assignments).toEqual([{ employee_id: "e1", override_reason: null }]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("team lead can manage their board without administrator navigation", async ({ page }) => {
  await stub(page, "TEAM_LEAD");
  await signIn(page);
  await expect(page.getByRole("link", { name: "AXI assistant" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Workforce" })).toHaveCount(0);
  await page.getByRole("link", { name: "Projects" }).click();
  await expect(page.getByRole("button", { name: "New project", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: /Prepare workshop/ }).click();
  await expect(page.getByRole("button", { name: "Assignment options" })).toBeVisible();
  await page.getByRole("link", { name: "Reports" }).click();
  await expect(page.getByRole("button", { name: "Organization", exact: true })).toHaveCount(0);
});

test("cancelling a task or project requires a separate confirmation", async ({ page }) => {
  const operations = await stub(page);
  await signIn(page);
  await page.getByRole("link", { name: "Prepare workshop", exact: true }).click();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Prepare workshop" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Move to" })).toHaveValue("");
  await page.getByRole("button", { name: "Cancel task", exact: true }).click();
  await expect(page.getByText("Cancel Prepare workshop?")).toBeVisible();
  expect(operations.statuses).toEqual([]);
  await page.getByRole("button", { name: "Confirm task cancellation" }).click();
  await expect.poll(() => operations.statuses.length).toBe(1);
  await page.getByRole("button", { name: "Cancel project", exact: true }).click();
  await expect(page.getByText("This will also cancel 1 unfinished task.")).toBeVisible();
  expect(operations.statuses).toHaveLength(1);
  await page.getByRole("button", { name: "Confirm project cancellation" }).click();
  await expect.poll(() => operations.statuses).toEqual([{ status: "CANCELLED" }, { status: "CANCELLED", expected_cancel_count: 1 }]);
});

test("AXI advertises configured actions before the user tries them", async ({ page }) => {
  const operations = await stub(page);
  operations.capabilities = { proposals: true, text: false, voice: false, voice_confirmation: false };
  await signIn(page);
  await page.getByRole("link", { name: "AXI assistant" }).click();
  await expect(page.getByRole("note")).toContainText("You can still draft assignments");
  await expect(page.getByRole("button", { name: "Draft assignment", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Start live voice" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Confirm by voice" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Confirm", exact: true })).toBeVisible();
});

test("guided AXI assignment retries the same draft and waits for approval", async ({ page }) => {
  const operations = await stub(page);
  operations.existingProposal = false;
  await signIn(page);
  await page.getByRole("link", { name: "AXI assistant" }).click();
  await page.getByRole("button", { name: "Draft assignment", exact: true }).click();
  await page.getByLabel("Project", { exact: true }).selectOption("p1");
  await page.getByLabel("Task", { exact: true }).selectOption("t1");
  const assignee = page.getByLabel("Assignee");
  await expect(assignee.getByRole("option", { name: /Unavailable Employee|Test Lead/ })).toHaveCount(0);
  await assignee.selectOption("e2");
  await page.getByRole("button", { name: "Create proposal" }).click();
  await expect(page.getByRole("alert")).toContainText("Try the proposal again.");
  await page.getByRole("button", { name: "Create proposal" }).click();
  await expect(page.getByText("Pending", { exact: true })).toBeVisible();
  expect(operations.drafts).toHaveLength(2);
  expect(operations.drafts[0]).toEqual(operations.drafts[1]);
  expect(operations.drafts[0].proposal).toEqual({ action_type: "ADD_MEMBER_AND_ASSIGN_TASK", task_id: "t1", employee_id: "e2" });
  expect(operations.confirmations).toBe(0);
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.getByText("Executed", { exact: true })).toBeVisible();
  expect(operations.confirmations).toBe(1);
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

test("stale chat refreshes without replaying the user's question", async ({ page }) => {
  const operations = await stub(page);
  operations.history = [{ id: "m2", role: "ASSISTANT", content: "First list", sequence_number: 2 }];
  const sequences = [];
  await page.route("**/api/axi/sessions/s1/messages", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    sequences.push(route.request().postDataJSON().expected_sequence);
    if (sequences.length === 1) {
      operations.history.push({ id: "m4", role: "ASSISTANT", content: "Updated list", sequence_number: 4 });
      return route.fulfill({ status: 409, json: { error: { code: "AXI_SESSION_CHANGED", message: "Review the updated chat." } } });
    }
    return route.fallback();
  });
  await signIn(page);
  await page.getByRole("link", { name: "AXI assistant" }).click();
  await expect(page.getByText("First list")).toBeVisible();
  const input = page.getByLabel("Message", { exact: true });
  await input.fill("Who owns the second one?");
  await input.press("Enter");
  await expect(page.getByText("Updated list")).toBeVisible();
  await expect(input).toHaveValue("Who owns the second one?");
  expect(sequences).toEqual([2]);
  await input.press("Enter");
  await expect(input).toHaveValue("");
  expect(sequences).toEqual([2, 4]);
});

// Isolate UI effort from provider latency. Each route starts with the same unassigned task.
for (const path of ["board", "guided", "chat", "reject"]) {
  test(`offline assignment via ${path}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const ops = await stub(page);
    ops.capabilities = { proposals: true, text: true, voice: false, voice_confirmation: false };
    const title = "Document subscription upgrade edge cases";
    const name = "Asha Menon";
    const history = [];
    const guided = path === "guided" || path === "reject";
    let pending = false, assigned = false, approvals = 0, rejections = 0;
    const prompts = ["What's pending today?", "അത് ആർക്കു കൊടുക്കാം?", "Enna avalkku assign cheytho"];
    await page.route("**/api/**", async route => {
      const request = route.request();
      const url = new URL(request.url()).pathname;
      const reply = json => route.fulfill({ json });
      if (url === "/api/projects") return reply([{ ...project, name: "Billing Platform" }]);
      if (url.endsWith("/p1/tasks")) return reply([{ ...task, title, assigned_employee_id: assigned ? "e1" : null, assigned_employee_name: assigned ? name : null }]);
      if (url.endsWith("/recommendations")) return reply([{ ...candidates[0], full_name: name, remaining_hours: "30" }]);
      if (url.endsWith("/assignment")) {
        expect(request.postDataJSON().employee_id).toBe("e1");
        assigned = true;
        return reply({});
      }
      if (url.endsWith("/messages")) {
        if (request.method() === "GET") return reply(history);
        const turn = request.postDataJSON();
        const index = history.length / 2;
        if (guided) expect(turn.proposal).toMatchObject({ task_id: "t1", employee_id: "e1" });
        else expect(turn).toMatchObject({ content: prompts[index], expected_sequence: history.length });
        pending = guided || index === 2;
        for (const [role, content] of [["USER", turn.content], ["ASSISTANT", pending ? "Proposal ready" : [title, name][index]]]) {
          history.push({ id: String(history.length), sequence_number: history.length + 1, role, content });
        }
        return reply(history.at(-1));
      }
      if (url.endsWith("/pending-actions")) return reply(pending ? [{ ...proposal, status: assigned ? "EXECUTED" : "PENDING",
        proposal: { ...proposal.proposal, task_title: title, employee_name: name, projected_remaining_hours: "26" } }] : []);
      if (url.endsWith("/a1/reject")) {
        expect(pending && !assigned).toBe(true);
        rejections++;
        pending = false;
        return reply({ status: "REJECTED" });
      }
      if (url.endsWith("/a1/confirm")) {
        expect(pending && !assigned).toBe(true);
        approvals++;
        assigned = true;
        return reply({ status: "EXECUTED" });
      }
      return route.fallback();
    });
    await signIn(page);
    const click = (role, name) => page.getByRole(role, { name, exact: true }).click();
    const board = () => click("link", "Projects");
    const card = page.getByRole("button", { name: /Document subscription/ });
    await page.evaluate(() => {
      window.clicks = 0;
      document.addEventListener("click", () => window.clicks++, true);
    });
    const start = Date.now();
    if (path === "board") {
      await board();
      await card.click();
      await click("button", "Assignment options");
      await page.getByLabel("Assignee").selectOption("e1");
      await click("button", "Update assignment");
    } else {
      await click("link", "AXI assistant");
      if (guided) {
        await click("button", "Draft assignment");
        await page.locator("#assignment-project").selectOption("p1");
        await page.locator("#assignment-task").selectOption("t1");
        await page.getByLabel("Assignee").selectOption("e1");
        await click("button", "Create proposal");
      } else {
        const input = page.getByPlaceholder(/Ask AXI/);
        await input.click();
        for (const [index, prompt] of prompts.entries()) {
          await input.fill(prompt);
          await input.press("Enter");
          await expect(page.locator(".bubble")).toHaveCount(2 * (index + 1));
        }
      }
      const confirm = page.getByRole("button", { name: "Confirm", exact: true });
      await expect(confirm).toBeVisible();
      expect(assigned).toBe(false);
      if (path === "reject") await click("button", "Reject");
      else await confirm.click();
      await expect(confirm).toHaveCount(0);
      await board();
    }
    if (path === "reject") {
      await expect(card).toBeVisible();
      await expect(card).not.toContainText(name);
      expect({ rejections, approvals, assigned }).toEqual({ rejections: 1, approvals: 0, assigned: false });
      return;
    }
    await expect(card).toContainText(name);
    const elapsed = Date.now() - start;
    expect(approvals).toBe(path === "board" ? 0 : 1);
    console.log({ path, clicks: await page.evaluate(() => window.clicks), approvals, elapsed });
  });
}
