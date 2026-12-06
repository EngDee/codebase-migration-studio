WITH new_cohorts AS (
  INSERT INTO public.academy_cohorts (course_id, name, start_date, end_date, max_students, status)
  SELECT
    c.id,
    CASE c.slug
      WHEN 'central-highlands-agronomy' THEN 'Cohort 2026-B: Central Highlands Agronomy'
      WHEN 'export-readiness-cooperatives' THEN 'Cohort在巴黎 2026-A: Export Readiness'
      WHEN 'introduction-to-coffee-processing' THEN 'Cohort 2026-A: Quality Wet & Dry Milling'
    END,
    DATE '2026-12-14',
    CASE c.slug WHEN 'central-highlands-agronomy' THEN DATE '2027-01-25' ELSE DATE '2027-01-11' END,
    CASE c.slug WHEN 'central-highlands-agronomy' THEN 50 WHEN 'export-readiness-cooperatives' THEN 40 ELSE 60 END,
    'enrolling'
  FROM public.academy_courses c
  WHERE c.slug IN ('central-highlands-agronomy', 'export-readiness-cooperatives', 'introduction-to-coffee-processing')
    AND c.status = 'published'
    AND NOT EXISTS (SELECT 1 FROM public.academy_cohorts existing WHERE existing.course_id = c.id AND existing.status = 'enrolling')
  RETURNING id, course_id
)
INSERT INTO public.academy_lecturer_assignments (cohort_id, lecturer_id, role)
SELECT n.id, p.id, 'lead_instructor'
FROM new_cohorts n
JOIN public.profiles p ON lower(p.email) = 'muigaid.paypal@gmail.com' AND p.status = 'approved'
ON CONFLICT (cohort_id, lecturer_id) DO NOTHING;

WITH timetable(slug, session_number, title, starts_at, ends_at) AS (
  VALUES
    ('central-highlands-agronomy', 1, 'Soil & Shade Systems', '2026-12-19 09:00:00+03'::timestamptz, '2026-12-19 11:00:00+03'::timestamptz),
    ('central-highlands-agronomy', 2, 'Integrated Pest Management', '2026-12-26 09:00:00+03'::timestamptz, '2026-12-26 11:00:00+03'::timestamptz),
    ('central-highlands-agronomy', 3, 'Harvest & Post-Harvest', '2027-01-02 09:00:00+03'::timestamptz, '2027-01-02 11:00:00+03'::timestamptz),
    ('central-highlands-agronomy', 4, 'Climate-Resilient Practices', '2027-01-09 09:00:00+03'::timestamptz, '2027-01-09 11:00:00+03'::timestamptz),
    ('export-readiness-cooperatives', 1, 'Quality Systems', '2026-12-19 09:00:00+03'::timestamptz, '2026-12-19 11:00:00+03'::timestamptz),
    ('export-readiness-cooperatives', 2, 'Documentation & Lot Tracking', '2026-12-26 09:00:00+03'::timestamptz, '2026-12-26 11:00:00+03'::timestamptz),
    ('export-readiness-cooperatives', 3, 'Cupping & Buyer Relations', '2027-01-02 09:00:00+03'::timestamptz, '2027-01-02 11:00:00+03'::timestamptz),
    ('export-readiness-cooperatives', 4, 'Export Logistics', '2027-01-09 09:00:00+03'::timestamptz, '2027-01-09 11:00:00+03'::timestamptz),
    ('introduction-to-coffee-processing', 1, 'Washed Process Fundamentals', '2026-12-19 09:00:00+03'::timestamptz, '2026-12-19 11:00:00+03'::timestamptz),
    ('introduction-to-coffee-processing', 2, 'Natural & Honey Processing', '2026-12-26 09:00:00+03'::timestamptz, '2026-12-26 11:00:00+03'::timestamptz),
    ('introduction-to-coffee-processing', 3, 'Drying & Storage', '2027-01-02 09:00:00+03'::timestamptz, '2027-01-02 11:00:00+03'::timestamptz),
    ('introduction-to-coffee-processing', 4, 'Quality Grading', '2027-01-09 09:00:00+03'::timestamptz, '2027-01-09 11:00:00+03'::timestamptz)
)
INSERT INTO public.academy_sessions (cohort_id, title, session_number, scheduled_start, scheduled_end, meeting_url, rural_audio_stream_url, slides_manifest, status)
SELECT
  h.id,
  t.title,
  t.session_number,
  t.starts_at,
  t.ends_at,
  'https://meet.jit.si/ccak-academy-' || h.id::text,
  'https://coffeechampions.co.ke/academy/media/low-data-notice.opus',
  jsonb_build_array(
    jsonb_build_object('title', t.title || ': learning objectives', 'url', 'https://coffeechampions.co.ke/academy/slides/objectives.svg'),
    jsonb_build_object('title', t.title || ': field practice', 'url', 'https://coffeechampions.co.ke/academy/slides/practice.svg'),
    jsonb_build_object('title', t.title || ': review and discussion', 'url', 'https://coffeechampions.co.ke/academy/slides/discussion.svg')
  ),
  'scheduled'
FROM timetable t
JOIN public.academy_courses c ON c.slug = t.slug
JOIN public.academy_cohorts h ON h.course_id = c.id AND h.status = 'enrolling'
ON CONFLICT (cohort_id, session_number) DO NOTHING;