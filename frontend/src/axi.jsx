import { useEffect, useRef, useState } from "react";
import { AudioLines, Mic, Plus, Search, Send, Settings2, Sparkles, Square, Trash2, Volume2, X } from "lucide-react";
import { api, listAll, post } from "./api";
import { AssignmentDraft } from "./assignment-draft";
import { Badge, Empty, Heading, hours, Issue, Panel, Result, shortDate, useLoad } from "./ui";
import { MAX_RECORD_MS, openRecorder, voiceTurns } from "./voice.mjs";

const microphonePreference = "axi.microphone";

function savedMicrophone() {
  try { return localStorage.getItem(microphonePreference) || ""; } catch { return ""; }
}

async function voiceStep(stage, operation) {
  const start = performance.now();
  try { return await operation(); }
  catch (error) {
    if (error.name === "AbortError") throw error;
    const hint = error.status === 429 ? " A request limit was reached. Wait before trying again."
      : error.status === 504 ? " The service timed out. Try again or continue in text." : ` ${error.message}`;
    throw new Error(`${stage} failed.${hint}`, { cause: error });
  } finally {
    performance.measure(`AXI voice: ${stage}`, { start, end: performance.now() });
  }
}

export function Axi() {
  const sessions = useLoad((signal) => listAll("/api/axi/sessions", signal), "axi-sessions");
  const capabilities = useLoad((signal) => api("/api/axi/capabilities", { signal }), "axi-capabilities");
  const [selected, select] = useState(null);
  const [sessionFilter, setSessionFilter] = useState("");
  const [conversationsOpen, setConversationsOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [deleting, setDeleting] = useState(null);
  return <>
    <Heading title="AXI assistant" action={<button className="primary" disabled={busy} onClick={async () => {
      setBusy(true); setError(null);
      try { const session = await post("/api/axi/sessions", {}); select(session.id); sessions.reload(); }
      catch (failure) { setError(failure); } finally { setBusy(false); }
    }}><Plus size={16} /> New conversation</button>}>Ask about your workforce or draft an assignment for review.</Heading>
    <Issue error={error} />
    <Issue error={capabilities.error} retry={capabilities.reload} />
    {capabilities.data && (!capabilities.data.text || !capabilities.data.voice) && <p className="notice" role="note">
      {!capabilities.data.text && (capabilities.data.proposals ? "AXI text answers are unavailable. You can still draft assignments." : "AXI is disabled. Existing proposals can still be reviewed.")}
      {!capabilities.data.voice && " Voice is off or unconfigured."}
    </p>}
    <Result state={sessions}>{(rows) => {
      const term = sessionFilter.trim().toLowerCase();
      const filtered = term ? rows.filter((row) => (row.title || "").toLowerCase().includes(term)) : rows;
      const session = rows.find((row) => row.id === selected) || rows[0];
      return <div className="axi-layout">
        <section aria-label="Conversations" className={`conversation-rail${conversationsOpen ? " conversation-open" : ""}`}>
          <header className="rail-header">
            <h2>Conversations</h2>
            <span className="count-pill" aria-label={`${rows.length} sessions`}>{rows.length}</span>
            <button type="button" className="secondary conversation-mobile-toggle" aria-expanded={conversationsOpen} aria-controls="conversation-list" onClick={() => setConversationsOpen(!conversationsOpen)}>{conversationsOpen ? "Hide chats" : "Browse chats"}</button>
          </header>
          {rows.length > 0 && <label className="rail-search">
            <span className="sr-only">Filter sessions</span>
            <Search size={15} aria-hidden="true" />
            <input type="search" value={sessionFilter} onChange={(event) => setSessionFilter(event.target.value)} placeholder="Filter sessions…" />
          </label>}
          <div id="conversation-list" className="conversation-list">
            {filtered.length ? filtered.map((row) => <div className="conversation-entry" key={row.id}><button className={session?.id === row.id ? "active" : ""} onClick={() => { select(row.id); setConversationsOpen(false); }}>
              <span className="session-title">{chatTitle(row)}</span>
              {row.closed_at && <small>Closed</small>}
            </button><button className="conversation-delete" aria-label={`Delete ${chatTitle(row)}`} title="Delete conversation" onClick={() => { setError(null); setDeleting(row); }}><Trash2 size={16} aria-hidden="true" /></button></div>) : <Empty>{rows.length ? "No matching sessions." : "No conversations yet."}</Empty>}
          </div>
          {deleting && <div className="cancellation">
            <p>Delete <strong>{chatTitle(deleting)}</strong>?</p>
            <small>This removes the messages and dismisses any pending proposal. Completed assignments are kept.</small>
            <div className="toolbar"><button className="primary" disabled={busy} onClick={async () => {
              setBusy(true); setError(null);
              try {
                await api(`/api/axi/sessions/${deleting.id}`, { method: "DELETE" });
                if (session?.id === deleting.id) select(rows.find((row) => row.id !== deleting.id)?.id || null);
                setDeleting(null); sessions.reload();
              } catch (failure) { setError(failure); } finally { setBusy(false); }
            }}>Delete conversation</button><button className="secondary" disabled={busy} onClick={() => setDeleting(null)}>Keep chat</button></div>
          </div>}
        </section>
        {session ? <Chat key={session.id} session={session} capabilities={capabilities.data} onClose={sessions.reload} /> : <Panel className="axi-empty-stage"><Empty>Start a conversation to ask AXI about your workspace.</Empty></Panel>}
      </div>;
    }}</Result>
  </>;
}

function chatTitle(row) {
  return row.title || `Conversation · ${shortDate(row.created_at)}`;
}

function Chat({ session, capabilities, onClose }) {
  const endpoint = `/api/axi/sessions/${session.id}`;
  const history = useLoad((signal) => listAll(`${endpoint}/messages`, signal), session.id);
  const proposals = useLoad((signal) => listAll("/api/pending-actions", signal, { session_id: session.id }), session.id);
  const [draft, setDraft] = useState("");
  const [spoken, setSpoken] = useState("en-IN");
  const [sending, setSending] = useState(false);
  const [decision, setDecision] = useState(null);
  const [drafting, setDrafting] = useState(false);
  const [error, setError] = useState(null);
  const request = useRef(null);
  const stream = useRef(null);
  const dock = useRef(null);
  const voice = useVoice(setError);
  const live = voice.state?.kind === "live";
  const voiceChat = Boolean(capabilities?.text && capabilities?.voice);
  const reload = () => { history.reload(); proposals.reload(); };
  useEffect(() => {
    const viewport = stream.current;
    if (viewport) viewport.scrollTop = drafting || error ? 0 : viewport.scrollHeight;
  }, [history.data?.length, drafting, error]);
  useEffect(() => {
    if (live) dock.current?.scrollIntoView({ block: "nearest" });
  }, [live]);
  const send = async (event) => {
    event?.preventDefault?.();
    const content = draft.trim();
    if (!content || sending || !(capabilities?.text || capabilities?.proposals)) return;
    if (request.current?.content !== content) request.current = { content, client_request_id: crypto.randomUUID() };
    setSending(true); setError(null);
    try {
      await post(`${endpoint}/messages`, { ...request.current, expected_sequence: history.data?.at(-1)?.sequence_number ?? 0 });
      request.current = null; setDraft(""); reload();
    } catch (failure) {
      if (failure.code === "AXI_SESSION_CHANGED") reload();
      setError(failure);
    } finally { setSending(false); }
  };
  const resolve = async (proposal, operation) => {
    setDecision(proposal.id); setError(null);
    try { await post(`/api/pending-actions/${proposal.id}/${operation}`); proposals.reload(); }
    catch (failure) { setError(failure); } finally { setDecision(null); }
  };
  const recordSpeech = () => voice.record("message", null, async (audio, _, signal) => {
    const result = await voiceStep("Transcription", () => post(`${endpoint}/voice/transcribe?language=${spoken}`, audio, { signal }));
    if (!result.transcript.trim()) throw new Error("No speech recognized. Check your microphone and try again.");
    setDraft(result.transcript);
  });
  const startLive = () => voice.live(async (audio, signal) => {
    const { transcript } = await voiceStep("Transcription", () => post(`${endpoint}/voice/transcribe?language=${spoken}`, audio, { signal }));
    if (signal.aborted) return null;
    if (!transcript.trim()) {
      setError(new Error("No speech recognized. Try saying it again or check your microphone."));
      return null;
    }
    const reply = await voiceStep("AXI reply", () => post(`${endpoint}/messages`, { content: transcript.trim(), client_request_id: crypto.randomUUID() }, { signal }));
    reload();
    if (signal.aborted) return null;
    return voiceStep("Spoken playback", () => post(`${endpoint}/messages/${reply.id}/speech?language=${spoken}`, undefined, { signal }));
  });
  const recordApproval = (proposal) => {
    const action = `/api/pending-actions/${proposal.id}`;
    return voice.record(proposal.id, (signal) => post(`${action}/voice-challenge`, undefined, { signal }),
      async (audio, challenge, signal) => {
        const result = await post(`${action}/voice-confirm`, audio, { signal, headers: { "X-AXI-Voice-Challenge": challenge.nonce } });
        proposals.reload();
        if (result.status === "FAILED") throw new Error(result.result?.code?.replaceAll("_", " ") || "Assignment failed.");
      });
  };
  const pendingCount = proposals.data?.filter((item) => item.status === "PENDING").length || 0;
  return <>
    <header className="chat-toolbar">
      <div className="chat-session-meta">
        <h2>{session.title || "Conversation"}</h2>
        <Badge value={session.closed_at ? "EXPIRED" : "ACTIVE"} />
      </div>
      <div className="toolbar">
          {!session.closed_at && <details className="voice-settings" onToggle={(event) => { if (event.currentTarget.open) void voice.loadDevices(); }}>
          <summary><Settings2 size={16} aria-hidden="true" /> Voice settings</summary>
          <div className="voice-settings-fields">
            <label>Voice language<select value={spoken} disabled={Boolean(voice.state)} onChange={(event) => setSpoken(event.target.value)}><option value="en-IN">English (India) — en-IN</option><option value="ml-IN">Malayalam + English — ml-IN</option></select></label>
            <label>Microphone<select disabled={Boolean(voice.state)} value={voice.input} onChange={(event) => voice.changeInput(event.target.value)}><option value="">System default</option>{voice.input && !voice.inputs.some((device) => device.deviceId === voice.input) && <option value={voice.input}>Saved microphone</option>}{voice.inputs.map((device) => <option key={device.deviceId} value={device.deviceId}>{device.label}</option>)}</select></label>
            {voice.outputs.length > 0 && <label>Audio output<select value={voice.output} onChange={(event) => voice.changeOutput(event.target.value)}><option value="">System default</option>{voice.outputs.map((device) => <option key={device.deviceId} value={device.deviceId}>{device.label}</option>)}</select></label>}
          </div>
        </details>}
        {!session.closed_at && !live && capabilities?.proposals && <button className="secondary" disabled={Boolean(voice.state) || sending || proposals.loading} onClick={() => {
          if (!drafting && proposals.data?.some((proposal) => proposal.status === "PENDING" && (!proposal.expires_at || Date.parse(proposal.expires_at) > Date.now()))) {
            setError(new Error("Confirm or reject the current proposal before drafting another."));
            return;
          }
          setError(null); setDrafting(!drafting);
        }} aria-expanded={drafting}>Draft assignment</button>}
        {!session.closed_at && <button className="secondary" onClick={async () => {
          voice.cancel(); try { await post(`${endpoint}/close`); onClose(); } catch (failure) { setError(failure); }
        }}>Close conversation</button>}
        {!session.closed_at && !live && voiceChat && <button className="primary" disabled={Boolean(voice.state) || sending} onClick={startLive}><AudioLines size={17} /> Start live voice</button>}
      </div>
    </header>

    <section className="chat-stage">
      <div className="chat-stream" ref={stream} tabIndex={0} role="region" aria-label="Chat transcript">
        <Issue error={error} />
        {drafting && !session.closed_at && !live && <AssignmentDraft endpoint={endpoint} onCancel={() => setDrafting(false)} onCreated={() => { setDrafting(false); reload(); }} />}
        <div className="messages" aria-live="polite"><Result state={history}>{(rows) => rows.length ? <>{rows.map((message) =>
          <article className={`bubble ${message.role === "USER" ? "user" : "assistant"}`} key={message.id}>
            <div className="bubble-label">{message.role === "USER" ? "You" : <><Sparkles size={14} /> AXI Assistant</>}</div>
            <p>{message.role === "USER" ? message.content : message.content.split(/\*\*([^*]+)\*\*/g).map((part, index) => index % 2 ? <strong key={index}>{part}</strong> : part)}</p>
            {message.role !== "USER" && !session.closed_at && capabilities?.voice && <button className="link" disabled={Boolean(voice.state)} onClick={() => voice.play((signal) => post(`${endpoint}/messages/${message.id}/speech?language=${spoken}`, undefined, { signal }))}><Volume2 size={15} /> Play reply</button>}
          </article>)}</> : <Empty>Ask a question to start this conversation.</Empty>}</Result></div>
      </div>

      <div className="chat-dock" ref={dock}>
        <audio ref={voice.player} controls={!live} hidden={live || voice.state?.phase !== "playing"} aria-label="AXI reply audio" />
        {voice.state && !live && <div className="voice-status" role="status">
          <span className="voice-hud-meter" data-phase={voice.state.phase} ref={voice.signal} aria-hidden="true">
            <span /><span /><span /><span /><span />
          </span>
          <span>{voice.state.phase === "playing" ? "Playing reply" : voice.state.phase === "permission" ? "Waiting for microphone" : voice.state.phase === "recording" ? "Recording…" : "Processing audio…"}</span>
          {voice.state.phase === "recording" && <button className="secondary" onClick={voice.stop}><Square size={14} /> Finish recording</button>}
          {voice.state.phase === "recording" && voice.state.kind !== "message" && <span className="voice-phrase-hint">Say “Confirm assignment”, “Reject assignment”, or a supported Malayalam phrase.</span>}
          <button className="link" onClick={voice.cancel}>{voice.state.phase === "playing" ? "Stop playback" : "Cancel audio"}</button>
        </div>}
        {live && <VoiceStage voice={voice} />}
      {!session.closed_at && !live && (capabilities?.text || capabilities?.proposals) && <form className="composer" onSubmit={send}>
          <label className="sr-only" htmlFor="message">Message</label>
          <textarea id="message" value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); send(event); }
          }} maxLength={2000} placeholder="Ask AXI about weekly capacity, leave, or task assignments… (Enter to send)" rows={2} />
          <div className="composer-bar">
            <div className="composer-left">
              {voiceChat && <button type="button" className="secondary composer-mic" aria-label="Dictate message" onClick={recordSpeech} disabled={Boolean(voice.state)}><Mic size={17} /></button>}
              <span className="composer-hint">{voiceChat ? `Dictate (${spoken}) · ` : ""}Shift+Enter for newline</span>
            </div>
            <button className="primary" disabled={sending || !draft.trim()}><Send size={16} />{sending ? "Sending…" : "Send"}</button>
          </div>
        </form>}
      </div>
    </section>

    <aside aria-label="Pending proposals" className="proposals-rail">
      <header className="rail-header">
        <h2>Pending proposals</h2>
        {pendingCount > 0 && <span className="badge badge-pending">{pendingCount} awaiting</span>}
      </header>
      <Result state={proposals}>{(rows) => rows.length > 0 ? <div className="proposals">{rows.map((proposal) =>
        <article className="proposal" key={proposal.id}>
          <div className="proposal-head">
            <strong>{proposal.action_type === "ADD_MEMBER_AND_ASSIGN_TASK" ? "Add member and assign" : "Assignment proposal"}</strong>
            <Badge value={proposal.status} />
          </div>
          {proposal.proposal && <>
            <p className="proposal-title">{proposal.proposal.task_title}</p>
            <p className="proposal-code">{proposal.proposal.task_code} · {hours(proposal.proposal.estimated_hours)} est</p>
            <p className="proposal-meta">{proposal.proposal.employee_name}</p>
            <small>{proposal.proposal.project_name && `${proposal.proposal.project_name} · `}{hours(proposal.proposal.projected_remaining_hours)} remaining after assignment</small>
          </>}
          {proposal.result && proposal.status === "FAILED" && <small className="proposal-error">{proposal.result.code.toLowerCase().replaceAll("_", " ")}</small>}
          {proposal.status === "PENDING" && !session.closed_at && <div className="toolbar">
            <button className="primary" disabled={Boolean(decision)} onClick={() => resolve(proposal, "confirm")}>Confirm</button>
            {capabilities?.voice_confirmation && <button className="secondary" disabled={Boolean(voice.state) || Boolean(decision)} onClick={() => recordApproval(proposal)}><Mic size={15} /> Confirm by voice</button>}
            <button className="danger-link" disabled={Boolean(decision)} onClick={() => resolve(proposal, "reject")}>Reject</button>
          </div>}
        </article>
      )}</div> : <Empty>No proposals in this session.</Empty>}</Result>
      <footer className="audio-profile">
        <span>Audio profile</span>
        <code>{spoken} · 16 kHz PCM</code>
      </footer>
    </aside>
  </>;
}

const livePhases = {
  permission: ["Waiting for microphone", "Allow microphone access to start."],
  listening: ["Listening…", "Speak naturally. Auto-sends after 550ms silence."],
  processing: ["Preparing a reply…", "Your question is with AXI."],
  playing: ["Playing reply", "AXI listens again once the reply finishes."],
};

function VoiceStage({ voice }) {
  const { phase } = voice.state;
  const [label, hint] = livePhases[phase];
  return <section className="voice-stage" data-phase={phase} aria-label="AXI live voice">
    <div className="voice-stage-main">
      <div className="voice-orb-shell" aria-hidden="true">
        <span className="voice-ring" />
        <div className="voice-signal" ref={voice.signal}>
          <AudioLines size={22} />
        </div>
      </div>
    <div role="status" className="voice-stage-status"><strong>{label}</strong><p>{hint}</p>{phase === "listening" && <small>{voice.microphone} · {voice.hasSignal ? "Audio detected" : "Waiting for mic signal"}</small>}</div>
    </div>
    <div className="voice-stage-actions">
      {phase === "listening" && <button className="voice-send" disabled={!voice.hasSignal} onClick={voice.sendTurn}>Send voice now</button>}
      <button className="voice-end" onClick={voice.cancel} aria-label="End live voice"><X size={16} aria-hidden="true" /> End</button>
    </div>
  </section>;
}

function useVoice(setError) {
  const [state, setState] = useState(null);
  const [outputs, setOutputs] = useState([]);
  const [output, setOutput] = useState("");
  const [inputs, setInputs] = useState([]);
  const [input, setInput] = useState(savedMicrophone);
  const [microphone, setMicrophone] = useState("");
  const [hasSignal, setHasSignal] = useState(false);
  const active = useRef(null);
  const signal = useRef(null);
  const player = useRef(null);
  async function loadDevices() {
    const devices = await navigator.mediaDevices?.enumerateDevices?.().catch(() => []) || [];
    const named = devices.filter((device) => device.label && !["", "default", "communications"].includes(device.deviceId));
    setInputs(named.filter((device) => device.kind === "audioinput"));
    setOutputs(player.current?.setSinkId ? named.filter((device) => device.kind === "audiooutput") : []);
  }
  async function openInput(options) {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("Microphone access requires localhost or HTTPS.");
    try {
      return { stream: await navigator.mediaDevices.getUserMedia({ audio: { ...options, ...(input && { deviceId: { exact: input } }) } }), fallback: false };
    } catch (error) {
      if (input && ["NotFoundError", "OverconstrainedError"].includes(error.name)) {
        return { stream: await navigator.mediaDevices.getUserMedia({ audio: options }), fallback: true };
      }
      throw error;
    }
  }
  function describeInput(stream, fallback) {
    const name = stream.getAudioTracks()[0]?.label || "System default microphone";
    setMicrophone(fallback ? `${name} (saved microphone unavailable)` : name);
    if (fallback) setError(new Error(`Your saved microphone is unavailable. AXI opened ${name}.`));
    void loadDevices();
  }
  function finish(run) {
    if (active.current !== run) return;
    dispose(run);
    active.current = null;
    setState(null);
  }
  function dispose(run) {
    clearTimeout(run.timer);
    run.controller.abort();
    run.recorder?.stop();
    run.recorder = null;
    run.stream?.getTracks().forEach((track) => track.stop());
    releasePlayback(run);
  }
  function releasePlayback(run) {
    if (!run.player) return;
    run.player.onended = null;
    run.player.onerror = null;
    run.player.pause();
    run.player.removeAttribute("src");
    run.player.load();
    URL.revokeObjectURL(run.url);
    run.player = null;
  }
  useEffect(() => () => {
    const run = active.current;
    active.current = null;
    if (run) dispose(run);
  }, []);
  function begin(phase, kind) {
    if (active.current) return null;
    const run = { controller: new AbortController(), phase, kind };
    active.current = run;
    setState({ phase, kind });
    setError(null);
    return run;
  }
  function failed(run, error) {
    if (active.current !== run) return;
    if (error.name === "NotAllowedError") {
      const message = run.kind === "playback" ? "The browser blocked audio playback." : "Microphone access was denied. You can type or use the Confirm button.";
      setError(new Error(message));
    } else setError(error);
    finish(run);
  }
  function phase(run, value) {
    run.phase = value;
    setState({ phase: value, kind: run.kind });
  }
  async function playReply(run, audio, ended, playbackFailed) {
    run.url = URL.createObjectURL(audio);
    run.player = player.current;
    run.player.src = run.url;
    run.player.onended = ended;
    run.player.onerror = () => playbackFailed(new Error("Audio playback failed. The reply is in the conversation."));
    phase(run, "playing");
    const url = run.url;
    try { await run.player.play(); }
    catch (error) {
      if (active.current !== run || run.phase !== "playing" || run.url !== url) return;
      playbackFailed(error.name === "NotAllowedError" ? new Error("Chrome blocked playback. Use Play reply to start it manually.", { cause: error }) : error);
    }
  }
  return {
    state,
    signal,
    player,
    outputs,
    output,
    inputs,
    input,
    microphone,
    hasSignal,
    loadDevices,
    changeInput(deviceId) {
      setInput(deviceId); setError(null);
      try {
        if (deviceId) localStorage.setItem(microphonePreference, deviceId);
        else localStorage.removeItem(microphonePreference);
      } catch { /* The current chat can still use the selection. */ }
    },
    async changeOutput(deviceId) {
      try {
        await player.current.setSinkId(deviceId);
        setOutput(deviceId);
        setError(null);
      } catch {
        setError(new Error("Chrome could not switch to that audio output. Choose System default or check Windows sound settings."));
      }
    },
    cancel: () => active.current && finish(active.current),
    stop: () => active.current?.stop?.(),
    sendTurn: () => {
      const run = active.current;
      if (run?.phase === "listening" && !run.flush()) {
        setError(new Error("No audio was captured. Speak and check whether the bars move. If they stay flat, end live voice and choose another microphone in Voice settings."));
      }
    },
    async live(exchange) {
      const run = begin("permission", "live");
      if (!run) return;
      try {
        const captureStart = performance.now();
        const { stream, fallback } = await openInput({ channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true });
        if (active.current !== run) { stream.getTracks().forEach((track) => track.stop()); return; }
        run.stream = stream;
        describeInput(stream, fallback);
        const track = stream.getAudioTracks()[0];
        setHasSignal(false);
        track.addEventListener("ended", () => failed(run, new Error("The microphone disconnected.")), { once: true });
        const listen = () => {
          if (active.current !== run) return;
          releasePlayback(run);
          track.enabled = true;
          setHasSignal(false);
          phase(run, "listening");
        };
        const turns = voiceTurns(async (audio) => {
          track.enabled = false;
          phase(run, "processing");
          setError(null);
          try {
            const speech = await exchange(audio, run.controller.signal);
            if (active.current !== run) return;
            if (!speech) { listen(); return; }
            await playReply(run, speech, listen, (error) => {
              if (active.current !== run) return;
              setError(error);
              if (error.cause?.name === "NotAllowedError") finish(run);
              else listen();
            });
          } catch (error) {
            if (active.current !== run) return;
            setError(error);
            listen();
          }
        }, (level) => {
          signal.current?.style.setProperty("--mic-level", Math.min(1, Math.sqrt(level) * 4));
          if (level >= 0.0003) setHasSignal(true);
        });
        run.flush = turns.flush;
        run.recorder = openRecorder(stream, (samples, rate) => {
          if (active.current === run && run.phase === "listening") turns.feed(samples, rate);
        });
        await run.recorder.ready;
        if (active.current === run) {
          performance.measure("AXI voice: Microphone ready", { start: captureStart, end: performance.now() });
          phase(run, "listening");
        }
      } catch (error) { failed(run, error); }
    },
    async record(kind, openChallenge, send) {
      const run = begin("permission", kind);
      if (!run) return;
      try {
        const { stream, fallback } = await openInput({ channelCount: 1, echoCancellation: true });
        if (active.current !== run) { stream.getTracks().forEach((track) => track.stop()); return; }
        run.stream = stream;
        describeInput(stream, fallback);
        // Wait for permission before requesting a short-lived confirmation challenge.
        for (const track of stream.getTracks()) track.enabled = false;
        const challenge = openChallenge ? await openChallenge(run.controller.signal) : null;
        if (active.current !== run) return;
        for (const track of stream.getTracks()) track.enabled = true;
        run.recorder = openRecorder(stream, undefined, (level) => {
          signal.current?.style.setProperty("--mic-level", Math.min(1, Math.sqrt(level) * 4));
        });
        await run.recorder.ready;
        if (active.current !== run) return;
        run.phase = "recording";
        setState({ phase: "recording", kind });
        run.stop = async () => {
          if (active.current !== run || run.phase !== "recording") return;
          clearTimeout(run.timer);
          run.phase = "processing";
          const audio = run.recorder.stop();
          run.recorder = null;
          setState({ phase: "processing", kind });
          try { await send(audio, challenge, run.controller.signal); finish(run); }
          catch (error) { failed(run, error); }
        };
        const delay = challenge ? Math.min(MAX_RECORD_MS, Date.parse(challenge.expires_at) - Date.now() - 2200) : MAX_RECORD_MS;
        if (delay <= 0) throw new Error("The voice challenge expired. Start another recording or confirm by button.");
        run.timer = setTimeout(run.stop, delay);
      } catch (error) { failed(run, error); }
    },
    async play(load) {
      const run = begin("processing", "playback");
      if (!run) return;
      try {
        const audio = await load(run.controller.signal);
        if (active.current !== run) return;
        await playReply(run, audio, () => finish(run), (error) => failed(run, error));
      } catch (error) { failed(run, error); }
    },
  };
}
