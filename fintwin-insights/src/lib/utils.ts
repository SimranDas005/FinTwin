import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function formatCategoryLabel(category: string) {
  const normalized = String(category || '').trim();
  if (!normalized) return 'Miscellaneous';
  const special: Record<string, string> = {
    FOOD: 'Food & Dining',
    FOOD_DINING: 'Food & Dining',
    GROCERIES: 'Groceries',
    SHOPPING: 'Shopping',
    TRANSPORT: 'Transport',
    RENT: 'Rent',
    UTILITIES: 'Utilities',
    HEALTHCARE: 'Healthcare',
    ENTERTAINMENT: 'Entertainment',
    EDUCATION: 'Education',
    SUBSCRIPTIONS: 'Subscriptions',
    FITNESS: 'Fitness',
    INCOME: 'Income',
    TRANSFERS: 'Transfers',
    MISCELLANEOUS: 'Miscellaneous',
  };
  if (special[normalized]) return special[normalized];
  return normalized
    .toLowerCase()
    .split(/[_\s]+/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ');
}

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
