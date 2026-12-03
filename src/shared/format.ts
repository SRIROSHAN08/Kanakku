export const categories = [
  "Food & drink", "Transport", "Fuel", "Shopping", "Home", "Utilities", "Bills", "Health",
  "Gym", "Education", "Personal care", "Subscriptions", "Entertainment", "Travel",
  "Gifts & donations", "Other", "Friends paid",
];

export const today = new Date().toISOString().slice(0, 10);
export const currentMonth = today.slice(0, 7);

export const monthLabel = (month: string) =>
  new Date(`${month}-01T12:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" });

export const formatMoney = (amount: number) =>
  new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(amount);

export const formatDate = (value: string) =>
  new Date(`${value}T12:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
