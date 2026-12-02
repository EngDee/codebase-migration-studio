import { queryOptions } from "@tanstack/react-query";
import { getShopCatalog } from "./shop.functions";
import type { SaleProduct } from "./products";

export const saleCatalogQuery = queryOptions({
  queryKey: ["shop", "sale-catalog"],
  staleTime: 0,
  queryFn: async () => {
    try { return { products: await getShopCatalog(), unavailable: false }; }
    catch { return { products: [] as SaleProduct[], unavailable: true }; }
  },
});