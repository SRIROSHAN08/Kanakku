import { HandCoins, Plus, Wallet } from "lucide-react";
import { formatDate, formatMoney } from "../../shared/format";
import { Entry } from "../../shared/types";

type Props = {
  borrowings: Entry[];
  payingId: number | null;
  onBorrow: () => void;
  onRepay: (loan: Entry) => void;
  onMarkPaid: (loan: Entry) => void;
};

export default function BorrowedMoneyPage({
  borrowings, payingId, onBorrow, onRepay, onMarkPaid,
}: Props) {
  const outstanding = borrowings.reduce((total, borrowing) => total + borrowing.outstanding, 0);
  const openCount = borrowings.filter((borrowing) => borrowing.outstanding > 0).length;

  return (
    <section className="subpage borrowed-page">
      <div className="page-heading-row friends-heading">
        <div>
          <p className="eyebrow">KEEP YOUR PAYBACKS IN VIEW</p>
          <h1>Borrowed money<span className="title-period">.</span></h1>
          <p className="page-subtitle">Track what came in and what you still need to return.</p>
        </div>
        <button className="button button-dark" onClick={onBorrow}><Plus size={16} /> Record borrowed money</button>
      </div>
      <div className="friends-summary">
        <div className="friends-summary-icon"><HandCoins size={20} /></div>
        <div>
          <span className="card-label">STILL TO RETURN</span>
          <strong>{formatMoney(outstanding)}</strong>
          <span className="friends-summary-note">{openCount} open {openCount === 1 ? "borrowing" : "borrowings"}</span>
        </div>
        <div className="friends-summary-art">₹</div>
      </div>
      <div className="friends-list-heading">
        <div><h2>Your borrowings</h2><p>Partial repayments reduce the balance; settled records stay visible.</p></div>
      </div>
      {borrowings.length ? (
        <div className="loan-list">
          {borrowings.map((borrowing) => (
            <article className="loan-card" key={borrowing.id}>
              <span className="loan-person-avatar">{(borrowing.friend_name || "?").slice(0, 1).toUpperCase()}</span>
              <div className="loan-details">
                <strong>{borrowing.friend_name}</strong>
                <span>{borrowing.note || "Borrowed money"} <span className="loan-date">· {formatDate(borrowing.date)}</span></span>
                <small>Borrowed {formatMoney(borrowing.amount)} · returned {formatMoney(borrowing.repaid)}</small>
                <div className="loan-progress"><span style={{ width: `${borrowing.amount ? Math.min(100, borrowing.repaid / borrowing.amount * 100) : 0}%` }} /></div>
              </div>
              <div className="loan-right"><strong className="loan-outstanding">{formatMoney(borrowing.outstanding)}</strong><span className="loan-remaining-label">{borrowing.outstanding > 0 ? "to return" : "fully returned"}</span></div>
              {borrowing.outstanding > 0 && (
                <div className="loan-actions">
                  <button className="button button-light repay-button" onClick={() => onRepay(borrowing)}>Partial</button>
                  <button className="button button-dark repay-button" onClick={() => onMarkPaid(borrowing)} disabled={payingId === borrowing.id}>
                    {payingId === borrowing.id ? "Saving…" : "Paid"}
                  </button>
                </div>
              )}
            </article>
          ))}
        </div>
      ) : (
        <div className="panel friends-empty">
          <div className="friends-empty-art"><Wallet size={24} /></div>
          <h2>No borrowings recorded</h2>
          <p>When you receive money that you need to return, record it here to keep your balance accurate.</p>
          <button className="button button-dark" onClick={onBorrow}><Plus size={16} /> Record borrowed money</button>
        </div>
      )}
    </section>
  );
}
