import { Bell, Check, Clock3, X } from "lucide-react";
import { Announcement } from "../../shared/types";
import { formatDate } from "../../shared/format";

type Props = {
  announcements: Announcement[];
  onClose: () => void;
  onMarkSeen: () => void;
  saving: boolean;
};

export default function WhatsNewModal({ announcements, onClose, onMarkSeen, saving }: Props) {
  return (
    <div className="modal-backdrop whats-new-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !saving) onClose(); }}>
      <section className="entry-modal whats-new-modal" role="dialog" aria-modal="true" aria-labelledby="whats-new-heading">
        <div className="modal-header">
          <div>
            <p className="eyebrow">A FEW GOOD UPDATES</p>
            <h2 id="whats-new-heading">What’s new<span className="title-period">.</span></h2>
            <p>Fresh improvements to make your money space more useful.</p>
          </div>
          <button className="icon-button modal-close" onClick={onClose} disabled={saving} aria-label="Close updates"><X size={19} /></button>
        </div>
        <div className="whats-new-list">
          {announcements.map((announcement) => (
            <article className={`whats-new-release ${announcement.seen ? "" : "is-unread"}`} key={announcement.id}>
              <div className="whats-new-release-heading">
                <span className="whats-new-icon"><Bell size={16} /></span>
                <div><h3>{announcement.title}</h3><span><Clock3 size={12} /> {formatDate(announcement.published_at)}</span></div>
                {!announcement.seen && <span className="whats-new-new-label">NEW</span>}
              </div>
              <ul>{announcement.features.map((feature) => <li key={feature}>{feature}</li>)}</ul>
            </article>
          ))}
          {!announcements.length && <p className="whats-new-empty">No updates have been published yet.</p>}
        </div>
        <div className="modal-actions">
          <button type="button" className="button button-light" onClick={onClose} disabled={saving}>Later</button>
          <button type="button" className="button button-dark" onClick={onMarkSeen} disabled={saving || !announcements.some((item) => !item.seen)}>
            <Check size={16} />{saving ? "Saving…" : "Got it"}
          </button>
        </div>
      </section>
    </div>
  );
}
