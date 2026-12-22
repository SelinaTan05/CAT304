import { LoadState } from "./LoadState";
import { useState } from "react";
import { api } from "./api";
import { query, range, useResource, when } from "./data";

function Policy({verifier}) {
  const {data,error}=useResource("settings",0);
  return error ? <LoadState error/> : !data ? <LoadState/> : <PolicyForm key={JSON.stringify(data)} initial={data} verifier={verifier}/>;
}
function PolicyForm({initial,verifier}) {
  const [settings,setSettings]=useState(initial), [message,setMessage]=useState(""), [busy,setBusy]=useState(false);
  async function save(e) {
    e.preventDefault();
    const data=Object.fromEntries(new FormData(e.currentTarget)); data.retention_days=Number(data.retention_days);
    if(data.retention_days<settings.retention_days && !window.confirm("Shortening retention may permanently delete evidence. Continue?")) return;
    setBusy(true);
    try {setSettings(await api("settings","PUT",data));setMessage("Settings saved.");}
    catch {setMessage("Could not save settings.");} finally {setBusy(false);}
  }
  return <form className="card settings-form" onSubmit={save}>
    <h2>Detection and alert policy</h2><label>Minimum alert priority<select name="min_level" defaultValue={initial.min_level}>
      <option value="review">Review and high</option><option value="high">High only</option></select></label>
    <p className="muted">High only excludes future review-level incidents. Verifier · {verifier || "Unknown"}</p>
    <h2>Evidence retention</h2><label>Keep evidence for (days)<input type="number" name="retention_days" min="1" max="365" required defaultValue={initial.retention_days}/></label>
    <p className="notice">Shortening retention can permanently remove existing evidence.</p>
    <button className="primary" disabled={busy}>Save settings</button><p role="status">{message}</p>
  </form>;
}
function Audit({version}) {
  const [q,setQ]=useState(""), [actor,setActor]=useState(""), [action,setAction]=useState(""), [offset,setOffset]=useState(0);
  const [from,setFrom]=useState(""), [to,setTo]=useState("");
  const dates={...(from && {start:range("custom",from,from).start}), ...(to && {end:range("custom",to,to).end})};
  const valid=!dates.start || !dates.end || dates.start<dates.end;
  const {data,error}=useResource(valid?"audit?"+query({q,actor_name:actor,action,offset,limit:50,...dates}):"audit?limit=1",version);
  const change=fn=>e=>{fn(e.target.value);setOffset(0);};
  return <><div className="filters-box card"><label>Search<input value={q} onChange={change(setQ)}/></label>
    <label>User<input value={actor} onChange={change(setActor)}/></label><label>Action<input value={action} onChange={change(setAction)}/></label>
    <label>From<input type="date" value={from} onChange={change(setFrom)}/></label><label>Through<input type="date" value={to} onChange={change(setTo)}/></label></div>
    <section className="card"><div className="card-head"><h2>Recorded actions</h2><span>{data?.total ?? "—"}</span></div>
      {!valid ? <p className="card-body">Choose a valid date range.</p> : error ? <LoadState error/> : !data ? <LoadState/> : <div className="scroll"><table><thead><tr><th>Time</th><th>User</th><th>Action</th><th>Incident</th></tr></thead>
        <tbody>{data.entries.map((r,i)=><tr key={i}><td>{when(r.at)}</td><td>{r.username}</td><td>{r.action}</td><td>{r.note_id ?? "—"}</td></tr>)}</tbody></table>
        {!data.entries.length && <p className="card-body">No matching actions.</p>}</div>}
      <div className="pagination"><button disabled={!offset} onClick={()=>setOffset(Math.max(0,offset-50))}>Previous</button>
        <button disabled={!data || offset+50>=data.total} onClick={()=>setOffset(offset+50)}>Next</button></div></section></>;
}
export default function Admin({page,verifier,version}) {
  return <><div className="page-heading"><h1>{page==="audit"?"Audit Log":"Settings"}</h1>
    <p>{page==="audit"?"Attributed staff and system actions.":"Manage evidence and alert policies."}</p></div>
    {page==="audit"?<Audit version={version}/>:<Policy verifier={verifier}/>}</>;
}
