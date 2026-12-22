import { useEffect, useRef, useState } from "react";
import { api } from "./api";

export function useFeed() {
  const [online, setOnline] = useState(false);
  const [failed, setFailed] = useState(false);
  const [status, setStatus] = useState(null);
  const [version, setVersion] = useState(0);
  const [alerts, setAlerts] = useState([]);
  const highWater = useRef(null);
  useEffect(() => {
    let stopped = false, socket, timer, delay = 1000, busy = false, again = false;
    async function refresh() {
      if (stopped) return;
      if (busy) { again = true; return; }
      busy = true;
      try {
        let more = true;
        for (let page=0; more && page<5; page++) {
          const initial = highWater.current === null;
          const data = await api(initial ? "monitor" : "monitor?after="+highWater.current);
          if (stopped) return;
          setStatus(data.status);
          setFailed(false);
          const ids = data.ids;
          if (!initial) {
          const incoming = [...ids].reverse();
          if (incoming.length) {
            setAlerts(old => [...new Set([...incoming, ...old])].slice(0, 100));
            if (document.hidden && "Notification" in window && Notification.permission === "granted") {
              try { new Notification("ClassGuard", { body: "New incidents need review.", tag: "classguard" }); } catch { /* unsupported */ }
            }
          }
          }
          highWater.current = Math.max(highWater.current ?? 0, ...ids);
          more = data.more;
        }
        if (more) again = true;
        setVersion(v => v + 1);
      } catch {
        if (!stopped) setFailed(true);
      } finally {
        busy = false;
        if (again) { again = false; refresh(); }
      }
    }
    function connect() {
      socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
      socket.onopen = () => { delay = 1000; setOnline(true); refresh(); };
      socket.onclose = () => {
        if (stopped) return;
        setOnline(false);
        timer = setTimeout(connect, delay);
        delay = Math.min(delay * 2, 15000);
      };
      socket.onmessage = ({ data }) => {
        const message = JSON.parse(data);
        if (message.status) setStatus(message.status);
        if (message.type === "refresh" || message.type === "note") refresh();
      };
    }
    connect(); refresh();
    const poll = setInterval(refresh, 10000);
    window.addEventListener("refresh-notes", refresh);
    window.addEventListener("focus", refresh);
    return () => {
      stopped = true; clearTimeout(timer); clearInterval(poll);
      window.removeEventListener("refresh-notes", refresh);
      window.removeEventListener("focus", refresh);
      socket.onclose = null; socket.close();
    };
  }, []);
  return { online, failed, status, version, alerts, dismiss: id => setAlerts(old => old.filter(n => n !== id)) };
}
