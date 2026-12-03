import { Heart, Plus, ReceiptText, Users } from "lucide-react";
import { formatDate, formatMoney } from "../../shared/format";
import { SharedExpense } from "../../shared/types";

type Props = {
  splits: SharedExpense[];
  loading: boolean;
  settlingMemberId: number | null;
  onCreate: () => void;
  onSettleMember: (split: SharedExpense, memberId: number, status: "paid" | "covered") => void;
};

export default function SharedExpensesPage({
  splits, loading, settlingMemberId, onCreate, onSettleMember,
}: Props) {
  const totalOutstanding = splits.reduce((total, split) => total + split.outstanding, 0);
  const membersOutstanding = splits.reduce(
    (total, split) => total + split.members.filter((member) => member.status === "pending").length,
    0,
  );
  return (
    <section className="subpage shared-page">
      <div className="page-heading-row friends-heading">
        <div>
          <p className="eyebrow">KEEP A TAB, NOT A SCORE</p>
          <h1>Shared expenses<span className="title-period">.</span></h1>
          <p className="page-subtitle">Split a bill evenly and keep each member’s share in view.</p>
        </div>
        <button className="button button-dark" onClick={onCreate}><Plus size={16} /> Add a shared expense</button>
      </div>
      <div className="friends-summary">
        <div className="friends-summary-icon"><Heart size={20} /></div>
        <div>
          <span className="card-label">STILL TO COLLECT</span>
          <strong>{loading ? "—" : formatMoney(totalOutstanding)}</strong>
          <span className="friends-summary-note">{membersOutstanding} member {membersOutstanding === 1 ? "share" : "shares"} waiting</span>
        </div>
        <div className="friends-summary-art">♡</div>
      </div>
      <div className="friends-list-heading">
        <div><h2>Recent splits</h2><p>Paid and covered shares stay here so the split details don’t disappear.</p></div>
      </div>
      {splits.length ? (
        <div className="shared-split-list">
          {splits.map((split) => (
            <article className="shared-split-card" key={split.id}>
              <div className="shared-split-top">
                <span className="shared-split-icon"><ReceiptText size={17} /></span>
                <div className="shared-split-title"><strong>{split.note || split.category}</strong><span>{split.category} · {formatDate(split.date)}</span></div>
                <div className="shared-total"><strong>{formatMoney(split.total_amount)}</strong><span>{split.member_count} people · {formatMoney(split.total_amount / split.member_count)} per share*</span></div>
              </div>
              <div className="shared-members">
                {split.members.map((member) => (
                  <div className={`shared-member ${member.status}`} key={member.id}>
                    <span className="member-avatar"><Users size={14} /></span>
                    <span className="member-name">Member {member.member_number}</span>
                    <strong className="member-share">{formatMoney(member.share_amount)}</strong>
                    {member.status === "pending" ? (
                      <div className="member-actions">
                        <button className="button button-light member-action" onClick={() => onSettleMember(split, member.id, "covered")} disabled={settlingMemberId === member.id}>I covered it</button>
                        <button className="button button-dark member-action" onClick={() => onSettleMember(split, member.id, "paid")} disabled={settlingMemberId === member.id}>
                          {settlingMemberId === member.id ? "Saving…" : "Paid"}
                        </button>
                      </div>
                    ) : (
                      <span className={`member-status ${member.status}`}>
                        {member.status === "paid" ? "Paid" : "Covered by you"}
                      </span>
                    )}
                  </div>
                ))}
                <div className="shared-member your-share">
                  <span className="member-avatar">You</span>
                  <span className="member-name">Your share</span>
                  <strong className="member-share">{formatMoney(split.total_amount - split.members.reduce((total, member) => total + member.share_amount, 0))}</strong>
                  <span className="member-status">Included in expense</span>
                </div>
              </div>
              <div className="split-summary-foot">
                <span>{formatMoney(split.repaid)} returned to you</span>
                <span>{formatMoney(split.outstanding)} still to collect</span>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <div className="panel friends-empty">
          <div className="friends-empty-art"><Users size={24} /></div>
          <h2>{loading ? "Loading your shared expenses…" : "Your first split starts here"}</h2>
          <p>Enter the total bill and group size. We’ll divide it evenly and track each anonymous member’s share.</p>
          {!loading && <button className="button button-dark" onClick={onCreate}><Plus size={16} /> Create a split</button>}
        </div>
      )}
      <p className="split-footnote">* Each member share is rounded to the nearest paise; any remainder stays in your share.</p>
    </section>
  );
}
