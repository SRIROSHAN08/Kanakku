export type User = {
  id: number;
  email: string;
  role: "admin" | "user";
  created_at?: string;
};

export type Entry = {
  id: number;
  type: "income" | "expense" | "reimbursement";
  amount: number;
  category: string;
  note: string;
  date: string;
  friend_name: string | null;
  related_id: number | null;
  trip_id?: number | null;
  repaid: number;
  outstanding: number;
  is_shared_expense?: boolean;
  shared_expense_id?: number | null;
  member_count?: number | null;
};

export type Dashboard = {
  month: string;
  salary_cycle: {
    salary_date: string;
    income: number;
    gross_expenses: number;
    expenses: number;
    reimbursements: number;
    borrowed: number;
    remaining: number;
  } | null;
  income: number;
  gross_expenses: number;
  reimbursements: number;
  expenses: number;
  remaining: number;
  friends_owe: number;
  open_loans: number;
  borrowed: number;
  loan_repayments: number;
  borrowed_outstanding: number;
  categories: { category: string; amount: number }[];
  daily: { day: string; amount: number }[];
  recent: Entry[];
};

export type Loan = Entry;
export type Trip = {
  id: number;
  title: string;
  budget: number | null;
  status: "active" | "completed";
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  gross_spent: number;
  reimbursements: number;
  net_spent: number;
  budget_remaining: number | null;
  categories: { category: string; amount: number }[];
  expenses: {
    id: number;
    amount: number;
    reimbursed: number;
    net_amount: number;
    category: string;
    note: string;
    date: string;
  }[];
};
export type Announcement = {
  id: string;
  title: string;
  published_at: string;
  features: string[];
  seen: boolean;
};
export type FinanceView = "overview" | "transactions" | "shared" | "borrowed" | "trips" | "analyzer" | "guide";
export type ModalState =
  | { kind: "income" | "expense" | "borrow" }
  | { kind: "repayment"; loan: Loan }
  | { kind: "loan-repayment"; loan: Loan }
  | { kind: "edit"; entry: Entry }
  | { kind: "shared-expense" }
  | { kind: "delete"; entry: Entry }
  | null;
export type ChatMessage = { role: "assistant" | "user"; text: string };

export type HistoryState = { can_undo: boolean; can_redo: boolean };
export type SharedMember = {
  id: number;
  member_number: number;
  share_amount: number;
  status: "pending" | "paid" | "covered";
};
export type SharedExpense = {
  id: number;
  entry_id: number;
  total_amount: number;
  member_count: number;
  category: string;
  note: string;
  date: string;
  outstanding: number;
  repaid: number;
  collected: number;
  covered: number;
  members: SharedMember[];
};
