ALTER POLICY website_media_read ON storage.objects USING (
  bucket_id = 'website-media' AND EXISTS (
    SELECT 1 FROM (
      SELECT details,is_active,starts_at,expires_at FROM public.leadership_profiles
      UNION ALL SELECT details,is_active,starts_at,expires_at FROM public.site_programs
      UNION ALL SELECT details,is_active,starts_at,expires_at FROM public.shop_products
      UNION ALL SELECT details,is_active,starts_at,expires_at FROM public.site_gallery
      UNION ALL SELECT details,is_active,starts_at,expires_at FROM public.site_settings
    ) published WHERE published.details->>'image_path'=objects.name AND published.is_active
      AND (published.starts_at IS NULL OR published.starts_at <= now())
      AND (published.expires_at IS NULL OR published.expires_at > now())
  )
);