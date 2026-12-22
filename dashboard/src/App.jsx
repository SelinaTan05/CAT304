import { Activity, AudioLines, Bell, CheckCheck, ClipboardList, Headphones, ListFilter, Mic, TriangleAlert } from "lucide-react";
import { useState } from "react";
import Admin from "./Admin";
import Session, { Brand } from "./Session";
import { useFeed } from "./useFeed";
import { api } from "./api";

const timeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" });
const when = seconds => timeFormat.format(new Date(seconds * 1000));
const outcomes = { real: "Real incident", harmless: "Harmless", unsure: "Not sure" };

function Level({ level }) {
  return <span className={`severity ${level === "high" ? "urgent" : "attention"}`}>{level}</span>;
}

function Sounds({ sounds }) {
  const entries = Object.entries(sounds ?? {}).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return <p>No clear sound label.</p>;
  return <ul className="sounds">{entries.map(([name, score]) =>
    <li key={name}><span>{name}</span><meter min="0" max="1" value={score} aria-label={name} /><b>{score.toFixed(2)}</b></li>)}</ul>;
}

function Details({ note, canDelete }) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  async function send(path, method) {
    setBusy(true);
    setMessage("Saving…");
    try {
      await api(`notes/${note.id}${path}`, method);
      setMessage("Saved.");
    } catch (e) {
      setMessage(e.status === 404 ? "This note is no longer available." : "Could not save. Try again.");
    } finally {
      window.dispatchEvent(new Event("refresh-notes"));
      setBusy(false);
    }
  }
  return <div className="details">
    <div><Level level={note.level} /><h3>{note.category}</h3><p>{when(note.happened_at)} · {note.device}</p></div>
    <section><h4>What was noticed</h4><p>{note.summary}</p>
      {note.quote && <blockquote>“{note.quote}”</blockquote>}</section>
    <section><h4>Why it was flagged</h4><p className="reason">{note.reason}</p>
      {note.source && <small>Source · {note.source}</small>}
      {note.uncertainty && <p>{note.uncertainty}</p>}</section>
    <section className="recording"><h4><AudioLines size={18} />Recording</h4>
      <audio aria-label="Recording of this moment" controls preload="none" onError={() => {
        setMessage("Recording unavailable. Refreshing notes…");
        window.dispatchEvent(new Event("refresh-notes"));
      }} src={`/api/notes/${note.id}/audio`} />
      {note.transcript ? <><h5>Automatic transcript</h5><p>{note.transcript}</p>
        <small>Transcripts can contain mistakes. Listen before acting.</small></> :
        <small>No transcript available. Listen to assess the context.</small>}</section>
    <section><h4>Sounds heard</h4><Sounds sounds={note.sounds} />
      <small>Scores describe sound labels. They do not measure the likelihood of an incident.</small></section>
    <section><h4>Your review</h4>
      <div role="group" aria-label="Review outcome">{Object.entries(outcomes).map(([key, label]) =>
        <button key={key} type="button" disabled={busy} aria-pressed={note.outcome === key} onClick={() => send(`/review/${key}`, "PUT")}>{label}</button>)}
        {canDelete && <button type="button" disabled={busy} className="delete" onClick={() => window.confirm("Permanently delete this note and its recording?")
          && send("", "DELETE")}>Delete</button>}</div>
      <p role="status">{message}</p></section>
  </div>;
}

export default function App() {
  return <Session>{(user, logout) => <Workspace user={user} logout={logout} />}</Session>;
}

function Workspace({ user, logout }) {
  const legacy = user.role === "legacy";
  const admin = user.role === "admin";
  const [selectedId, setSelectedId] = useState(null);
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState("notes");
  const [permission, setPermission] = useState(() => "Notification" in window && Notification.permission);
  const { notes, online, loadError, level, status, heard, alertId, setAlertId } = useFeed(legacy);
  const listening = online && !loadError && status?.listening && status?.broker !== false;
  const alert = notes.find(note => note.id === alertId);
  function select(id) {
    setSelectedId(id);
    if (alertId === id) setAlertId(null);
    if (window.matchMedia("(max-width: 760px)").matches) {
      requestAnimationFrame(() => document.getElementById("detail-title")?.focus());
    }
  }

  const selected = notes.find(note => note.id === selectedId);
  const visible = notes.filter(note => filter === "all" || (filter === "pending" ? !note.outcome : note.level === "high"));

  const stats = [
    ["Notes", notes.length, Bell, "mint"],
    ["High priority", notes.filter(note => note.level === "high").length, TriangleAlert, "coral"],
    ["Awaiting review", notes.filter(note => !note.outcome).length, ClipboardList, "gold"],
    ["Reviewed", notes.filter(note => note.outcome).length, CheckCheck, "blue"],
  ];
  const problems = [
    !online && "Not connected to ClassGuard. Reconnecting…",
    online && status?.error,
    online && status?.busy_overdue && "Processing is overdue; verification may miss the alert deadline.",
    online && status?.edge?.speech_overdue && "Local edge speech inference is overdue.",
    online && status?.edge?.capture_ok === false && "No recent audio frames from the edge.",
    online && status?.edge?.speech_errors > 0 && "Local edge speech inference failed.",
    online && status?.edge?.speech_skipped > 0 && `${status.edge.speech_skipped} speech windows skipped.`,
    online && status?.edge?.gaps > 0 && `${status.edge.gaps} capture gaps detected.`,
    online && status?.edge?.dropped > 0 && `${status.edge.dropped} edge candidates dropped.`,
    online && status?.edge?.semantic && ["rules", "acoustic", "mizar"].includes(status?.verifier) && "Speech screening is enabled but server semantic verification is unavailable.",
    online && status?.broker === false && "The MQTT broker is disconnected. New events may be missed.",
    legacy && online && status?.ai === false && "The AI model is not answering. Only fixed rules are active.",
    online && status?.failed > 0 && `${status.failed} verification failures since service start.`,
    online && status?.missed > 0 && `${status.missed} moments were skipped.`,
    loadError && "Saved notes could not be loaded. Retrying…",
  ].filter(Boolean);

  return <>
    <header className="topbar">
      <Brand />
      <span className="workspace-label">{legacy ? "Laptop simulation" : `${admin ? "Administrator" : "Teacher"} · ${user.username}`}</span>
      <span role="status" className={"connection " + (listening && !status?.degraded ? "online" : "")}><i />{listening ? status?.degraded ? "Degraded" : "Listening" : online ? loadError ? "Degraded" : "Not listening" : "Disconnected"}</span>
      {!legacy && <button onClick={logout}>Sign out</button>}
    </header>
    <main>
      {!legacy && <nav aria-label="Workspace">
        {admin && [["notes", "Notes"], ["audit", "Audit log"], ["settings", "Settings"]].map(([id, label]) =>
          <button key={id} aria-pressed={page === id} onClick={() => setPage(id)}>{label}</button>)}
        {permission === "default" && <button className="notify" onClick={async () => {
          try { setPermission(await Notification.requestPermission()); }
          catch { setPermission(false); }
        }}><Bell size={15} /> Enable desktop alerts</button>}
      </nav>}
      {alert && <div className="new-alert" role="status"><Bell size={19} /> New {alert.level === "high" ? "high priority " : ""}note
        <button onClick={() => { setFilter("all"); setPage("notes"); select(alert.id); }}>Open note</button>
        <button onClick={() => setAlertId(null)}>Dismiss</button></div>}
      {problems.map(text => <p key={text} className="notice" role="alert">{text}</p>)}
      {admin && page !== "notes" ? <Admin key={page} page={page} verifier={status?.verifier} /> : <>
      {legacy ? <section className="live" aria-label="Live sound">
        <Mic size={20} /><meter min="-70" max="-5" value={level?.loudness ?? -70} aria-label="Sound level" />
        <span>{level?.sounds?.length ? level.sounds.join(", ") : listening ? "Quiet" : "No live sound"}</span>
      </section> : <section className="live" aria-label="System status">
        <Activity size={20} /><span>Edge · {listening ? "Listening" : "No signal"}</span>
        <span>MQTT · {online && status?.broker ? "Connected" : "Unavailable"}</span>
        <span>Verifier · {status?.verifier || "Unavailable"}</span>
        <span>Speech screening · {status?.edge?.semantic ? "Local opt-in" : "Off"}</span>
        <span>Queue · {status?.queue_depth ?? 0}</span>
      </section>}
      <div className="stats">{stats.map(([label, count, Icon, tone]) =>
        <div className="stat" key={label}><span className={"tile " + tone}><Icon size={20} /></span>
          <div><span className="stat-label">{label}</span><strong>{count}</strong></div></div>)}</div>
      <div className="panels">
        <section className="panel" aria-labelledby="feed-title">
          <div className="panel-title"><ListFilter /><h1 id="feed-title">Recent notes</h1></div>
          <div className="filters" role="group" aria-label="Filter notes">
            {[["all", "All"], ["pending", "Awaiting review"], ["high", "High priority"]].map(([key, label]) =>
              <button key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>)}</div>
          {visible.length ? <ul className="feed">{visible.map(note => <li key={note.id}>
            <button className="entry" aria-pressed={selectedId === note.id} onClick={() => select(note.id)}>
              <span className="entry-meta"><Level level={note.level} /><span>{when(note.happened_at)}</span></span>
              <strong>{note.category}</strong><span>{note.summary}</span>
              {note.outcome && <small>Reviewed: {outcomes[note.outcome]}</small>}
            </button></li>)}</ul>
            : <div className="empty"><span className="empty-icon"><Activity /></span>
              <h3>{filter === "all" ? "Nothing to note" : "No matching notes"}</h3>
              <p>{filter === "all" ? "Moments that need attention will appear here." : "Choose All to see every note."}</p></div>}
        </section>
        <section className="panel" aria-labelledby="detail-title">
          <div className="panel-title"><Headphones /><h2 id="detail-title" tabIndex="-1">Details</h2></div>
          {selected ? <Details key={selected.id} note={selected} canDelete={legacy || admin} />
            : <div className="empty detail-empty"><span className="empty-icon"><Headphones /></span>
              <h3>Select a note</h3><p>See what was heard, why it was flagged, and listen to the recording.</p></div>}
        </section>
      </div>
      {heard.length > 0 && <section className="panel heard" aria-labelledby="heard-title">
        <div className="panel-title"><AudioLines /><h2 id="heard-title">Testing view: everything heard</h2></div>
        <ul>{heard.map(item => <li key={item.at}><b>{item.noted ? "Noted" : "Ordinary"}</b>
          <span>{item.transcript || "(no words)"}</span><small>{Object.keys(item.sounds).join(", ")}</small></li>)}</ul>
      </section>}
      </>}
    </main>
  </>;
}
