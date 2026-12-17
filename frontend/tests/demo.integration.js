import { expect, test } from "@playwright/test";

test("a skilled candidate can be identified, approved, and seen on the task after reload", async ({ page }) => {
  const { AXI_DEMO_TEST_EMAIL: email, AXI_DEMO_PASSWORD: password } = process.env;
  if (!email || !password) throw new Error("Set AXI_DEMO_TEST_EMAIL and AXI_DEMO_PASSWORD for the disposable demo.");

  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Workspace overview" })).toBeVisible();
  const taskLink = page.getByRole("link", { name: "Demo Review accessibility", exact: true });
  const taskHref = await taskLink.getAttribute("href");
  await taskLink.click();
  await expect(page.getByRole("heading", { name: "Demo Review accessibility" })).toBeVisible();
  const card = page.getByRole("button", { name: /Demo Review accessibility/ });
  await expect(card).toContainText("Unassigned");

  await page.getByRole("link", { name: "AXI assistant" }).click();
  await page.getByRole("button", { name: "New conversation" }).click();
  await page.getByRole("button", { name: "Draft assignment", exact: true }).click();
  await page.getByRole("combobox", { name: "Project", exact: true }).selectOption({ label: "Demo Harbor Website" });
  const task = page.getByRole("combobox", { name: "Task", exact: true });
  await task.selectOption(await task.getByRole("option", { name: /Demo Review accessibility/ }).getAttribute("value"));
  await expect(page.getByRole("row", { name: /Demo Asha Menon/ })).toContainText("Missing Demo Accessibility Review");
  await expect(page.getByRole("row", { name: /Demo Neel Varma/ })).toContainText("Meets all required skills");
  const assignee = page.getByRole("combobox", { name: "Assignee" });
  await assignee.selectOption(await assignee.getByRole("option", { name: /Demo Neel Varma/ }).getAttribute("value"));
  await page.getByRole("button", { name: "Create proposal" }).click();
  await expect(page.getByText("Pending", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page.getByText("Executed", { exact: true })).toBeVisible();

  await page.goto(taskHref);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Demo Review accessibility" })).toBeVisible();
  await expect(card).toContainText("Demo Neel Varma");
});
