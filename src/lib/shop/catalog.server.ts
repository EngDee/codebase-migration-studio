import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { z } from "zod";
import type { Database } from "@/integrations/supabase/types";
import type { SaleProduct } from "./products";

export function shopPublicClient(url: string | undefined, key: string | undefined) {
  if (!url || !key) throw new Error("The shop is temporarily unavailable.");
  return createClient<Database>(url, key, { auth: { persistSession: false, autoRefreshToken: false }, global: { fetch: (input, init) => {
    const headers = new Headers(init?.headers);
    if (key.startsWith("sb_") && headers.get("Authorization") === `Bearer ${key}`) headers.delete("Authorization");
    headers.set("apikey", key);
    return fetch(input, { ...init, headers });
  } } });
}

const fields = z.object({
  tag: z.string(), price_kes: z.number().int().positive().max(10000000), is_physical: z.boolean(),
  quantity_description: z.string().min(2), unit_weight_grams: z.number().finite().positive().nullable(),
  image_url: z.string().default(""), image_path: z.string().optional(),
  stock_status: z.enum(["in_stock", "low_stock", "out_of_stock"]).default("in_stock"),
});

/** The database omits inactive/expired overrides, including their original fallback product. */
export async function readSaleCatalog(client: SupabaseClient<Database>): Promise<SaleProduct[]> {
  const result = await client.rpc("public_shop_catalog");
  if (result.error || !result.data) throw new Error("The shop is temporarily unavailable. Please try again.");
  return Promise.all(result.data.sort((a, b) => a.display_order - b.display_order).map(async (row) => {
    const product = fields.parse(row.details);
    let image = product.image_url;
    if (product.image_path) {
      const signed = await client.storage.from("website-media").createSignedUrl(product.image_path, 3600);
      if (signed.data) {
        const url = new URL(signed.data.signedUrl);
        const browser = import.meta.env.VITE_SUPABASE_URL;
        image = browser ? `${browser.replace(/\/$/, "")}${url.pathname}${url.search}` : signed.data.signedUrl;
      }
    }
    return { id: row.id, name: row.title, tag: product.tag, price: product.price_kes, physical: product.is_physical,
      quantity_description: product.quantity_description, unit_weight_grams: product.unit_weight_grams,
      image_url: image, stock_status: product.stock_status };
  }));
}