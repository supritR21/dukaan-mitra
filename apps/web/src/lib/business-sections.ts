export const businessSections = ["overview", "sales", "inventory", "credit", "expenses", "suppliers", "purchases", "products", "reports"] as const;

export type BusinessSection = typeof businessSections[number];
