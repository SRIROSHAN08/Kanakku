import { FormEvent, useState } from "react";
import {
  ArrowDownLeft, ArrowRight, ArrowUpRight, Bot, Check, ChevronDown, Coffee,
  CreditCard, Ellipsis, Heart, House, Pencil, Plus, Search, Send, Sparkles, Trash2, TrendingDown,
  Wallet, X,
} from "lucide-react";
import { categories, formatDate, formatMoney, monthLabel, today } from "../../shared/format";
import { ChatMessage, Dashboard, Entry, ModalState, Trip } from "../../shared/types";

function categoryIcon(category: string) {
  if (category === "Food & drink") return <Coffee size={18} />;
  if (category === "Friends paid") return <Heart size={18} />;
  if (category === "Home") return <House size={18} />;
  if (category === "Bills") return <CreditCard size={18} />;
  return <Wallet size={18} />;
}

export function Overview({
  dashboard, loading, month, onExpense, onIncome, onSeeAll, onAnalyze,
}: {
  dashboard: Dashboard | null; loading: boolean; month: string;
  onExpense: () => void; onIncome: () => void; onSeeAll: () => void; onAnalyze: () => void;
}) {
  const daily = dashboard?.daily ?? [];
  const peak = Math.max(1, ...daily.map((item) => item.amount));
  const bars = Array.from({ length: 15 }, (_, index) => {
    const day = String(index * 2 + 1).padStart(2, "0");
    const item = daily.find((entry) => Number(entry.day) >= Number(day) && Number(entry.day) < Number(day) + 2);
    return { day, amount: item?.amount ?? 0 };
  });
  const maxCategory = Math.max(1, ...(dashboard?.categories ?? []).map((item) => item.amount));
  const salaryCycle = dashboard?.salary_cycle;

  return (
    <section className="overview">
      <div className="page-heading-row overview-heading">
        <div>
          <p className="eyebrow">{salaryCycle ? `PAY CYCLE · SALARY CREDITED ${formatDate(salaryCycle.salary_date).toUpperCase()}` : `${monthLabel(month)} · YOUR MONTH AT A GLANCE`}</p>
          <h1>Your money, <span className="heading-accent">in balance.</span></h1>
          <p className="page-subtitle">{salaryCycle ? "Your available balance follows your salary date, not the calendar month. Charts below show this month." : "A little clarity goes a long way. Here’s where you stand."}</p>
        </div>
        <div className="heading-buttons">
          <button className="button button-light" onClick={onIncome}><Plus size={16} /> Add income</button>
          <button className="button button-dark" onClick={onExpense}><Plus size={16} /> Add expense</button>
        </div>
      </div>
      <div className="summary-grid">
        <article className="balance-card">
          <div className="balance-top"><span className="card-label">LEFT TO SPEND</span><span className="balance-icon"><Wallet size={18} /></span></div>
          <div className="balance-amount">{loading ? "—" : formatMoney(salaryCycle?.remaining ?? dashboard?.remaining ?? 0)}</div>
          <div className="balance-bottom"><span className="balance-indicator"><span /></span> {salaryCycle ? `Since salary credited ${formatDate(salaryCycle.salary_date)}` : "Income minus net expenses"}</div>
          <div className="balance-orbit orbit-one" /><div className="balance-orbit orbit-two" />
        </article>
        <MetricCard label={salaryCycle ? "CYCLE INCOME" : "INCOME"} value={salaryCycle?.income ?? dashboard?.income ?? 0} icon={<ArrowDownLeft size={17} />} tone="green" foot={salaryCycle ? "Since last salary" : "This month"} loading={loading} />
        <MetricCard label={salaryCycle ? "CYCLE SPENDING" : "NET EXPENSES"} value={salaryCycle?.expenses ?? dashboard?.expenses ?? 0} icon={<ArrowUpRight size={17} />} tone="orange" foot={salaryCycle ? "Since last salary" : "After repayments"} loading={loading} />
        <MetricCard label="SHARED BALANCES" value={dashboard?.friends_owe ?? 0} icon={<Heart size={16} />} tone="lavender" foot={`${dashboard?.open_loans ?? 0} open ${dashboard?.open_loans === 1 ? "payment" : "payments"}`} loading={loading} />
      </div>
      <div className="content-grid">
        <section className="panel spending-panel">
          <div className="panel-heading">
            <div><h2>Spending rhythm</h2><p>Your outflow across the month</p></div>
            <button className="select-pill" aria-label="Daily spending view">Daily <ChevronDown size={14} /></button>
          </div>
          {dashboard?.gross_expenses ? (
            <>
              <div className="chart-total">{formatMoney(dashboard.gross_expenses)} <span>total outflow</span></div>
              <div className="bar-chart" aria-label="Daily expense activity">
                {bars.map((bar, index) => (
                  <div className="bar-column" key={bar.day} title={`${bar.day}: ${formatMoney(bar.amount)}`}>
                    <div className={`bar-track ${index === 9 ? "highlight" : ""}`}>
                      <div className="bar-fill" style={{ height: `${bar.amount ? Math.max(7, (bar.amount / peak) * 100) : 3}%` }} />
                    </div><span>{bar.day}</span>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="chart-empty"><div className="chart-empty-icon"><TrendingDown size={20} /></div><strong>Your spending story starts here</strong><span>Add an expense to see your month take shape.</span></div>
          )}
          <div className="panel-footnote"><span className="legend-dot" /> Daily expenses <span className="footnote-right">1 — {new Date(`${month}-01T12:00:00`).toLocaleDateString("en-IN", { month: "short" })}</span></div>
        </section>
        <section className="panel category-panel">
          <div className="panel-heading"><div><h2>Where it goes</h2><p>Your top spending categories</p></div><button className="more-button" aria-label="Category details"><Ellipsis size={19} /></button></div>
          {dashboard?.categories.length ? (
            <div className="category-list">
              {dashboard.categories.slice(0, 4).map((item, index) => (
                <div className="category-row" key={item.category}>
                  <span className={`category-icon category-tone-${index % 4}`}>{categoryIcon(item.category)}</span>
                  <span className="category-name">{item.category}</span><span className="category-amount">{formatMoney(item.amount)}</span>
                  <div className="category-progress"><span style={{ width: `${Math.max(4, item.amount / maxCategory * 100)}%` }} /></div>
                </div>
              ))}
            </div>
          ) : (
            <div className="category-empty"><span className="empty-ring"><span /></span><strong>No expenses just yet</strong><span>Your categories will show up here.</span></div>
          )}
          <button className="text-button category-link" onClick={onSeeAll}>View transactions <ArrowRight size={15} /></button>
        </section>
      </div>
      <div className="bottom-grid">
        <section className="panel transactions-panel">
          <div className="panel-heading"><div><h2>Recent transactions</h2><p>The latest little things</p></div><button className="text-button" onClick={onSeeAll}>See all <ArrowRight size={15} /></button></div>
          {dashboard?.recent.length ? (
            <div className="recent-list">{dashboard.recent.slice(0, 4).map((entry) => <EntryRow entry={entry} key={entry.id} />)}</div>
          ) : (
            <div className="recent-empty"><span className="recent-empty-icon"><Wallet size={18} /></span><span><strong>A fresh start.</strong> Your transactions will appear here.</span></div>
          )}
        </section>
        <section className="coach-card">
          <div className="coach-sparkle"><Sparkles size={18} /></div>
          <div className="coach-copy"><span className="coach-label">A LITTLE INSIGHT</span><h2>Make your money<br />make more sense.</h2><p>Ask your AI money companion about your habits, trends, and goals.</p></div>
          <button className="coach-button" onClick={onAnalyze}>Chat with your analyzer <ArrowRight size={15} /></button>
          <span className="coach-decoration decoration-one" /><span className="coach-decoration decoration-two" />
        </section>
      </div>
      <div className="privacy-note"><span className="privacy-dot" /> Your finances stay yours. Stored securely in your account.</div>
    </section>
  );
}

function MetricCard({ label, value, icon, tone, foot, loading }: {
  label: string; value: number; icon: React.ReactNode; tone: string; foot: string; loading: boolean;
}) {
  return <article className="metric-card"><div className="metric-top"><span className="card-label">{label}</span><span className={`metric-icon ${tone}`}>{icon}</span></div><div className="metric-amount">{loading ? "—" : formatMoney(value)}</div><div className="metric-foot">{foot}</div></article>;
}

function EntryRow({ entry, onEdit, onDelete, onRepay, onMarkPaid, payingLoanId }: {
  entry: Entry;
  onEdit?: (entry: Entry) => void;
  onDelete?: (entry: Entry) => void;
  onRepay?: (entry: Entry) => void;
  onMarkPaid?: (entry: Entry) => void;
  payingLoanId?: number | null;
}) {
  const isCredit = entry.type === "income" || entry.type === "reimbursement";
  const isBorrowedCredit = entry.type === "income" && entry.category === "Borrowed money";
  const title = isBorrowedCredit ? (entry.note || `Borrowed from ${entry.friend_name}`) :
    entry.type === "income" ? (entry.note || "Income") :
    entry.type === "reimbursement" ? (entry.note || `Repayment from ${entry.friend_name}`) : entry.note || entry.category;
  const sub = isBorrowedCredit ? `Borrowed from ${entry.friend_name}` :
    entry.type === "income" ? entry.category :
    entry.type === "reimbursement" ? (entry.category === "Shared expenses" ? "Shared expenses" : `Friends paid · ${entry.friend_name ?? ""}`) :
      entry.category === "Friends paid" ? `${entry.friend_name} · ${entry.category}` : entry.category;
  return (
    <div className="entry-row">
      <span className={`entry-icon ${entry.type === "income" ? "entry-income" : entry.type === "reimbursement" ? "entry-repayment" : "entry-expense"}`}>{categoryIcon(entry.category)}</span>
      <span className="entry-copy"><strong>{title}</strong><span>{sub}</span></span><span className="entry-date">{formatDate(entry.date)}</span>
      <span className={`entry-amount ${isCredit ? "positive" : ""}`}>{isCredit ? "+" : "−"}{formatMoney(entry.amount)}</span>
      {entry.type === "expense" && entry.category === "Friends paid" && entry.outstanding > 0 && onRepay && onMarkPaid && (
        <span className="entry-actions repayment-actions">
          <button className="repayment-action-text" onClick={() => onRepay(entry)} aria-label={`Record partial repayment for ${entry.friend_name}`}>Partial</button>
          <button className="repayment-action-text paid-action" onClick={() => onMarkPaid(entry)} disabled={payingLoanId === entry.id} aria-label={`Mark ${entry.friend_name} as paid`}>
            {payingLoanId === entry.id ? "Saving…" : "Paid"}
          </button>
        </span>
      )}
      {entry.type === "expense" && entry.category === "Friends paid" && entry.outstanding === 0 && (
        <span className="friend-paid-status">Paid back</span>
      )}
      {entry.type === "expense" && entry.category !== "Loan repayment" && onEdit && onDelete && <span className="entry-actions"><button aria-label={`Edit ${title}`} title="Edit expense" onClick={() => onEdit(entry)}><Pencil size={14} /></button><button aria-label={`Delete ${title}`} title="Delete expense" onClick={() => onDelete(entry)}><Trash2 size={14} /></button></span>}
    </div>
  );
}

export function EntryList({ entries, loading, payingLoanId, onEdit, onDelete, onRepay, onMarkPaid }: {
  entries: Entry[];
  loading: boolean;
  payingLoanId: number | null;
  onEdit: (entry: Entry) => void;
  onDelete: (entry: Entry) => void;
  onRepay: (entry: Entry) => void;
  onMarkPaid: (entry: Entry) => void;
}) {
  const [search, setSearch] = useState("");
  const visible = entries.filter((entry) =>
    [entry.category, entry.note, entry.friend_name ?? ""].some((value) => value.toLowerCase().includes(search.toLowerCase())),
  );
  return (
    <div className="panel full-list-panel">
      <div className="list-toolbar"><span className="list-count">{loading ? "Loading…" : `${visible.length} ${visible.length === 1 ? "transaction" : "transactions"}`}</span><label className="search-field"><Search size={16} /><input placeholder="Search transactions" value={search} onChange={(event) => setSearch(event.target.value)} /></label></div>
      {visible.length ? visible.map((entry) => <EntryRow entry={entry} key={entry.id} onEdit={onEdit} onDelete={onDelete} onRepay={onRepay} onMarkPaid={onMarkPaid} payingLoanId={payingLoanId} />) :
        <div className="empty-state"><span className="empty-state-mark"><Wallet size={20} /></span><strong>{loading ? "Getting your transactions…" : "Nothing to see here yet"}</strong><span>{loading ? "Just a moment." : "Your transactions will show up here when you add them."}</span></div>}
    </div>
  );
}

export function AnalyzerPage({ messages, question, sending, month, onQuestionChange, onSend, onPrompt }: {
  messages: ChatMessage[]; question: string; sending: boolean; month: string;
  onQuestionChange: (value: string) => void; onSend: () => void; onPrompt: (value: string) => void;
}) {
  return (
    <section className="subpage analyzer-page">
      <div className="page-heading-row"><div><p className="eyebrow">A SMARTER WAY TO SEE THE BIG PICTURE</p><h1>Your money companion<span className="title-period">.</span></h1><p className="page-subtitle">A thoughtful look at your numbers for {monthLabel(month)}.</p></div></div>
      <div className="analyzer-layout">
        <div className="analyzer-main panel">
          <div className="chat-header"><div className="chat-avatar"><Sparkles size={18} /></div><div><strong>Kanakku analyzer</strong><span><i /> Ready to help</span></div><span className="chat-header-note">YOUR PRIVATE MONEY SPACE</span></div>
          <div className="chat-messages">{messages.map((message, index) => <div className={`message-row ${message.role}`} key={`${index}-${message.text.slice(0, 10)}`}>{message.role === "assistant" && <div className="message-avatar"><Bot size={16} /></div>}<div className="message-bubble">{message.text}</div></div>)}{sending && <div className="message-row assistant"><div className="message-avatar"><Bot size={16} /></div><div className="message-bubble typing"><i /><i /><i /></div></div>}</div>
          <div className="suggested-prompts"><span>TRY ASKING</span>{["How am I spending since my last salary?", "Where is most of my money going?", "What is still owed from shared expenses?"].map((prompt) => <button key={prompt} onClick={() => onPrompt(prompt)}>{prompt}<ArrowRight size={13} /></button>)}</div>
          <form className="chat-input-row" onSubmit={(event) => { event.preventDefault(); onSend(); }}><input aria-label="Ask about your money" placeholder="Ask anything about your money…" value={question} onChange={(event) => onQuestionChange(event.target.value)} /><button type="submit" aria-label="Send message" disabled={!question.trim() || sending}><Send size={17} /></button></form>
          <p className="chat-disclaimer"><span className="privacy-dot" /> Your answers are based on your saved transactions and stay in your account.</p>
        </div>
        <aside className="analyzer-aside"><div className="insight-intro"><span className="insight-symbol"><Sparkles size={19} /></span><span className="coach-label">YOUR MONEY, UNDERSTOOD</span><h2>Clarity feels<br />pretty good.</h2><p>Get a fresh perspective on your habits, without the spreadsheets.</p></div><div className="insight-feature"><span><TrendingDown size={16} /></span><div><strong>Notice your patterns</strong><small>See where your spending is headed.</small></div></div><div className="insight-feature"><span><Heart size={16} /></span><div><strong>Stay on top of paybacks</strong><small>Know what’s still owed to you.</small></div></div><div className="insight-feature"><span><Wallet size={16} /></span><div><strong>Make room for goals</strong><small>Find little ways to save more.</small></div></div><div className="insight-local"><span className="privacy-dot" /> Private by design</div></aside>
      </div>
    </section>
  );
}

export function EntryModal({ modal, activeTrip, onClose, onSubmit }: {
  modal: Exclude<ModalState, null>; activeTrip: Trip | null;
  onClose: () => void; onSubmit: (event: FormEvent<HTMLFormElement>) => void;
}) {
  const isIncome = modal.kind === "income";
  const isRepayment = modal.kind === "repayment";
  const isEdit = modal.kind === "edit";
  const isDelete = modal.kind === "delete";
  const isSharedCreate = modal.kind === "shared-expense";
  const isBorrow = modal.kind === "borrow";
  const isLoanRepayment = modal.kind === "loan-repayment";
  const [category, setCategory] = useState(
    isEdit ? modal.entry.category : isRepayment ? "Friends paid" : isIncome ? "Salary & income" : "Food & drink",
  );
  const [amount, setAmount] = useState(
    isEdit ? String(modal.entry.amount) :
      isRepayment || isLoanRepayment ? String(modal.loan.outstanding) : "",
  );
  const needsFriend = !isIncome && !isBorrow && !isRepayment && !isLoanRepayment && !isEdit && !isDelete && !isSharedCreate && category === "Friends paid";
  const heading = isDelete ? "Delete this expense" : isEdit ? "Edit expense" : isSharedCreate ? "Create a split" :
    isLoanRepayment ? "Record a loan repayment" : isRepayment ? "Record a repayment" :
      isBorrow ? "Record borrowed money" : isIncome ? "Add income" : "Add an expense";
  const helper = isLoanRepayment ? `To ${modal.loan.friend_name} · ${formatMoney(modal.loan.outstanding)} still to return` :
    isRepayment ? `From ${modal.loan.friend_name} · ${formatMoney(modal.loan.outstanding)} still outstanding` :
    isDelete ? `This will remove “${modal.entry.note || modal.entry.category}” from your active records. You can undo this change.` :
      isEdit ? "Update the details for this expense." :
        isSharedCreate ? "Split a bill evenly across everyone, including you." :
          isBorrow ? "Record money received that you’ll need to return. It is not counted as earned income." :
            isIncome ? "A little more clarity on what comes in." : "Every little thing adds up. Keep track of it here.";
  return (
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="entry-modal" role="dialog" aria-modal="true" aria-labelledby="modal-heading">
        <div className="modal-header"><div><p className="eyebrow">YOUR MONEY, YOUR WAY</p><h2 id="modal-heading">{heading}<span className="title-period">.</span></h2><p>{helper}</p></div><button className="icon-button modal-close" onClick={onClose} aria-label="Close dialog"><X size={19} /></button></div>
        <form onSubmit={onSubmit}>
          <input type="hidden" name="kind" value={isDelete ? "delete" : isEdit ? "edit" : isSharedCreate ? "shared-expense" : isLoanRepayment ? "loan-repayment" : isRepayment ? "repayment" : isBorrow ? "borrow" : isIncome ? "income" : "expense"} />
          {!isDelete && isIncome && <label className="form-label">Income type<span className="select-wrap"><select name="category" value={category} onChange={(event) => setCategory(event.target.value)}><option value="Salary & income">Salary</option><option value="Other income">Other income</option></select><ChevronDown size={15} /></span></label>}
          {!isDelete && !isIncome && !isBorrow && !isRepayment && !isLoanRepayment && <label className="form-label">{isSharedCreate ? "Bill category" : "Category"}<span className="select-wrap"><select name="category" value={category} disabled={isEdit && modal.entry.category === "Friends paid"} onChange={(event) => setCategory(event.target.value)}>{categories.filter((item) => item !== "Friends paid" || (!isSharedCreate && (!isEdit || modal.entry.category === "Friends paid"))).map((item) => <option key={item}>{item}</option>)}</select><ChevronDown size={15} /></span></label>}
          {isIncome && <p className="field-hint">{category === "Salary & income" ? "Use the date your salary was credited. Spending-cycle analysis starts from this date." : "Other income is counted as income but does not reset your salary spending cycle."}</p>}
          {activeTrip && (isSharedCreate || modal.kind === "expense") && <label className="trip-entry-toggle"><input type="checkbox" name="include_in_active_trip" defaultChecked /><span><strong>Add to {activeTrip.title}</strong><small>Uncheck for spending unrelated to this trip.</small></span></label>}
          {isSharedCreate && <label className="form-label">People in the split, including you<input name="member_count" type="number" min="2" max="100" step="1" defaultValue="2" required /><small className="field-hint">The remaining members are shown anonymously.</small></label>}
          {isEdit && modal.entry.is_shared_expense && <label className="form-label">People in the split, including you<input name="member_count" type="number" min="2" max="100" step="1" defaultValue={modal.entry.member_count ?? 2} required /></label>}
          {isEdit && modal.entry.category === "Friends paid" && <p className="repayment-note"><Heart size={16} /><span>This expense keeps its Friends paid category and recipient.</span></p>}
          {needsFriend && <label className="form-label">Friend’s name<input name="friend_name" placeholder="Who did you cover for?" required autoFocus /></label>}
          {isBorrow && <label className="form-label">Lender’s name<input name="lender_name" placeholder="Who lent you the money?" required autoFocus /></label>}
          {!isDelete && <label className="form-label">{isIncome ? "Income source" : isBorrow ? "What is the loan for?" : isLoanRepayment ? "Note" : "What was it for?"}<input name="note" placeholder={isIncome ? "e.g. Monthly salary" : isBorrow ? "e.g. Emergency expense" : needsFriend ? "e.g. Dinner last Friday" : "Add a note (optional)"} defaultValue={isEdit ? modal.entry.note : ""} required={isIncome} /></label>}
          {!isDelete && <div className="form-two-col"><label className="form-label">Amount<span className="amount-input"><span>₹</span><input name="amount" type="number" min="0.01" step="0.01" placeholder="0.00" value={amount} onChange={(event) => setAmount(event.target.value)} required /></span></label><label className="form-label">Date<input name="date" type="date" defaultValue={isEdit ? modal.entry.date : today} required /></label></div>}
          {(isRepayment || isLoanRepayment) && <div className="repayment-note"><Heart size={16} /><span>{isLoanRepayment ? "A partial repayment is fine. Enter the amount you are returning now." : "A partial repayment is fine. Add just what they paid back today."}</span></div>}
          {needsFriend && <div className="repayment-note"><Heart size={16} /><span>This expense will count against your balance until your friend pays you back.</span></div>}
          <div className="modal-actions"><button type="button" className="button button-light" onClick={onClose}>Cancel</button><button type="submit" className={`button ${isDelete ? "button-danger" : "button-dark"}`}><Check size={16} />{isDelete ? "Delete expense" : isEdit ? "Save changes" : isSharedCreate ? "Create split" : isLoanRepayment ? "Save repayment" : isRepayment ? "Save repayment" : isBorrow ? "Record borrowing" : isIncome ? "Add income" : "Save expense"}</button></div>
        </form>
      </section>
    </div>
  );
}
