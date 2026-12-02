import { z } from "zod";
import { isKenya } from "./shipping";
import { PRODUCTS, type ShopProduct } from "./products";
export { PRODUCTS } from "./products";

export const cartSchema = z.array(z.object({ id: z.string().regex(/^[a-zA-Z0-9_-]{1,100}$/), quantity: z.number().int().min(1).max(20) })).min(1).max(100)
  .refine((items) => new Set(items.map((item) => item.id)).size === items.length, "Duplicate cart items");
export type CartItem = z.infer<typeof cartSchema>[number];
export const addressSchema = z.object({
  full_name: z.string().trim().min(2).max(120),
  phone: z.string().trim().min(9).max(20),
  country: z.string().trim().min(2).max(80),
  county: z.string().trim().min(2).max(80).optional(),
  city: z.string().trim().min(2).max(80),
  address: z.string().trim().min(5).max(300),
  postal_code: z.string().trim().max(30),
}).refine((address) => !isKenya(address.country) || Boolean(address.county), { message: "Select your delivery county.", path: ["county"] });
export const checkoutSchema = z.object({ items: cartSchema, shipping: addressSchema.optional(), request_key: z.string().uuid() });

export function priceCart(input: unknown, catalog: readonly (ShopProduct & { stock_status?: string })[] = PRODUCTS) {
  const items = cartSchema.parse(input).map((item) => {
    const product = catalog.find((p) => p.id === item.id);
    if (!product || product.stock_status === "out_of_stock") throw new Error("Product unavailable. Please refresh your cart.");
    z.number().int().positive().max(10000000).parse(product.price);
    return { ...item, name: product.name, unit_price_kes: product.price, physical: product.physical, quantity_description: product.quantity_description, unit_weight_grams: product.unit_weight_grams };
  });
  return { items, subtotal: items.reduce((sum, item) => sum + item.unit_price_kes * item.quantity, 0), needsShipping: items.some((item) => item.physical) };
}

export function requireShopPaymentMode(mode: string | undefined): "production" | "sandbox" {
  if (mode !== "production" && mode !== "sandbox") throw new Error("M-Pesa is awaiting activation. Please contact CCAK before paying.");
  return mode;
}
export const kes = (amount: number) => `KES ${amount.toLocaleString("en-KE")}`;