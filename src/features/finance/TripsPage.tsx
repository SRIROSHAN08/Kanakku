import { FormEvent, useState } from "react";
import { CalendarDays, Check, Map, Pencil, Plus, RotateCcw, Wallet, X } from "lucide-react";
import { formatDate, formatMoney } from "../../shared/format";
import { Trip } from "../../shared/types";

type Props = {
  trips: Trip[];
  onStart: (title: string, budget: number | null) => Promise<void>;
  onUpdate: (tripId: number, title: string, budget: number | null) => Promise<void>;
  onComplete: (tripId: number) => Promise<void>;
  onReopen: (tripId: number) => Promise<void>;
};

export default function TripsPage({ trips, onStart, onUpdate, onComplete, onReopen }: Props) {
  const activeTrip = trips.find((trip) => trip.status === "active") ?? null;
  const completedTrips = trips.filter((trip) => trip.status === "completed");
  const [formTrip, setFormTrip] = useState<Trip | null | undefined>(undefined);
  const [title, setTitle] = useState("");
  const [budget, setBudget] = useState("");
  const [endingTrip, setEndingTrip] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");

  function openForm(trip: Trip | null = null) {
    setFormTrip(trip);
    setTitle(trip?.title ?? "");
    setBudget(trip?.budget == null ? "" : String(trip.budget));
  }

  async function submitTrip(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const parsedBudget = budget.trim() ? Number(budget) : null;
    setBusy(true);
    setActionError("");
    try {
      if (formTrip) await onUpdate(formTrip.id, title.trim(), parsedBudget);
      else await onStart(title.trim(), parsedBudget);
      setFormTrip(undefined);
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : "Could not save this trip.");
    } finally {
      setBusy(false);
    }
  }

  async function runTripAction(action: () => Promise<void>) {
    setBusy(true);
    setActionError("");
    try {
      await action();
      setEndingTrip(null);
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : "Could not update this trip.");
    } finally {
      setBusy(false);
    }
  }

  const tripSwitch = (
    <button
      type="button"
      className={`trip-mode-switch ${activeTrip ? "is-active" : ""}`}
      role="switch"
      aria-checked={Boolean(activeTrip)}
      aria-label="Trip mode"
      disabled={busy}
      onClick={() => activeTrip ? setEndingTrip(activeTrip.id) : openForm()}
    >
      <span className="trip-switch-track"><span /></span>
      <span>{activeTrip ? "Trip mode on" : "Trip mode off"}</span>
    </button>
  );

  return (
    <section className="subpage trips-page">
      <div className="page-heading-row trips-heading">
        <div>
          <p className="eyebrow">YOUR TRAVEL, IN ONE PLACE</p>
          <h1>Trips<span className="title-period">.</span></h1>
          <p className="page-subtitle">Keep trip spending organized without separating it from your everyday balance.</p>
        </div>
        {tripSwitch}
      </div>
      {actionError && <div className="error-banner" role="alert">{actionError}<button onClick={() => setActionError("")}>Dismiss</button></div>}

      {activeTrip && (
        <TripCard
          trip={activeTrip}
          active
          busy={busy}
          ending={endingTrip === activeTrip.id}
          onEdit={() => openForm(activeTrip)}
          onFinish={() => setEndingTrip(activeTrip.id)}
          onCancelFinish={() => setEndingTrip(null)}
          onConfirmFinish={() => void runTripAction(() => onComplete(activeTrip.id))}
        />
      )}

      {!activeTrip && !completedTrips.length && (
        <div className="panel trips-empty">
          <span className="trips-empty-icon"><Map size={23} /></span>
          <h2>Your next trip, thoughtfully tracked.</h2>
          <p>Start a trip to tag its expenses, keep normal categories, and see the total alongside your regular spending.</p>
          <button className="button button-dark" onClick={() => openForm()}><Plus size={16} /> Start a trip</button>
        </div>
      )}

      {completedTrips.length > 0 && (
        <section className="trip-history">
          <div className="trip-section-heading"><div><h2>Trip history</h2><p>Completed trips stay here and can be reopened.</p></div></div>
          <div className="trip-history-grid">
            {completedTrips.map((trip) => (
              <TripCard
                key={trip.id}
                trip={trip}
                active={false}
                busy={busy}
                ending={false}
                onEdit={() => openForm(trip)}
                onFinish={() => undefined}
                onCancelFinish={() => undefined}
                onConfirmFinish={() => undefined}
                onReopen={() => void runTripAction(() => onReopen(trip.id))}
                canReopen={!activeTrip}
              />
            ))}
          </div>
        </section>
      )}

      {formTrip !== undefined && (
        <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setFormTrip(undefined); }}>
          <section className="entry-modal trip-edit-modal" role="dialog" aria-modal="true" aria-labelledby="trip-form-heading">
            <div className="modal-header">
              <div><p className="eyebrow">A LITTLE GETAWAY, WELL TRACKED</p><h2 id="trip-form-heading">{formTrip ? "Edit trip" : "Start a trip"}<span className="title-period">.</span></h2><p>Your expenses still count toward your regular spending totals.</p></div>
              <button className="icon-button modal-close" onClick={() => setFormTrip(undefined)} disabled={busy} aria-label="Close dialog"><X size={19} /></button>
            </div>
            <form onSubmit={(event) => void submitTrip(event)}>
              <label className="form-label">Trip title<input autoFocus name="title" value={title} onChange={(event) => setTitle(event.target.value)} maxLength={80} placeholder="e.g. Weekend in Goa" required /></label>
              <label className="form-label">Budget <span className="optional-label">Optional</span><span className="amount-input"><span>₹</span><input name="budget" type="number" min="0.01" step="0.01" placeholder="No budget set" value={budget} onChange={(event) => setBudget(event.target.value)} /></span><small className="field-hint">We’ll show your progress, but won’t block spending.</small></label>
              <div className="modal-actions"><button type="button" className="button button-light" onClick={() => setFormTrip(undefined)} disabled={busy}>Cancel</button><button type="submit" className="button button-dark" disabled={busy}><Check size={16} />{busy ? "Saving…" : formTrip ? "Save trip" : "Start trip"}</button></div>
            </form>
          </section>
        </div>
      )}
    </section>
  );
}

function TripCard({
  trip, active, busy, ending, onEdit, onFinish, onCancelFinish, onConfirmFinish, onReopen, canReopen = false,
}: {
  trip: Trip;
  active: boolean;
  busy: boolean;
  ending: boolean;
  onEdit: () => void;
  onFinish: () => void;
  onCancelFinish: () => void;
  onConfirmFinish: () => void;
  onReopen?: () => void;
  canReopen?: boolean;
}) {
  const budgetPercent = trip.budget ? trip.net_spent / trip.budget * 100 : 0;
  return (
    <article className={`panel trip-card ${active ? "trip-card-active" : "trip-card-completed"}`}>
      <div className="trip-card-heading">
        <span className="trip-card-icon"><Map size={19} /></span>
        <div className="trip-card-title"><span className={`trip-status ${active ? "trip-status-active" : ""}`}>{active ? "IN PROGRESS" : "COMPLETED"}</span><h2>{trip.title}</h2><span className="trip-date"><CalendarDays size={13} /> {formatDate(trip.created_at.slice(0, 10))}{trip.completed_at ? ` – ${formatDate(trip.completed_at.slice(0, 10))}` : ""}</span></div>
        <div className="trip-card-actions">
          <button className="button button-light" onClick={onEdit} disabled={busy}><Pencil size={14} /> Edit</button>
          {active
            ? <button className="button button-dark" onClick={onFinish} disabled={busy}>Finish trip</button>
            : <button className="button button-light" onClick={onReopen} disabled={busy || !canReopen}><RotateCcw size={14} /> Reopen</button>}
        </div>
      </div>
      <div className="trip-stats">
        <div><span className="card-label">NET TRIP SPEND</span><strong>{formatMoney(trip.net_spent)}</strong><small>{formatMoney(trip.gross_spent)} spent · {formatMoney(trip.reimbursements)} repaid</small></div>
        <div><span className="card-label">{trip.budget ? "BUDGET" : "EXPENSES"}</span><strong>{trip.budget ? formatMoney(trip.budget) : trip.expenses.length}</strong><small>{trip.budget ? `${formatMoney(trip.budget_remaining ?? 0)} remaining` : `${trip.expenses.length} recorded ${trip.expenses.length === 1 ? "expense" : "expenses"}`}</small></div>
      </div>
      {trip.budget != null && <div className="trip-budget"><div className="trip-budget-track"><span className={budgetPercent > 100 ? "over-budget" : ""} style={{ width: `${Math.min(100, budgetPercent)}%` }} /></div><small>{budgetPercent > 100 ? `${formatMoney(trip.net_spent - trip.budget)} over budget` : `${Math.round(budgetPercent)}% of budget used`}</small></div>}
      {trip.categories.length > 0 && <div className="trip-categories">{trip.categories.map((item) => <span key={item.category}>{item.category}<strong>{formatMoney(item.amount)}</strong></span>)}</div>}
      {trip.expenses.length > 0 ? (
        <div className="trip-expenses">
          <h3>Trip expenses</h3>
          {trip.expenses.map((expense) => (
            <div className="trip-expense-row" key={expense.id}>
              <span className="trip-expense-mark"><Wallet size={15} /></span>
              <span className="trip-expense-copy"><strong>{expense.note || expense.category}</strong><small>{expense.category} · {formatDate(expense.date)}</small></span>
              <span className="trip-expense-amount">{formatMoney(expense.amount)}{expense.reimbursed > 0 && <small>{formatMoney(expense.reimbursed)} repaid</small>}</span>
            </div>
          ))}
        </div>
      ) : <p className="trip-no-expenses">No trip expenses yet. New expenses will be added here by default.</p>}
      {ending && <div className="trip-finish-confirm" role="alertdialog" aria-label="Finish this trip">
        <span>Finish {trip.title}? Its records will stay in trip history.</span>
        <div><button className="button button-light" onClick={onCancelFinish} disabled={busy}>Keep going</button><button className="button button-dark" onClick={onConfirmFinish} disabled={busy}>{busy ? "Saving…" : "Finish trip"}</button></div>
      </div>}
    </article>
  );
}
