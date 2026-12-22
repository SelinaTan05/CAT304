export function LoadState({error,children}) {
  if(error) return <p className="notice" role="alert">Could not refresh this information. Reconnecting automatically.</p>;
  return children || <p role="status" className="muted">Loading…</p>;
}
