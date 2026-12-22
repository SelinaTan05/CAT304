import { useState } from "react";
import { Activity, BarChart3, Bell, ClipboardList, HeartPulse, LayoutDashboard, Menu, Settings, Shield, X } from "lucide-react";
import Session, { Brand } from "./Session";
import Admin from "./Admin";
import { useFeed } from "./useFeed";
import { Overview, Incidents, Analytics, Health } from "./Pages";

const sections = [
  ["overview","Overview",LayoutDashboard], ["incidents","Incidents",ClipboardList],
  ["analytics","Analytics",BarChart3], ["health","System Health",HeartPulse],
  ["audit","Audit Log",Shield], ["settings","Settings",Settings]
];

export default function App() {
  return <Session>{(user, logout) => <Workspace user={user} logout={logout} />}</Session>;
}

function Workspace({user, logout}) {
  const [page,setPage] = useState("overview"), [menu,setMenu] = useState(false);
  const [initialFilter,setInitialFilter] = useState("all");
  const [selected,setSelected] = useState(null), [notifications,setNotifications] = useState(false);
  const [permission,setPermission] = useState(() => "Notification" in window ? Notification.permission : "unsupported");
  const feed = useFeed();
  const admin = user.role === "admin";
  const navigate = (p,id=null,filter="all") => { setInitialFilter(filter); setPage(p); setSelected(id); setMenu(false); setNotifications(false); };
  const mode = !feed.online || feed.failed ? "Disconnected" : feed.status?.mode || "Unknown — Insufficient Status Information";
  return <div className="workspace">
    <aside className={menu ? "sidebar expanded" : "sidebar"}>
      <Brand />
      <div className="nav-label">Workspace</div>
      <nav aria-label="Main navigation">{sections.filter(([id]) => admin || !["audit","settings"].includes(id)).map(([id,label,Icon]) =>
        <button key={id} aria-current={page===id ? "page" : undefined} onClick={() => navigate(id)}><Icon size={19}/>{label}</button>)}</nav>
      <div className="sidebar-foot"><Shield size={18}/> Staff workspace</div>
    </aside>
    {menu && <button className="scrim" aria-label="Close navigation" onClick={() => setMenu(false)}/>}
    <div className="content">
      <header className="appbar">
        <button className="menu-toggle" aria-label={menu ? "Close navigation" : "Open navigation"} aria-expanded={menu} onClick={() => setMenu(!menu)}>{menu ? <X/> : <Menu/>}</button>
        <span className="crumb">ClassGuard <span>/</span> {sections.find(([id]) => id===page)?.[1]}</span>
        <div className="bar-actions">
          <button className="icon-button" aria-label="Notifications" aria-expanded={notifications} onClick={() => setNotifications(!notifications)}><Bell size={20}/>{feed.alerts.length > 0 && <b>{feed.alerts.length}</b>}</button>
          <span className="identity">{user.username} · {admin ? "Administrator" : "Teacher"}</span>
          <button onClick={logout}>Sign out</button>
        </div>
        {notifications && <section className="notification-panel"><h2>Notifications</h2>
          {permission==="default" && <button onClick={async()=>{try {setPermission(await Notification.requestPermission());} catch {setPermission("unsupported");}}}>Enable desktop alerts</button>}
          <p className="muted">{permission==="granted" ? "Desktop alerts enabled in this browser." : permission==="denied" ? "Desktop alerts are blocked in browser settings." : permission==="unsupported" ? "Desktop alerts are unavailable here." : "In-app notifications are always available."}</p>
          {feed.alerts.length ? feed.alerts.map(id => <div key={id}><button onClick={() => {feed.dismiss(id); navigate("incidents",id);}}>Open note #{id}</button><button onClick={() => feed.dismiss(id)}>Dismiss</button></div>) : <p>No unread notifications.</p>}</section>}
      </header>
      <main className="page">
        {feed.alerts.length > 0 && <div className="new-alert" role="status"><Bell size={18}/> {feed.alerts.length} new incident notification(s)
          <button onClick={() => { const id=feed.alerts[0]; feed.dismiss(id); navigate("incidents",id); }}>Open note</button>
          <button onClick={() => setNotifications(true)}>View notifications</button></div>}
        {feed.failed && <p role="alert" className="notice">Dashboard data is stale. Reconnecting…</p>}
        {page==="overview" && <Overview version={feed.version} navigate={navigate} mode={mode}/>}
        {page==="incidents" && <Incidents key={initialFilter} initialFilter={initialFilter} version={feed.version} selected={selected} select={setSelected} admin={admin}/>}
        {page==="analytics" && <Analytics version={feed.version}/>}
        {page==="health" && <Health status={feed.status} online={feed.online && !feed.failed} mode={mode}/>}
        {admin && ["audit","settings"].includes(page) && <Admin key={page} page={page} version={feed.version} verifier={feed.status?.verifier}/>}
      </main>
      <footer><Activity size={14}/> ClassGuard · Staff decision support</footer>
    </div>
  </div>;
}
