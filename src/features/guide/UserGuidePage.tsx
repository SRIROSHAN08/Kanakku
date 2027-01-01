import { ArrowDownLeft, ArrowUpRight, Bot, HandCoins, Heart, Map, Pencil, ShieldCheck, Wallet } from "lucide-react";

const steps = [
  {
    number: "01", title: "Add what comes in",
    body: "Choose Add income and select Salary or Other income. Enter the actual date salary was credited; your current available balance and pay-cycle cards follow that date across calendar months. Charts remain calendar-month views. Other income does not reset the salary cycle.",
    icon: <ArrowDownLeft size={17} />,
  },
  {
    number: "02", title: "Track everyday spending",
    body: "Add an expense, choose a category such as Fuel, Gym, or Utilities, then enter the amount and date. Choose Friends paid when you covered a cost for one person; enter their name and track partial or full repayment from that expense in Transactions.",
    icon: <ArrowUpRight size={17} />,
  },
  {
    number: "03", title: "Split a shared bill",
    body: "For an anonymous group split, enter the total bill and everyone in the group, including yourself. For ₹1,000 split among 4, each of the 3 other members owes about ₹250.",
    icon: <Heart size={17} />,
  },
  {
    number: "04", title: "Record each member’s share",
    body: "Paid adds the member’s share back to your available balance. I covered it closes that share without adding income—your original bill remains your expense. Both statuses stay visible on the split.",
    icon: <Wallet size={17} />,
  },
  {
    number: "05", title: "Edit, delete, undo",
    body: "Use Edit or Delete on a transaction. The brief confirmation bar offers Undo for your latest change. For accuracy, a shared bill with member settlements must have those settlements undone first.",
    icon: <Pencil size={17} />,
  },
  {
    number: "06", title: "Track money you borrow",
    body: "Use Borrowed money to record who lent you money and how much came in. This is not counted as earned income. Record partial or full repayments there; each repayment reduces your available balance and the amount you still owe.",
    icon: <HandCoins size={17} />,
  },
  {
    number: "07", title: "Track a trip",
    body: "Start a trip with a title and optional budget. New expenses and shared bills are added to it by default; uncheck the trip option for unrelated spending. Trip costs still count in your normal balance. Finish a trip to archive it, or reopen it later.",
    icon: <Map size={17} />,
  },
  {
    number: "08", title: "Ask your analyzer",
    body: "Ask about monthly spending, categories, pending shared amounts, or spending since your last salary. Salary-cycle trends use each recorded salary date and compare daily spending pace with the previous cycle. Configure an OpenAI-compatible provider in the server .env to enable external AI; otherwise, the local analyzer is used.",
    icon: <Bot size={17} />,
  },
];

export default function UserGuidePage({ isAdmin }: { isAdmin: boolean }) {
  return (
    <section className="subpage guide-page">
      <div className="page-heading-row">
        <div><p className="eyebrow">YOUR KANAKKU COMPANION</p><h1>A guide to your money<span className="title-period">.</span></h1><p className="page-subtitle">A few simple steps to make the most of your personal finance space.</p></div>
      </div>
      <div className="guide-grid">
        {steps.map((step) => (
          <article className="panel guide-card" key={step.number}>
            <div className="guide-card-top"><span className="guide-step">{step.number}</span><span className="guide-icon">{step.icon}</span></div>
            <h2>{step.title}</h2><p>{step.body}</p>
          </article>
        ))}
        <article className="guide-security">
          <span><ShieldCheck size={18} /></span>
          <div><strong>Your information belongs to you</strong><p>Your finance records are private to your account. The admin dashboard shows usage counts and estimated AI costs, not your transaction notes or analyzer conversations.{isAdmin ? " Admin tools are available in the Admin dashboard." : ""}</p></div>
        </article>
      </div>
    </section>
  );
}
