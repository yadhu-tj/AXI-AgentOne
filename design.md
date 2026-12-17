# AXI Workforce — UI/UX Design Specification

## 1. Visual System & Design Tokens
Defined in [tokens.css](frontend/src/styles/tokens.css), the interface uses a dark-first **Obsidian Glass** aesthetic built for high readability (WCAG AA+) and smooth GPU-composited motion.

### Color Palette
- **Canvas & Surfaces:**
  - `--bg-canvas`: `#060a12`
  - `--bg-surface`: `#0b111e`
  - `--bg-elevated`: `rgba(15, 23, 40, 0.78)` with `backdrop-filter: blur(16px)`
  - `--bg-sidebar`: `rgba(7, 11, 20, 0.92)`
  - `--bg-input`: `rgba(8, 13, 24, 0.85)`
- **Typography:**
  - `--text-primary`: `#f1f5f9`
  - `--text-secondary`: `#cbd5e1`
  - `--text-muted`: `#94a3b8`
  - `--font-sans`: System geometric stack (`Inter`, `Plus Jakarta Sans`, `Segoe UI`, `system-ui`)
  - `--font-mono`: Monospace stack (`JetBrains Mono`, `Cascadia Code`, `ui-monospace`) for task/project/employee codes (`PRJ-*`, `TSK-*`, `EMP-*`)
  - Numeric telemetry and tables use `font-variant-numeric: tabular-nums`.
- **Accents & Semantic Status:**
  - Primary Action Gradient: `#22d3ee` → `#14b8a6` (`--primary-ink`: `#03131a`)
  - Status Pills: Emerald (`active`, `done`, `executed`, `approved`), Sky (`in_progress`, `high`), Violet (`in_review`), Amber (`on_hold`, `pending`, `medium`), Rose (`urgent`, `failed`, `rejected`), Slate (`cancelled`, `expired`, `inactive`).

### Motion & Accessibility
- Easing: `--ease-expo` (`cubic-bezier(0.16, 1, 0.3, 1)`) and `--ease-spring` (`cubic-bezier(0.34, 1.56, 0.64, 1)`).
- All animations and transforms respect `@media (prefers-reduced-motion: reduce)`.
- Keyboard navigation preserves `Skip to content` focus targeting `<main>`, clear focus rings (`2px solid var(--primary)`), and automatic focus management on task detail drawers.

---

## 2. Layout & Component Architecture

### App Shell & Auth ([main.jsx](frontend/src/main.jsx), [styles.css](frontend/src/styles.css))
- **Entrance / Sign-In:** Centered glassmorphic card with top specular highlight, ambient radial backdrop, and glowing `AXI` brand emblem.
- **Sidebar & Topbar:** Sticky `248px` translucent navigation rail with luminous active-route indicator bar; collapses cleanly to a responsive top navigation bar on viewports `<= 760px`.
- **Topbar:** Sticky blurred header displaying the user's role chip and avatar.

### Core UI Primitives ([ui.jsx](frontend/src/ui.jsx))
- **Metrics:** Telemetry cards with subtle top-edge light accent, icon pod, and hover elevation.
- **Panels & Tables:** Blurred glass containers with subtle hairline dividers (`rgba(148, 163, 184, 0.16)`) and row hover highlights.
- **SkillChoices:** Interactive pill-style checkbox chips that highlight when selected.
- **Loading / Empty / Issue:** Orbital spinner (`role="status"`), framed empty state wells, and rose-tinted alert banners (`role="alert"`).

### Projects, Reports & Workforce ([projects.jsx](frontend/src/projects.jsx), [reports.jsx](frontend/src/reports.jsx), [workforce.jsx](frontend/src/workforce.jsx))
- **Kanban Board:** 5-column layout (`To Do`, `In Progress`, `In Review`, `Done`, `Cancelled`) with `data-status` color-coded top accent bars, elevated task cards, and single-column responsive stacking on narrow screens (`<= 480px`).
- **Reports:** Segmented glass tab bar, inline filter controls, and animated status distribution bars.
- **Workforce & Leave:** Searchable paginated directories, capacity overload warnings, and inline approval controls.

---

## 3. Voice Module & AXI Assistant ([axi.jsx](frontend/src/axi.jsx), [voice.mjs](frontend/src/voice.mjs), [workspace.css](frontend/src/workspace.css))

### Live Voice Stage (`VoiceStage`)
- **ChatGPT Voice Layout:** Conversation messages remain open and readable above while the floating Voice Orb and controls sit cleanly at the bottom without any surrounding card box or grid.
- **Fluid Cloud Sphere (`.voice-signal`):**
  - Smooth luminous sphere with drifting internal cloud/plasma gradients (`::before`, `::after`) and soft ambient glow.
  - Scales and glows in real time with `--mic-level` (RMS amplitude) during `listening` and pulses organically during `playing`.
  - Phase-reactive color system via `[data-phase]`:
    - `permission`: Indigo (`#818cf8`)
    - `listening`: Cyan (`#22d3ee`)
    - `processing`: Amber (`#fbbf24`)
    - `playing`: Emerald (`#34d399`)
- **Controls:** `role="status"` readout + compact floating pill dock with `Send voice now` (when listening) and circular `End live voice` (`X`) button.

### Inline Voice HUD & Dictation
- `openRecorder(stream, onFrame, onLevel)` in [voice.mjs](frontend/src/voice.mjs) streams live RMS audio levels to `.voice-hud-meter` during single-shot **Dictate message** and **Confirm by voice** flows while preserving 16 kHz mono WAV capture.
- Chat composer supports `Enter` to send (`Shift+Enter` for newline), voice dictation toggle, and `Voice settings` popover for language (`en-IN` / `ml-IN`) and output device selection.
