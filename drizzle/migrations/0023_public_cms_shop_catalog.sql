CREATE OR REPLACE FUNCTION public.public_shop_catalog()
RETURNS SETOF public.shop_products
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
AS $$
  SELECT p.* FROM public.shop_products p WHERE p.is_active AND (p.starts_at IS NULL OR p.starts_at <= now()) AND (p.expires_at IS NULL OR p.expires_at > now())
  UNION ALL
  SELECT b.id,b.title,b.details,true,b.display_order,NULL::timestamptz,NULL::timestamptz,NULL::timestamptz,NULL::timestamptz FROM (VALUES
  ('nyeri-aa','Nyeri AA whole bean, 250g','{"tag":"Nyeri AA","price_kes":950,"is_physical":true,"quantity_description":"1 coffee pack · 250 g","unit_weight_grams":250,"image_url":"","stock_status":"in_stock"}'::jsonb,0),
  ('kirinyaga-pb','Kirinyaga peaberry, ground, 250g','{"tag":"Kirinyaga PB","price_kes":1050,"is_physical":true,"quantity_description":"1 coffee pack · 250 g","unit_weight_grams":250,"image_url":"","stock_status":"in_stock"}'::jsonb,1),
  ('ccak-tote','CCAK founding-member tote','{"tag":"Merchandise","price_kes":650,"is_physical":true,"quantity_description":"1 tote bag · 100 g","unit_weight_grams":100,"image_url":"","stock_status":"in_stock"}'::jsonb,2),
  ('export-course','Export readiness course access','{"tag":"Academy","price_kes":2500,"is_physical":false,"quantity_description":"1 digital course access","unit_weight_grams":null,"image_url":"","stock_status":"in_stock"}'::jsonb,3)
  ) AS b(id,title,details,display_order) WHERE NOT EXISTS (SELECT 1 FROM public.shop_products p WHERE p.id=b.id);
$$;
REVOKE ALL ON FUNCTION public.public_shop_catalog() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.public_shop_catalog() TO anon, authenticated, service_role;