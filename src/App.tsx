import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  BookOpen, CircleHelp, CreditCard, Heart, House, LogOut, Plus, ShieldCheck,
  Sparkles,
} from "lucide-react";
import AdminPage from "./features/admin/AdminPage";
import AuthPage from "./features/auth/AuthPage";
import {
  AnalyzerPage, EntryList, EntryModal, Overview,
} from "./features/finance/components";
import SharedExpensesPage from "./features/finance/SharedExpensesPage";
import UserGuidePage from "./features/guide/UserGuidePage";
import { ApiError, apiRequest } from "./shared/api/client";
import { currentMonth, today } from "./shared/format";
import { ChatMessage, Dashboard, Entry, FinanceView, Loan, ModalState, SharedExpense, User } from "./shared/types";

type Screen = FinanceView | "admin";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [screen, setScreen] = useState<Screen>("overview");
  const [month, setMonth] = useState(currentMonth);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [splits, setSplits] = useState<SharedExpense[]>([]);
  const [modal, setModal] = useState<ModalState>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [undoAvailable, setUndoAvailable] = useState(false);
  const [redoAvailable, setRedoAvailable] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [settlingMemberId, setSettlingMemberId] = useState<number | null>(null);
  const [payingLoanId, setPayingLoanId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([
    { role: "assistant", text: "Hey! I’m your money companion. Ask me about your spending, savings, or shared expenses waiting to be collected." },
  ]);
  const [question, setQuestion] = useState("");
  const [sending, setSending] = useState(false);
  const pendingSharedMembers = splits.reduce(
    (total, split) => total + split.members.filter((member) => member.status === "pending").length,
    0,
  );

  useEffect(() => {
    apiRequest<User>("/api/auth/me")
      .then(setUser)
      .catch((reason: unknown) => {
        if (!(reason instanceof ApiError && reason.status === 401)) {
          setError(reason instanceof Error ? reason.message : "Could not connect to Kanakku.");
        }
      })
      .finally(() => setAuthLoading(false));
  }, []);

  useEffect(() => {
    const handleExpiredSession = () => {
      setUser(null);
      setDashboard(null);
      setEntries([]);
      setError("Your session expired. Please sign in again.");
    };
    window.addEventListener("kanakku:session-expired", handleExpiredSession);
    return () => window.removeEventListener("kanakku:session-expired", handleExpiredSession);
  }, []);

  const refresh = useCallback(async () => {
    if (!user || screen === "admin") return;
    setLoading(true);
    setError("");
    try {
      const [summary, userEntries, sharedExpenses] = await Promise.all([
        apiRequest<Dashboard>(`/api/dashboard?month=${month}`),
        apiRequest<Entry[]>(`/api/entries?month=${month}`),
        apiRequest<SharedExpense[]>("/api/shared-expenses"),
      ]);
      setDashboard(summary);
      setEntries(userEntries);
      setSplits(sharedExpenses);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load your finances.");
    } finally {
      setLoading(false);
    }
  }, [month, refreshKey, screen, user]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!user) return;
    const screenName = screen === "admin" ? "admin" : screen;
    apiRequest("/api/events", {
      method: "POST",
      body: JSON.stringify({ event_type: "page_view", screen: screenName }),
    }).catch((reason: unknown) => {
      console.error("Could not record page activity", reason);
    });
  }, [screen, user]);

  function navigate(next: Screen) {
    if (next === "admin" && user?.role !== "admin") return;
    setScreen(next);
  }

  async function signOut() {
    try {
      await apiRequest("/api/auth/logout", { method: "POST" });
      setUser(null);
      setScreen("overview");
      setDashboard(null);
      setEntries([]);
      setSplits([]);
      setUndoAvailable(false);
      setRedoAvailable(false);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not sign out.");
    }
  }

  async function submitEntry(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const kind = form.get("kind") as "income" | "expense" | "repayment" | "edit" | "delete" | "shared-expense";
    const amount = Number(form.get("amount"));
    const date = String(form.get("date"));
    const note = String(form.get("note") ?? "");
    try {
      if (kind === "delete" && modal?.kind === "delete") {
        await apiRequest(`/api/entries/${modal.entry.id}`, { method: "DELETE" });
        setNotice("Expense deleted.");
      } else if (kind === "edit" && modal?.kind === "edit") {
        const category = String(form.get("category"));
        await apiRequest(`/api/entries/${modal.entry.id}`, {
          method: "PUT",
          body: JSON.stringify({
            amount, date, note,
            ...(modal.entry.category === "Friends paid" ? {} : { category }),
            ...(modal.entry.is_shared_expense ? { member_count: Number(form.get("member_count")) } : {}),
          }),
        });
        setNotice("Expense updated.");
      } else if (kind === "shared-expense") {
        await apiRequest<SharedExpense>("/api/shared-expenses", {
          method: "POST",
          body: JSON.stringify({
            amount, date, note, category: String(form.get("category")),
            member_count: Number(form.get("member_count")),
          }),
        });
        setNotice("Shared expense created.");
      } else if (kind === "repayment" && modal?.kind === "repayment") {
        await apiRequest(`/api/entries/${modal.loan.id}/repayments`, {
          method: "POST", body: JSON.stringify({ amount, date, note }),
        });
        setNotice("Repayment recorded.");
      } else {
        const category = kind === "income" ? "Salary & income" : String(form.get("category"));
        const friendName = kind === "expense" && category === "Friends paid" ? String(form.get("friend_name")) : null;
        await apiRequest("/api/entries", {
          method: "POST",
          body: JSON.stringify({ type: kind, amount, date, note, category, friend_name: friendName }),
        });
        setNotice(kind === "income" ? "Income added." : "Expense added.");
      }
      setModal(null);
      setUndoAvailable(true);
      setRedoAvailable(false);
      setRefreshKey((value) => value + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save this entry.");
    }
  }

  async function markPaid(loan: Loan) {
    setPayingLoanId(loan.id);
    setError("");
    try {
      await apiRequest(`/api/entries/${loan.id}/repayments`, {
        method: "POST",
        body: JSON.stringify({ amount: loan.outstanding, date: today, note: "Paid in full" }),
      });
      setNotice("Repayment recorded.");
      setUndoAvailable(true);
      setRedoAvailable(false);
      setRefreshKey((value) => value + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not record this repayment.");
    } finally {
      setPayingLoanId(null);
    }
  }

  async function settleMember(split: SharedExpense, memberId: number, status: "paid" | "covered") {
    setSettlingMemberId(memberId);
    setError("");
    try {
      await apiRequest(`/api/shared-expenses/${split.id}/members/${memberId}/settle`, {
        method: "POST",
        body: JSON.stringify({ status, date: today }),
      });
      setNotice(status === "paid" ? "Member payment recorded." : "Member share marked as covered.");
      setUndoAvailable(true);
      setRedoAvailable(false);
      setRefreshKey((value) => value + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update this member’s share.");
    } finally {
      setSettlingMemberId(null);
    }
  }

  async function undoLatest() {
    setError("");
    try {
      const result = await apiRequest<{ status: string; action_type: string }>("/api/history/undo", { method: "POST" });
      setNotice(`Undid ${result.action_type.replace(/_/g, " ")}.`);
      setUndoAvailable(false);
      setRedoAvailable(true);
      setRefreshKey((value) => value + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not undo that change.");
    }
  }

  async function redoLatest() {
    setError("");
    try {
      const result = await apiRequest<{ status: string; action_type: string }>("/api/history/redo", { method: "POST" });
      setNotice(`Redid ${result.action_type.replace(/_/g, " ")}.`);
      setUndoAvailable(true);
      setRedoAvailable(false);
      setRefreshKey((value) => value + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not redo that change.");
    }
  }

  async function sendQuestion(text = question) {
    const prompt = text.trim();
    if (!prompt || sending) return;
    setMessages((items) => [...items, { role: "user", text: prompt }]);
    setQuestion("");
    setSending(true);
    try {
      const result = await apiRequest<{ answer: string }>("/api/analyze", {
        method: "POST", body: JSON.stringify({ message: prompt, month }),
      });
      setMessages((items) => [...items, { role: "assistant", text: result.answer }]);
    } catch (reason) {
      setMessages((items) => [...items, { role: "assistant", text: reason instanceof Error ? reason.message : "I couldn’t analyze that just now." }]);
    } finally {
      setSending(false);
    }
  }

  if (authLoading) return <div className="app-loading">Opening your private money space…</div>;
  if (!user) return <><AuthPage onAuthenticated={(authenticatedUser) => { setError(""); setUser(authenticatedUser); }} />{error && <div className="auth-connection-error" role="alert">{error}</div>}</>;

  const title = screen === "overview" ? "Overview" :
    screen === "transactions" ? "All transactions" :
      screen === "shared" ? "Shared expenses" :
        screen === "guide" ? "User guide" :
          screen === "analyzer" ? "Your money companion" : "Admin overview";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); navigate("overview"); }}>
          <span className="brand-mark"><span /></span><span>kanakku<span className="brand-dot">.</span></span>
        </a>
        <div className="sidebar-caption">YOUR SPACE</div>
        <nav className="primary-nav" aria-label="Main navigation">
          <button aria-label="Overview" className={`nav-link ${screen === "overview" ? "active" : ""}`} onClick={() => navigate("overview")}><House size={18} /><span>Overview</span></button>
          <button aria-label="Transactions" className={`nav-link ${screen === "transactions" ? "active" : ""}`} onClick={() => navigate("transactions")}><CreditCard size={18} /><span>Transactions</span></button>
          <button aria-label="Shared expenses" className={`nav-link ${screen === "shared" ? "active" : ""}`} onClick={() => navigate("shared")}><Heart size={18} /><span>Shared expenses</span>{pendingSharedMembers > 0 && <span className="nav-count">{pendingSharedMembers}</span>}</button>
          <button aria-label="AI analyzer" className={`nav-link ${screen === "analyzer" ? "active" : ""}`} onClick={() => navigate("analyzer")}><Sparkles size={18} /><span>AI analyzer</span><span className="nav-new">NEW</span></button>
          <button aria-label="User guide" className={`nav-link ${screen === "guide" ? "active" : ""}`} onClick={() => navigate("guide")}><BookOpen size={18} /><span>User guide</span></button>
          {user.role === "admin" && <button aria-label="Admin dashboard" className={`nav-link ${screen === "admin" ? "active" : ""}`} onClick={() => navigate("admin")}><ShieldCheck size={18} /><span>Admin dashboard</span></button>}
        </nav>
        <div className="sidebar-separator" />
        <button className="add-income-link" onClick={() => setModal({ kind: "income" })}><span className="income-icon"><Plus size={16} /></span><span><strong>Add income</strong><small>Salary or side hustle</small></span></button>
        <div className="sidebar-tip"><div className="tip-icon"><Sparkles size={17} /></div><strong>A little goes a long way</strong><p>Small daily choices add up to big financial wins.</p></div>
        <div className="profile"><div className="avatar">{user.email.slice(0, 1).toUpperCase()}</div><div className="profile-copy"><strong>{user.email}</strong><span>{user.role === "admin" ? "Administrator" : "Personal space"}</span></div><button className="profile-signout" aria-label="Sign out" title="Sign out" onClick={() => void signOut()}><LogOut size={16} /></button></div>
      </aside>
      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb"><span>My finances</span><span className="crumb-slash">/</span><strong>{title}</strong></div>
          <div className="topbar-actions">
            {screen !== "admin" && <label className="month-picker"><span className="sr-only">Choose month</span><input aria-label="Choose month" type="month" value={month} onChange={(event) => setMonth(event.target.value)} /><span className="month-chevron">⌄</span></label>}
            <button className="icon-button help-button" aria-label="User guide" title="Open the user guide" onClick={() => navigate("guide")}><CircleHelp size={18} /></button>
            <div className="avatar top-avatar">{user.email.slice(0, 1).toUpperCase()}</div>
          </div>
        </header>
        <div className="page-content">
          {error && <div className="error-banner" role="alert">{error}<button onClick={() => { setError(""); setRefreshKey((value) => value + 1); }}>Dismiss</button></div>}
          {notice && <div className="success-banner" role="status"><span>{notice}</span><div className="success-actions">{undoAvailable && <button onClick={() => void undoLatest()}>Undo</button>}{redoAvailable && <button onClick={() => void redoLatest()}>Redo</button>}<button onClick={() => setNotice("")}>Dismiss</button></div></div>}
          {screen === "admin" && user.role === "admin" && <AdminPage />}
          {screen === "overview" && <Overview dashboard={dashboard} loading={loading} month={month} onExpense={() => setModal({ kind: "expense" })} onIncome={() => setModal({ kind: "income" })} onSeeAll={() => navigate("transactions")} onAnalyze={() => navigate("analyzer")} />}
          {screen === "transactions" && <section className="subpage"><div className="page-heading-row"><div><p className="eyebrow">{new Date(`${month}-01T12:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" })}</p><h1>{title}<span className="title-period">.</span></h1><p className="page-subtitle">A clear view of where your money went.</p></div><button className="button button-dark" onClick={() => setModal({ kind: "expense" })}><Plus size={16} /> Add expense</button></div><EntryList entries={entries} loading={loading} payingLoanId={payingLoanId} onEdit={(entry) => setModal({ kind: "edit", entry })} onDelete={(entry) => setModal({ kind: "delete", entry })} onRepay={(loan) => setModal({ kind: "repayment", loan })} onMarkPaid={(loan) => void markPaid(loan)} /></section>}
          {screen === "shared" && <SharedExpensesPage splits={splits} loading={loading} settlingMemberId={settlingMemberId} onCreate={() => setModal({ kind: "shared-expense" })} onSettleMember={(split, id, status) => void settleMember(split, id, status)} />}
          {screen === "analyzer" && <AnalyzerPage messages={messages} question={question} sending={sending} month={month} onQuestionChange={setQuestion} onSend={() => void sendQuestion()} onPrompt={(prompt) => void sendQuestion(prompt)} />}
          {screen === "guide" && <UserGuidePage isAdmin={user.role === "admin"} />}
        </div>
      </main>
      {modal && <EntryModal modal={modal} onClose={() => setModal(null)} onSubmit={submitEntry} />}
    </div>
  );
}
