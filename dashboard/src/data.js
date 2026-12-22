import { useEffect, useState } from "react";
import { api } from "./api";

export const when = seconds => seconds == null ? "—" : new Date(seconds*1000).toLocaleString();
export const resolved = outcome => outcome === "real" || outcome === "harmless";
export const outcomeName = { pending: "Awaiting review", real: "Real incident", harmless: "Harmless", unsure: "Needs further review" };
export function query(values) {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([k,v]) => { if (v !== "" && v != null) params.set(k,v); });
  return params.toString();
}
export function range(name, from, to) {
  const now = new Date(), start = new Date(now);
  start.setHours(0,0,0,0);
  if (name === "7" || name === "30") start.setDate(start.getDate()-Number(name)+1);
  if (name === "all") return {start: 0, end: 1e12};
  if (name === "custom") {
    const a = new Date(from+"T00:00:00"), b = new Date(to+"T00:00:00");
    b.setDate(b.getDate()+1);
    return {start: a.getTime()/1000, end: b.getTime()/1000};
  }
  const end = new Date(now); end.setHours(24,0,0,0);
  return {start: start.getTime()/1000, end: end.getTime()/1000};
}
export function useResource(path, version) {
  const [result,setResult] = useState(null), [failure,setFailure] = useState(null);
  useEffect(() => {
    let active = true, timer;
    async function load() {
      try {
        const data=await api(path);
        if(active) {setResult({path,data}); setFailure(null);}
      } catch(e) {
        if(active) {setFailure({path,status:e.status || true}); if(e.status!==404) timer=setTimeout(load,10000);}
      }
    }
    load();
    return () => { active = false; clearTimeout(timer); };
  }, [path,version]);
  return {data:result?.path===path ? result.data : null,error:failure?.path===path ? failure.status : false};
}
