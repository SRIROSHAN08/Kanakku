import { useEffect, useState } from "react";
import { Activity, Bot, CircleDollarSign, Users } from "lucide-react";
import { apiRequest } from "../../shared/api/client";
import { formatDate } from "../../shared/format";

type AdminStats = {
  users: { total: number; new_30d: number; active_30d: number };
  transactions: { total: number; users: number };
  ai: { requests: number; input_tokens: number; output_tokens: number; cost_usd: number };
  ai_daily: { day: string; requests: number; cost_usd: number }[];
  recent_events: { id: number; event_type: string; metadata: Record<string, string>; created_at: string; email: string }[];
};

type Account = {
  id: number; email: string; role: string; is_active: number; created_at: string;
  transactions: number; ai_requests: number;
};

export default function AdminPage() {
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([
      apiRequest<AdminStats>("/api/admin/overview"),
      apiRequest<{ items: Account[] }>("/api/admin/users"),
    ]).then(([overview, users]) => {
      setStats(overview);
      setAccounts(users.items);
    }).catch((reason: unknown) => {
      setError(reason instanceof Error ? reason.message : "Could not load admin metrics.");
    });
  }, []);

  if (error) return <div className="error-banner" role="alert">{error}</div>;
  if (!stats) return <div className="admin-loading">Loading your operations dashboard…</div>;

  const cards = [
    { label: "TOTAL USERS", value: stats.users.total.toLocaleString(), detail: `+${stats.users.new_30d} in the last 30 days`, icon: <Users size={18} />, tone: "green" },
    { label: "ACTIVE USERS", value: stats.users.active_30d.toLocaleString(), detail: "Signed in in the last 30 days", icon: <Activity size={18} />, tone: "lavender" },
    { label: "CALCULATIONS", value: stats.transactions.total.toLocaleString(), detail: `Across ${stats.transactions.users} personal accounts`, icon: <CircleDollarSign size={18} />, tone: "orange" },
    { label: "AI REQUESTS", value: stats.ai.requests.toLocaleString(), detail: `$${stats.ai.cost_usd.toFixed(4)} estimated provider cost`, icon: <Bot size={18} />, tone: "green" },
  ];

  return (
    <section className="subpage admin-page">
      <div className="page-heading-row">
        <div><p className="eyebrow">OPERATIONS & PRODUCT HEALTH</p><h1>Admin overview<span className="title-period">.</span></h1><p className="page-subtitle">Usage, account activity, and estimated AI costs at a glance.</p></div>
        <span className="admin-live"><i /> Live account metrics</span>
      </div>
      <div className="admin-stat-grid">
        {cards.map((card) => (
          <article className="metric-card admin-stat" key={card.label}>
            <div className="metric-top"><span className="card-label">{card.label}</span><span className={`metric-icon ${card.tone}`}>{card.icon}</span></div>
            <div className="metric-amount">{card.value}</div><div className="metric-foot">{card.detail}</div>
          </article>
        ))}
      </div>
      <div className="admin-detail-grid">
        <section className="panel admin-panel">
          <div className="panel-heading"><div><h2>AI usage & cost</h2><p>Provider usage reported by the configured endpoint</p></div></div>
          <div className="ai-usage-totals">
            <div><span>Estimated cost</span><strong>${stats.ai.cost_usd.toFixed(6)}</strong></div>
            <div><span>Input tokens</span><strong>{stats.ai.input_tokens.toLocaleString()}</strong></div>
            <div><span>Output tokens</span><strong>{stats.ai.output_tokens.toLocaleString()}</strong></div>
          </div>
          <div className="admin-event-list">
            <h3>Recent AI requests</h3>
            {stats.ai_daily.length ? [...stats.ai_daily].reverse().slice(0, 7).map((day) => (
              <div className="admin-event-row" key={day.day}><span>{formatDate(day.day)}</span><strong>{day.requests} requests</strong><span>${day.cost_usd.toFixed(5)}</span></div>
            )) : <p className="admin-empty-note">AI requests will show here as users start chatting with their analyzer.</p>}
          </div>
        </section>
        <section className="panel admin-panel">
          <div className="panel-heading"><div><h2>Activity log</h2><p>Account, page, and finance activity (no financial notes or chat text)</p></div></div>
          <div className="admin-event-list">
            {stats.recent_events.length ? stats.recent_events.map((event) => (
              <div className="admin-audit-row" key={event.id}>
                <span className="audit-dot" />
                <div><strong>{event.event_type.replace(/_/g, " ")}</strong><small>{event.email ?? "Unauthenticated"}{event.metadata.screen ? ` · ${event.metadata.screen}` : ""}</small></div>
                <time>{new Date(event.created_at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}</time>
              </div>
            )) : <p className="admin-empty-note">No activity recorded yet.</p>}
          </div>
        </section>
      </div>
      <section className="panel admin-users-panel">
        <div className="panel-heading"><div><h2>Accounts</h2><p>Per-user activity summary. Private financial data is not shown.</p></div><span className="user-total">{accounts.length} accounts</span></div>
        <div className="admin-table-wrap">
          <table><thead><tr><th>ACCOUNT</th><th>ROLE</th><th>STATUS</th><th>TRANSACTIONS</th><th>AI REQUESTS</th><th>JOINED</th></tr></thead>
            <tbody>{accounts.map((account) => (
              <tr key={account.id}><td>{account.email}</td><td><span className={`role-pill ${account.role}`}>{account.role}</span></td><td><span className={`status-pill ${account.is_active ? "active" : "disabled"}`}>{account.is_active ? "Active" : "Disabled"}</span></td><td>{account.transactions.toLocaleString()}</td><td>{account.ai_requests.toLocaleString()}</td><td>{formatDate(account.created_at.slice(0, 10))}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </section>
      <p className="admin-cost-note">AI cost is an estimate based on token usage and the rates in your environment configuration. Local analyzer requests have no provider cost.</p>
    </section>
  );
}
