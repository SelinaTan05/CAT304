import { LoadState } from "./LoadState";
import { useState } from "react";
import { Activity, CheckCheck, ClipboardList, Headphones, ShieldAlert } from "lucide-react";
import { api } from "./api";
import { outcomeName, query, range, resolved, useResource, when } from "./data";

function Heading({title, children}) { return <div className="page-heading"><h1>{title}</h1><p>{children}</p></div>; }
function Pill({level}) { return <span className={"pill "+(level==="high" ? "urgent" : "attention")}>{level==="high" ? "High priority" : "Review"}</span>; }
function StatusPill({outcome}) { return <span className={"pill "+(resolved(outcome) ? "success" : "attention")}>{outcomeName[outcome || "pending"]}</span>; }
const sum = (rows, test=()=>true) => rows.filter(test).reduce((a,r)=>a+Number(r.n),0);
const stateTone = mode => mode.startsWith("Live Mode") ? "healthy" : /Offline|Disconnected/.test(mode) ? "critical" : "warning";
function Bars({items}) {
  const max=Math.max(1,...items.map(x=>x[1]));
  return items.length ? <div className="bars">{items.map(([label,n])=><div key={label}><span>{label}</span><div className="track"><i style={{width:(n/max*100)+"%"}}/></div><b>{n}</b></div>)}</div> : <p className="muted">No records in this range.</p>;
}
function Trend({rows}) {
  const days = [...new Set(rows.map(r=>r.day))].sort((a,b)=>a-b);
  return <Bars items={days.map(d=>[new Date(d*1000).toISOString().slice(0,10),sum(rows,r=>r.day===d)])}/>;
}
export function Overview({version,navigate,mode}) {
  const {data,error}=useResource("analytics",version);
  const recent=useResource("incidents?sort=priority&limit=5",version);
  const rows=data?.groups || [];
  const metrics=[["Total incidents",sum(rows),ClipboardList,""],["Awaiting review",sum(rows,r=>["pending","unsure"].includes(r.outcome)),Activity,"attention"],
    ["High priority",sum(rows,r=>r.level==="high"),ShieldAlert,"urgent"],["Reviewed",sum(rows,r=>resolved(r.outcome)),CheckCheck,"success"]];
  return <>
    <Heading title="Overview">Monitoring summary · All retained incidents</Heading>
    {error ? <LoadState error/> : !data ? <LoadState/> : <div className="metrics">{metrics.map(([label,n,Icon,tone],i)=>
      <button className="metric" key={label} onClick={()=>navigate("incidents",null,i===1?"pending":i===2?"high":i===3?"reviewed":"all")}>
        <span className={"metric-icon "+tone}><Icon size={21}/></span><span>{label}</span><strong>{n}</strong></button>)}</div>}
    <div className="overview-grid">
      <section className="card"><div className="card-head"><h2>Incident activity</h2><span>All retained · UTC days</span></div>
        {data ? <Trend rows={rows}/> : <LoadState error={error}/>}</section>
      <section className="card"><div className="card-head"><h2>Monitoring status</h2></div><div className="card-body">
        <p className={"status-line "+stateTone(mode)}><i/> {mode}</p><button onClick={()=>navigate("health")}>View system health</button></div></section>
    </div>
    <section className="card"><div className="card-head"><h2>Recent incidents</h2><button onClick={()=>navigate("incidents")}>All incidents</button></div>
      {recent.error ? <LoadState error/> : !recent.data ? <LoadState/> : recent.data.notes.length ?
      <div className="recent-list">{recent.data.notes.map(n=><button key={n.id} onClick={()=>navigate("incidents",n.id)}><Pill level={n.level}/><strong>{n.category}</strong><span>{when(n.happened_at)}</span></button>)}</div> :
      <p className="card-body muted">Nothing to note. No retained incidents are available.</p>}</section>
  </>;
}
function DetailRecord({id,admin,changed,close,version}) {
  const [revision,setRevision]=useState(0), [message,setMessage]=useState(""), [busy,setBusy]=useState(false);
  const {data:note,error}=useResource("notes/"+id,revision+":"+version);
  const history=useResource("notes/"+id+"/history",revision+":"+version);
  async function action(path,method) {
    setBusy(true); setMessage("");
    try { await api("notes/"+id+path,method); setMessage("Saved."); changed(); if(method==="DELETE") close(); }
    catch(e) { setMessage(e.status===409 ? "Another staff member changed this review. Check the latest result." : "Could not complete the action."); }
    finally {setRevision(v=>v+1); setBusy(false);}
  }
  if(error===404) return <div className="card-body"><p>Incident expired or was deleted.</p><button onClick={close}>Back to list</button></div>;
  if(error) return <LoadState error/>;
  if(!note) return <LoadState/>;
  return <div className="detail-body">
    <div><Pill level={note.level}/> <StatusPill outcome={note.outcome}/><h2>{note.category}</h2><p className="muted">{when(note.happened_at)} · {note.device}</p></div>
    <section><h3>Assessment</h3><p>{note.summary}</p><p>{note.reason}</p><small>Verification source · {note.source || "Unknown"}</small>
      {note.timestamps && <dl className="telemetry">{[["Detected block",note.timestamps.detected_block_at],["Candidate created",note.timestamps.candidate_created_at],
        ["Verification completed",note.timestamps.verified_at]].filter(([,v])=>v!=null).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{when(v)}</dd></div>)}</dl>}</section>
    <section><h3>Evidence</h3><p className="muted">{note.audio_seconds == null ? "Duration unavailable" : note.audio_seconds.toFixed(1)+" seconds"} · Expires {when(note.expires_at)}</p>
      <audio controls preload="none" src={"/api/notes/"+id+"/audio"} onError={()=>setMessage("Audio could not be played. Check evidence availability.")}/>
      {note.quote && <blockquote>{note.quote}</blockquote>}
      {note.transcript && <><h4>Automatic transcript</h4><p>{note.transcript}</p></>}
      <small>Automated assessments and transcripts require human verification.</small></section>
    <section><h3>Sound labels</h3>{Object.entries(note.sounds || {}).length ? Object.entries(note.sounds).sort((a,b)=>b[1]-a[1]).map(([k,v])=><p key={k}>{k} · {v.toFixed(2)}</p>) : <p>No sound labels available.</p>}
      <small>Scores describe sound labels, not incident probabilities.</small></section>
    <section><h3>Review</h3><p>{outcomeName[note.outcome || "pending"]}</p>
      {note.review_by && <small>Last reviewed by {note.review_by} · {when(note.reviewed_at)}</small>}
      <div className="actions">{["real","harmless","unsure"].map(v=><button disabled={busy} key={v} onClick={()=>action("/review/"+v+"?revision="+note.revision,"PUT")}>{outcomeName[v]}</button>)}
        {admin && <button className="danger" disabled={busy} onClick={()=>window.confirm("Permanently delete this incident and audio?") && action("","DELETE")}>Delete</button>}</div>
      <p role="status">{message}</p>
      <h4>Review history</h4>{history.data?.entries.length ? history.data.entries.map((h,i)=><p key={i}>{h.username} · {h.action} · {when(h.at)}</p>) : <small>No review history available.</small>}</section>
  </div>;
}
export function Incidents({version,selected,select,admin,initialFilter}) {
  const [q,setQ]=useState(""), [category,setCategory]=useState(""), [level,setLevel]=useState(""), [outcome,setOutcome]=useState("");
  const [sort,setSort]=useState("newest"), [days,setDays]=useState("all"), [offset,setOffset]=useState(0), [local,setLocal]=useState(0);
  const [from,setFrom]=useState(""), [to,setTo]=useState("");
  const [filter,setFilter]=useState(initialFilter || "all");
  const r=range(days,from,to);
  const valid=Number.isFinite(r.start) && Number.isFinite(r.end) && r.end>r.start;
  const path="incidents?"+query({q,category,level:level || (filter==="high"?"high":""),outcome:outcome || (filter==="pending"?"unresolved":filter==="reviewed"?"reviewed":""),sort,offset,limit:25,...r});
  const {data,error}=useResource(valid?path:"incidents?limit=1",version+local);
  const change=fn=>e=>{fn(e.target.value);setOffset(0);setFilter("all");};
  return <>
    {filter!=="all" && <button onClick={()=>setFilter("all")}>Clear summary filter</button>}
    <Heading title="Incidents">Search and review retained evidence.</Heading>
    <div className="filters-box card">
      <label>Search metadata<input value={q} onChange={change(setQ)} placeholder="Category, device or ID"/></label>
      <label>Category<input value={category} onChange={change(setCategory)} placeholder="Exact category"/></label>
      <label>Severity<select value={level || (filter==="high"?"high":"")} onChange={change(setLevel)}><option value="">All</option><option value="high">High</option><option value="review">Review</option></select></label>
      <label>Review<select value={outcome || (filter==="pending"?"unresolved":filter==="reviewed"?"reviewed":"")} onChange={change(setOutcome)}><option value="">All</option>
        <option value="unresolved">Unresolved</option><option value="reviewed">Reviewed</option>
        {Object.entries(outcomeName).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
      <label>Date<select value={days} onChange={change(setDays)}><option value="all">All retained</option><option value="today">Today</option><option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="custom">Custom range</option></select></label>
      {days==="custom" && <><label>From<input type="date" value={from} onChange={e=>{setFrom(e.target.value);setOffset(0);}}/></label>
        <label>Through<input type="date" value={to} onChange={e=>{setTo(e.target.value);setOffset(0);}}/></label></>}
      <label>Sort<select value={sort} onChange={change(setSort)}><option value="newest">Newest</option><option value="oldest">Oldest</option><option value="priority">Priority</option></select></label>
    </div>
    <div className={"incident-layout "+(selected!=null?"has-selection":"")}>
      <section className="card"><div className="card-head"><h2>Incident list</h2><span>{data?.total ?? "—"} records</span></div>
        {!valid ? <p className="card-body">Choose a valid date range.</p> : error ? <LoadState error/> : !data ? <LoadState/> : data.notes.length ? <div className="recent-list">{data.notes.map(n=><button className={selected===n.id?"selected":""} key={n.id} onClick={()=>select(n.id)}>
          <Pill level={n.level}/><strong>{n.category}</strong><span>{when(n.happened_at)}</span><StatusPill outcome={n.outcome}/></button>)}</div> : <p className="card-body muted">No matching incidents.</p>}
        <div className="pagination"><button disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-25))}>Previous</button>
          <span>{data?.total ? offset+1 : 0}–{Math.min(offset+25,data?.total || 0)}</span>
          <button disabled={!data || offset+25>=data.total} onClick={()=>setOffset(offset+25)}>Next</button></div></section>
      <section className="card detail-card"><div className="card-head"><h2><Headphones size={19}/> Incident details</h2>
        {selected!=null && <button className="back-list" onClick={()=>select(null)}>Back to list</button>}</div>
        {selected!=null ? <DetailRecord key={selected} id={selected} admin={admin} version={version} close={()=>select(null)} changed={()=>setLocal(v=>v+1)}/> : <p className="card-body muted">Select an incident to review its evidence.</p>}</section>
    </div>
  </>;
}
export function Analytics({version}) {
  const [period,setPeriod]=useState("7"), [from,setFrom]=useState(""), [to,setTo]=useState("");
  const r=range(period,from,to), valid=Number.isFinite(r.start)&&Number.isFinite(r.end)&&r.end>r.start;
  const {data,error}=useResource(valid?"analytics?"+query(r):"analytics",version);
  const rows=data?.groups || [];
  const group=(key)=>[...new Set(rows.map(r=>r[key]))].map(k=>[outcomeName[k] || k,sum(rows,r=>r[key]===k)]);
  return <><Heading title="Analytics">Retained incident records and human review outcomes.</Heading>
    <div className="range-controls">{[["today","Today"],["7","Last 7 days"],["30","Last 30 days"],["custom","Custom"]].map(([k,v])=><button aria-pressed={period===k} key={k} onClick={()=>setPeriod(k)}>{v}</button>)}
      {period==="custom" && <><label>From<input type="date" value={from} onChange={e=>setFrom(e.target.value)}/></label><label>Through<input type="date" value={to} onChange={e=>setTo(e.target.value)}/></label></>}</div>
    {!valid ? <p>Choose a valid date range.</p> : error ? <LoadState error/> : !data ? <LoadState/> :
      <div className="analytics-grid">{[["Incident trends · UTC days",<Trend key="trend" rows={rows}/>],["Category distribution",<Bars key="cat" items={group("category")}/>],
      ["Severity distribution",<Bars key="sev" items={group("level")}/>],["Review outcomes",<Bars key="out" items={group("outcome")}/>],
      ["Detected and confirmed",<Bars key="conf" items={[["Detected",sum(rows)],["Confirmed by staff",sum(rows,r=>r.outcome==="real")],["Unresolved",sum(rows,r=>!resolved(r.outcome))]]}/>]].map(([title,content])=>
        <section className="card" key={title}><div className="card-head"><h2>{title}</h2></div>{content}</section>)}</div>}
    <p className="muted">Review outcomes describe staff decisions. Zero detections do not establish safety.</p></>;
}
export function Health({status,online,mode}) {
  const edge=status?.edge;
  return <><Heading title="System Health">Current service telemetry and recorded counters.</Heading>
    <section className="card"><div className="card-head"><h2>Operating state</h2></div><p className={"card-body status-line "+stateTone(mode)}><i/> {mode}</p></section>
    <div className="analytics-grid">{[
      ["Edge device",online && edge ? mode : "Unknown"],["Audio capture",!online || !edge?"Unknown":edge.mode==="complete"?"Replay ended":edge.capture_ok == null?"Unknown":edge.capture_ok?"Receiving frames":"No recent frames"],
      ["Acoustic gate",edge?.profile || "Unknown"],["Speech screening",edge ? edge.semantic?"Local opt-in":"Off":"Unknown"],
      ["MQTT broker",status?.broker == null?"Unknown":status.broker?"Connected":"Disconnected"],
      ["Verification server",status?.verifier_model || status?.verifier || "Unknown"],["PostgreSQL",status?.database || "Unknown"],
      ["Dashboard connection",online?"Connected":"Disconnected"]
    ].map(([k,v])=><section className="card health-card" key={k}><h2>{k}</h2><p>{v}</p></section>)}</div>
    <section className="card"><div className="card-head"><h2>Processing telemetry</h2></div><dl className="telemetry">
      {[["Last heartbeat",when(status?.last_heartbeat_at)],["Last verification",when(status?.last_processed_at)],["Service started",when(status?.started_at)],
      ["Queue depth",status?.queue_depth],["Last verification (ms)",status?.last_verify_ms],["Dropped candidates",edge?.dropped],
      ["Skipped speech windows",edge?.speech_skipped],["Capture gaps",edge?.gaps],["Verification failures",status?.failed],
      ["Missed work",status?.missed],["Speech errors",edge?.speech_errors]].map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v ?? "Unknown"}</dd></div>)}</dl>
      <p className="card-body muted">Counters are cumulative since service start and may include recovered failures.</p></section>
    {status?.error && <p role="alert" className="notice">Current processing error · {status.error}</p>}
  </>;
}
