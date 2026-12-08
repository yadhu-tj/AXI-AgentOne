import { useEffect, useRef, useState } from "react";
import { Mic, Plus, Send, Sparkles, Square, Volume2 } from "lucide-react";
import { listAll, post } from "./api";
import { Badge, Empty, Heading, hours, Issue, Panel, Result, shortDate, useLoad } from "./ui";
import { MAX_RECORD_MS, openRecorder, voiceTurns } from "./voice.mjs";

export function Axi() {
  const sessions = useLoad((signal) => listAll("/api/axi/sessions", signal), "axi-sessions");
  const [selected, select] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  return <>
    <Heading title="AXI assistant" action={<button className="primary" disabled={busy} onClick={async () => {
      setBusy(true); setError(null);
      try { const session = await post("/api/axi/sessions", {}); select(session.id); sessions.reload(); }
      catch (failure) { setError(failure); } finally { setBusy(false); }
    }}><Plus size={16} /> New conversation</button>}>Ask about your workforce or draft an assignment for review.</Heading>
    <Issue error={error} />
    <Result state={sessions}>{(rows) => {
      const session = rows.find((row) => row.id === selected) || rows[0];
      return <div className="axi-layout"><Panel title="Conversations" className="conversation-list">
        {rows.length ? rows.map((row) => <button key={row.id} className={session?.id === row.id ? "active" : ""} onClick={() => select(row.id)}>{row.title || `Conversation · ${shortDate(row.created_at)}`}{row.closed_at && <small>Closed</small>}</button>) : <Empty>No conversations yet.</Empty>}
      </Panel>
      {session ? <Chat key={session.id} session={session} onClose={sessions.reload} /> : <Panel><Empty>Start a conversation to ask AXI about your workspace.</Empty></Panel>}</div>;
    }}</Result>
  </>;
}

function Chat({ session, onClose }) {
  const endpoint = `/api/axi/sessions/${session.id}`;
  const history = useLoad((signal) => listAll(`${endpoint}/messages`, signal), session.id);
  const proposals = useLoad((signal) => listAll("/api/pending-actions", signal, { session_id: session.id }), session.id);
  const [draft, setDraft] = useState("");
  const [spoken, setSpoken] = useState("en-IN");
  const [sending, setSending] = useState(false);
  const [decision, setDecision] = useState(null);
  const [error, setError] = useState(null);
  const request = useRef(null);
  const voice = useVoice(setError);
  const reload = () => { history.reload(); proposals.reload(); };
  const send = async (event) => {
    event.preventDefault();
    const content = draft.trim();
    if (!content || sending) return;
    if (request.current?.content !== content) request.current = { content, client_request_id: crypto.randomUUID() };
    setSending(true); setError(null);
    try {
      await post(`${endpoint}/messages`, request.current);
      request.current = null; setDraft(""); reload();
    } catch (failure) { setError(failure); } finally { setSending(false); }
  };
  const resolve = async (proposal, operation) => {
    setDecision(proposal.id); setError(null);
    try { await post(`/api/pending-actions/${proposal.id}/${operation}`); proposals.reload(); }
    catch (failure) { setError(failure); } finally { setDecision(null); }
  };
  const recordSpeech = () => voice.record("message", null, async (audio, _, signal) => {
    const result = await post(`${endpoint}/voice/transcribe?language=${spoken}`, audio, { signal });
    if (!result.transcript.trim()) throw new Error("No speech recognized. Check your microphone and try again.");
    setDraft(result.transcript);
  });
  const startLive = () => voice.live(async (audio, signal) => {
    const { transcript } = await post(`${endpoint}/voice/transcribe?language=${spoken}`, audio, { signal });
    if (signal.aborted) return null;
    if (!transcript.trim()) {
      setError(new Error("No speech recognized. Try saying it again or check your microphone."));
      return null;
    }
    const reply = await post(`${endpoint}/messages`, { content: transcript.trim(), client_request_id: crypto.randomUUID() }, { signal });
    reload();
    if (signal.aborted) return null;
    return post(`${endpoint}/messages/${reply.id}/speech?language=${spoken}`, undefined, { signal });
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
  return <Panel title={session.title || "Conversation"} className="chat" action={<div className="toolbar">
    <label className="inline-label">Voice language<select value={spoken} disabled={Boolean(voice.state)} onChange={(event) => setSpoken(event.target.value)}><option value="en-IN">English</option><option value="ml-IN">Malayalam + English</option></select></label>
    {voice.outputs.length > 0 && <label className="inline-label">Audio output<select value={voice.output} onChange={(event) => voice.changeOutput(event.target.value)}><option value="">System default</option>{voice.outputs.map((device) => <option key={device.deviceId} value={device.deviceId}>{device.label}</option>)}</select></label>}
    {!session.closed_at && voice.state?.kind !== "live" && <button className="primary" disabled={Boolean(voice.state) || sending} onClick={startLive}><Mic size={16} /> Start live voice</button>}
    {!session.closed_at && <button className="secondary" onClick={async () => {
      voice.cancel(); try { await post(`${endpoint}/close`); onClose(); } catch (failure) { setError(failure); }
    }}>Close conversation</button>}
  </div>}>
    <Issue error={error} />
    <audio ref={voice.player} controls hidden={voice.state?.phase !== "playing"} aria-label="AXI reply audio" />
    {voice.state && <div className="voice-status" role="status">
      {voice.state.phase === "listening" ? "Listening…" : voice.state.phase === "playing" ? "Playing reply" : voice.state.phase === "permission" ? "Waiting for microphone" : voice.state.phase === "recording" ? "Recording…" : "Processing audio…"}
      {voice.state.phase === "listening" && <label className="inline-label">Mic level <meter ref={voice.meter} min="0" max="1" defaultValue="0" /></label>}
      {voice.state.phase === "listening" && <button className="secondary" onClick={voice.sendTurn}>Send voice now</button>}
      {voice.state.phase === "recording" && <button className="secondary" onClick={voice.stop}><Square size={14} /> Finish recording</button>}
      {voice.state.phase === "recording" && voice.state.kind !== "message" && <span>Say “Confirm assignment”, “Reject assignment”, or a supported Malayalam phrase.</span>}
      <button className="link" onClick={voice.cancel}>{voice.state.kind === "live" ? "End live voice" : voice.state.phase === "playing" ? "Stop playback" : "Cancel audio"}</button>
    </div>}
    <div className="messages" aria-live="polite"><Result state={history}>{(rows) => rows.length ? rows.map((message) =>
      <article className={`bubble ${message.role === "USER" ? "user" : "assistant"}`} key={message.id}>
        <div className="bubble-label">{message.role === "USER" ? "You" : <><Sparkles size={14} /> AXI</>}</div><p>{message.role === "USER" ? message.content : message.content.split(/\*\*([^*]+)\*\*/g).map((part, index) => index % 2 ? <strong key={index}>{part}</strong> : part)}</p>
        {message.role !== "USER" && !session.closed_at && <button className="link" disabled={Boolean(voice.state)} onClick={() => voice.play((signal) => post(`${endpoint}/messages/${message.id}/speech?language=${spoken}`, undefined, { signal }))}><Volume2 size={15} /> Play reply</button>}
      </article>) : <Empty>Ask a question to start this conversation.</Empty>}</Result></div>
    <Result state={proposals}>{(rows) => rows.length > 0 && <div className="proposals">{rows.map((proposal) =>
      <article className="proposal" key={proposal.id}><div className="proposal-head"><strong>{proposal.action_type === "ADD_MEMBER_AND_ASSIGN_TASK" ? "Add member and assign" : "Assignment proposal"}</strong><Badge value={proposal.status} /></div>
        {proposal.proposal && <><p>{proposal.proposal.task_code} · {proposal.proposal.task_title}</p><p>{proposal.proposal.employee_name} · {hours(proposal.proposal.estimated_hours)} estimated</p><small>{hours(proposal.proposal.projected_remaining_hours)} remaining after assignment</small></>}
        {proposal.result && <small>{proposal.result.code.toLowerCase().replaceAll("_", " ")}</small>}
        {proposal.status === "PENDING" && !session.closed_at && <div className="toolbar"><button className="primary" disabled={Boolean(decision)} onClick={() => resolve(proposal, "confirm")}>Confirm</button><button className="secondary" disabled={Boolean(decision)} onClick={() => resolve(proposal, "reject")}>Reject</button><button className="secondary" disabled={Boolean(voice.state) || Boolean(decision)} onClick={() => recordApproval(proposal)}><Mic size={15} /> Confirm by voice</button></div>}
      </article>
    )}</div>}</Result>
    {!session.closed_at && <form className="composer" onSubmit={send}>
      <label className="sr-only" htmlFor="message">Message</label><textarea id="message" value={draft} onChange={(event) => setDraft(event.target.value)} maxLength={2000} placeholder="Ask AXI about your workspace…" rows={2} />
      <button type="button" className="secondary" aria-label="Dictate message" onClick={recordSpeech} disabled={Boolean(voice.state)}><Mic size={18} /></button>
      <button className="primary" disabled={sending || voice.state?.kind === "live" || !draft.trim()}><Send size={16} />{sending ? "Sending…" : "Send"}</button>
    </form>}
  </Panel>;
}

function useVoice(setError) {
  const [state, setState] = useState(null);
  const [outputs, setOutputs] = useState([]);
  const [output, setOutput] = useState("");
  const active = useRef(null);
  const meter = useRef(null);
  const player = useRef(null);
  async function loadOutputs() {
    if (!player.current?.setSinkId) return;
    const devices = await navigator.mediaDevices.enumerateDevices().catch(() => []);
    setOutputs(devices.filter((device) => device.kind === "audiooutput" && device.label && !["", "default", "communications"].includes(device.deviceId)));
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
    meter,
    player,
    outputs,
    output,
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
        setError(new Error("No microphone input detected. Select an active microphone in Chrome, then speak or try again."));
      }
    },
    async live(exchange) {
      const run = begin("permission", "live");
      if (!run) return;
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw new Error("Microphone access requires localhost or HTTPS.");
        const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
        if (active.current !== run) { stream.getTracks().forEach((track) => track.stop()); return; }
        run.stream = stream;
        void loadOutputs();
        const track = stream.getAudioTracks()[0];
        track.addEventListener("ended", () => failed(run, new Error("The microphone disconnected.")), { once: true });
        const listen = () => {
          if (active.current !== run) return;
          releasePlayback(run);
          track.enabled = true;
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
          if (meter.current) meter.current.value = Math.min(1, Math.sqrt(level) * 4);
        });
        run.flush = turns.flush;
        run.recorder = openRecorder(stream, (samples, rate) => {
          if (active.current === run && run.phase === "listening") turns.feed(samples, rate);
        });
        await run.recorder.ready;
        if (active.current === run) phase(run, "listening");
      } catch (error) { failed(run, error); }
    },
    async record(kind, openChallenge, send) {
      const run = begin("permission", kind);
      if (!run) return;
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw new Error("Microphone access requires localhost or HTTPS.");
        const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true } });
        if (active.current !== run) { stream.getTracks().forEach((track) => track.stop()); return; }
        run.stream = stream;
        // Wait for permission before requesting a short-lived confirmation challenge.
        for (const track of stream.getTracks()) track.enabled = false;
        const challenge = openChallenge ? await openChallenge(run.controller.signal) : null;
        if (active.current !== run) return;
        for (const track of stream.getTracks()) track.enabled = true;
        run.recorder = openRecorder(stream);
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
