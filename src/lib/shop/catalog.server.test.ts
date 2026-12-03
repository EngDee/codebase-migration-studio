import { describe, expect, it, vi } from "vitest";
import type { SupabaseClient } from "@supabase/supabase-js";
import type { Database } from "@/integrations/supabase/types";
import { readSaleCatalog } from "./catalog.server";

describe("database-backed sale catalogue", () => {
  it("maps a CMS price and confirmed unit weight without substituting legacy products", async () => {
    const rpc = vi.fn().mockResolvedValue({ error: null, data: [{ id: "new-coffee", title: "New coffee", display_order: 0, details: { tag: "Coffee", price_kes: 1500, is_physical: true, quantity_description: "500 g pack", unit_weight_grams: 500, image_url: "", stock_status: "in_stock" } }] });
    const rows = await readSaleCatalog({ rpc } as unknown as SupabaseClient<Database>);
    expect(rpc).toHaveBeenCalledWith("public_shop_catalog");
    expect(rows).toEqual([expect.objectContaining({ id: "new-coffee", price: 1500, unit_weight_grams: 500 })]);
  });
  it("does not revive hidden products through an empty-catalogue fallback", async () => {
    const rows = await readSaleCatalog({ rpc: async () => ({ error: null, data: [] }) } as unknown as SupabaseClient<Database>);
    expect(rows).toEqual([]);
  });
  it("fails closed when trusted catalogue prices cannot be read", async () => {
    await expect(readSaleCatalog({ rpc: async () => ({ error: { message: "Offline" }, data: null }) } as unknown as SupabaseClient<Database>)).rejects.toThrow("temporarily unavailable");
  });
});