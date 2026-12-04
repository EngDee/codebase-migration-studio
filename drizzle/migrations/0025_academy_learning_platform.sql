CREATE TABLE public.academy_courses (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), slug text UNIQUE NOT NULL, title text NOT NULL, summary text NOT NULL, description text NOT NULL, modules jsonb NOT NULL DEFAULT '[]', price_kes integer NOT NULL DEFAULT 0 CHECK(price_kes>=0), level text NOT NULL DEFAULT 'all_levels' CHECK(level IN ('beginner','intermediate','advanced','all_levels')), duration_weeks integer NOT NULL DEFAULT 4 CHECK(duration_weeks>0), thumbnail_url text, status text NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published','archived')), created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT ON public.academy_courses TO anon,authenticated; GRANT ALL ON public.academy_courses TO service_role;
ALTER TABLE public.academy_courses ENABLE ROW LEVEL SECURITY;
CREATE TABLE public.academy_cohorts (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), course_id uuid NOT NULL REFERENCES public.academy_courses(id), name text NOT NULL, start_date date NOT NULL, end_date date NOT NULL, max_students integer NOT NULL DEFAULT 50 CHECK(max_students>0), status text NOT NULL DEFAULT 'enrolling' CHECK(status IN ('enrolling','in_progress','completed')), created_at timestamptz NOT NULL DEFAULT now(), CHECK(end_date>=start_date)
);
GRANT SELECT ON public.academy_cohorts TO anon,authenticated; GRANT ALL ON public.academy_cohorts TO service_role;
ALTER TABLE public.academy_cohorts ENABLE ROW LEVEL SECURITY;
CREATE INDEX ON public.academy_cohorts(course_id);
CREATE TABLE public.academy_lecturer_assignments (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), cohort_id uuid NOT NULL REFERENCES public.academy_cohorts(id), lecturer_id uuid NOT NULL REFERENCES public.profiles(id), role text NOT NULL DEFAULT 'lead_instructor' CHECK(role IN ('lead_instructor','assistant','guest_expert')), assigned_at timestamptz NOT NULL DEFAULT now(), UNIQUE(cohort_id,lecturer_id)
);
GRANT SELECT ON public.academy_lecturer_assignments TO authenticated; GRANT ALL ON public.academy_lecturer_assignments TO service_role;
ALTER TABLE public.academy_lecturer_assignments ENABLE ROW LEVEL SECURITY;
CREATE INDEX ON public.academy_lecturer_assignments(lecturer_id,cohort_id);
CREATE TABLE public.academy_enrollments (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), cohort_id uuid NOT NULL REFERENCES public.academy_cohorts(id), student_id uuid NOT NULL REFERENCES public.profiles(id), amount_kes integer NOT NULL CHECK(amount_kes>=0), payment_status text NOT NULL DEFAULT 'pending' CHECK(payment_status IN ('pending','paid','exempt','failed')), payment_method text CHECK(payment_method IN ('mpesa','crypto','sponsored','free')), payment_ref text, payment_environment text NOT NULL DEFAULT 'unknown' CHECK(payment_environment IN ('unknown','production','sandbox')), checkout_request_id text UNIQUE, merchant_request_id text, phone text, verification_checked_at timestamptz, payment_started_at timestamptz, attendance_rate numeric(5,2) NOT NULL DEFAULT 0 CHECK(attendance_rate BETWEEN 0 AND 100), status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','graduated','dropped')), enrolled_at timestamptz NOT NULL DEFAULT now(), UNIQUE(cohort_id,student_id)
);
GRANT SELECT ON public.academy_enrollments TO authenticated; GRANT ALL ON public.academy_enrollments TO service_role;
ALTER TABLE public.academy_enrollments ENABLE ROW LEVEL SECURITY;
CREATE INDEX ON public.academy_enrollments(student_id,enrolled_at DESC);
CREATE TABLE public.academy_sessions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), cohort_id uuid NOT NULL REFERENCES public.academy_cohorts(id), title text NOT NULL, session_number integer NOT NULL CHECK(session_number>0), scheduled_start timestamptz NOT NULL, scheduled_end timestamptz NOT NULL, meeting_url text, rural_audio_stream_url text, slides_manifest jsonb NOT NULL DEFAULT '[]', recording_url text, status text NOT NULL DEFAULT 'scheduled' CHECK(status IN ('scheduled','live','completed','cancelled')), CHECK(scheduled_end>scheduled_start), UNIQUE(cohort_id,session_number)
);
GRANT SELECT ON public.academy_sessions TO authenticated; GRANT ALL ON public.academy_sessions TO service_role;
ALTER TABLE public.academy_sessions ENABLE ROW LEVEL SECURITY;
CREATE INDEX ON public.academy_sessions(cohort_id,scheduled_start);
CREATE TABLE public.academy_session_attendance (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), session_id uuid NOT NULL REFERENCES public.academy_sessions(id), student_id uuid NOT NULL REFERENCES public.profiles(id), heartbeat_count integer NOT NULL DEFAULT 0, total_active_seconds integer NOT NULL DEFAULT 0, rural_mode_used boolean NOT NULL DEFAULT false, first_ping_at timestamptz NOT NULL DEFAULT now(), last_ping_at timestamptz NOT NULL DEFAULT now(), excused boolean NOT NULL DEFAULT false, excuse_reason text, evaluation jsonb, UNIQUE(session_id,student_id)
);
GRANT SELECT ON public.academy_session_attendance TO authenticated; GRANT ALL ON public.academy_session_attendance TO service_role;
ALTER TABLE public.academy_session_attendance ENABLE ROW LEVEL SECURITY;
CREATE INDEX ON public.academy_session_attendance(student_id);
CREATE TABLE public.academy_certificates (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), enrollment_id uuid NOT NULL UNIQUE REFERENCES public.academy_enrollments(id), certificate_number text UNIQUE NOT NULL, student_id uuid NOT NULL REFERENCES public.profiles(id), course_id uuid NOT NULL REFERENCES public.academy_courses(id), student_name text NOT NULL, course_title text NOT NULL, issue_date date NOT NULL DEFAULT current_date, final_attendance_rate numeric(5,2) NOT NULL CHECK(final_attendance_rate>=80), signature_hash text NOT NULL, verification_url text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT ON public.academy_certificates TO authenticated; GRANT ALL ON public.academy_certificates TO service_role;
ALTER TABLE public.academy_certificates ENABLE ROW LEVEL SECURITY;
CREATE INDEX ON public.academy_certificates(student_id,created_at DESC); CREATE INDEX ON public.academy_certificates(course_id);
CREATE FUNCTION public.academy_is_lecturer(p_cohort uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$ SELECT EXISTS(SELECT 1 FROM academy_lecturer_assignments WHERE cohort_id=p_cohort AND lecturer_id=auth.uid()) $$;
CREATE FUNCTION public.academy_has_access(p_cohort uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$ SELECT EXISTS(SELECT 1 FROM academy_enrollments WHERE cohort_id=p_cohort AND student_id=auth.uid() AND status IN ('active','graduated') AND (payment_status='exempt' OR (payment_status='paid' AND payment_environment='production' AND verification_checked_at IS NOT NULL))) $$;
REVOKE ALL ON FUNCTION public.academy_is_lecturer(uuid), public.academy_has_access(uuid) FROM PUBLIC,anon; GRANT EXECUTE ON FUNCTION public.academy_is_lecturer(uuid), public.academy_has_access(uuid) TO authenticated,service_role;
CREATE POLICY courses_public ON public.academy_courses FOR SELECT TO anon USING(status='published');
CREATE POLICY courses_authenticated ON public.academy_courses FOR SELECT TO authenticated USING(status='published' OR (SELECT public.is_national_admin()) OR id IN (SELECT course_id FROM public.academy_cohorts WHERE public.academy_has_access(id) OR public.academy_is_lecturer(id)));
CREATE POLICY cohorts_public ON public.academy_cohorts FOR SELECT TO anon USING(EXISTS(SELECT 1 FROM public.academy_courses WHERE id=course_id AND status='published'));
CREATE POLICY cohorts_authenticated ON public.academy_cohorts FOR SELECT TO authenticated USING((SELECT public.is_national_admin()) OR public.academy_has_access(id) OR public.academy_is_lecturer(id) OR EXISTS(SELECT 1 FROM public.academy_courses WHERE id=course_id AND status='published'));
CREATE POLICY assignments_read ON public.academy_lecturer_assignments FOR SELECT TO authenticated USING(lecturer_id=(SELECT auth.uid()) OR (SELECT public.is_national_admin()) OR public.academy_has_access(cohort_id));
CREATE POLICY enrollments_read ON public.academy_enrollments FOR SELECT TO authenticated USING(student_id=(SELECT auth.uid()) OR (SELECT public.is_national_admin()) OR public.academy_is_lecturer(cohort_id));
CREATE POLICY sessions_read ON public.academy_sessions FOR SELECT TO authenticated USING((SELECT public.is_national_admin()) OR public.academy_is_lecturer(cohort_id) OR (public.academy_has_access(cohort_id) AND (status='completed' OR now() BETWEEN scheduled_start-interval '15 minutes' AND scheduled_end+interval '30 minutes')));
CREATE POLICY attendance_read ON public.academy_session_attendance FOR SELECT TO authenticated USING(student_id=(SELECT auth.uid()) OR (SELECT public.is_national_admin()) OR EXISTS(SELECT 1 FROM public.academy_sessions s WHERE s.id=session_id AND public.academy_is_lecturer(s.cohort_id)));
CREATE POLICY certificates_read ON public.academy_certificates FOR SELECT TO authenticated USING(student_id=(SELECT auth.uid()) OR (SELECT public.is_national_admin()));
CREATE FUNCTION public.academy_enroll(p_cohort uuid) RETURNS public.academy_enrollments LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE c academy_cohorts; course academy_courses; e academy_enrollments; BEGIN
 IF auth.uid() IS NULL THEN RAISE EXCEPTION 'Sign in to enrol'; END IF;
 SELECT * INTO c FROM academy_cohorts WHERE id=p_cohort FOR UPDATE; SELECT * INTO course FROM academy_courses WHERE id=c.course_id;
 IF c.id IS NULL OR course.status<>'published' OR c.status<>'enrolling' OR c.end_date<current_date THEN RAISE EXCEPTION 'This cohort is not accepting enrolments'; END IF;
 SELECT * INTO e FROM academy_enrollments WHERE cohort_id=p_cohort AND student_id=auth.uid(); IF e.id IS NOT NULL THEN RETURN e; END IF;
 IF (SELECT count(*) FROM academy_enrollments WHERE cohort_id=p_cohort AND status<>'dropped')>=c.max_students THEN RAISE EXCEPTION 'This cohort is full'; END IF;
 INSERT INTO academy_enrollments(cohort_id,student_id,amount_kes,payment_status,payment_method) VALUES(p_cohort,auth.uid(),course.price_kes,CASE WHEN course.price_kes=0 THEN 'exempt' ELSE 'pending' END,CASE WHEN course.price_kes=0 THEN 'free' ELSE NULL END) RETURNING * INTO e; RETURN e;
END $$;
CREATE FUNCTION public.academy_heartbeat(p_session uuid,p_rural boolean) RETURNS public.academy_session_attendance LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE s academy_sessions; a academy_session_attendance; seconds integer; BEGIN
 SELECT * INTO s FROM academy_sessions WHERE id=p_session;
 IF NOT public.academy_has_access(s.cohort_id) OR s.status<>'live' OR now()<s.scheduled_start OR now()>s.scheduled_end THEN RAISE EXCEPTION 'Attendance is available only during an authorised live class'; END IF;
 INSERT INTO academy_session_attendance(session_id,student_id,heartbeat_count,rural_mode_used) VALUES(p_session,auth.uid(),1,p_rural) ON CONFLICT(session_id,student_id) DO NOTHING;
 SELECT * INTO a FROM academy_session_attendance WHERE session_id=p_session AND student_id=auth.uid() FOR UPDATE;
 seconds:=extract(epoch FROM now()-a.last_ping_at)::integer;
 IF seconds>=55 THEN UPDATE academy_session_attendance SET heartbeat_count=heartbeat_count+1,total_active_seconds=total_active_seconds+CASE WHEN seconds<=90 THEN least(60,seconds) ELSE 0 END,last_ping_at=now(),rural_mode_used=rural_mode_used OR p_rural WHERE id=a.id RETURNING * INTO a; END IF;
 RETURN a;
END $$;
CREATE FUNCTION public.academy_attendance_rate(p_enrollment uuid) RETURNS numeric LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE e academy_enrollments; rate numeric; BEGIN
 SELECT * INTO e FROM academy_enrollments WHERE id=p_enrollment;
 IF e.student_id IS DISTINCT FROM auth.uid() AND NOT public.is_national_admin() AND NOT public.academy_is_lecturer(e.cohort_id) THEN RAISE EXCEPTION 'Not authorised'; END IF;
 SELECT round(100*coalesce(sum(CASE WHEN a.excused THEN extract(epoch FROM s.scheduled_end-s.scheduled_start) ELSE least(coalesce(a.total_active_seconds,0),extract(epoch FROM s.scheduled_end-s.scheduled_start)) END),0)/nullif(sum(extract(epoch FROM s.scheduled_end-s.scheduled_start)),0),2) INTO rate FROM academy_sessions s LEFT JOIN academy_session_attendance a ON a.session_id=s.id AND a.student_id=e.student_id WHERE s.cohort_id=e.cohort_id AND s.status='completed';
 rate:=coalesce(rate,0); UPDATE academy_enrollments SET attendance_rate=rate WHERE id=e.id; RETURN rate;
END $$;
CREATE FUNCTION public.academy_issue_certificate(p_enrollment uuid) RETURNS public.academy_certificates LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE e academy_enrollments; c academy_certificates; rate numeric; serial text; nm text; title text; BEGIN
 SELECT * INTO e FROM academy_enrollments WHERE id=p_enrollment FOR UPDATE;
 IF e.id IS NULL OR (e.student_id IS DISTINCT FROM auth.uid() AND NOT public.is_national_admin()) THEN RAISE EXCEPTION 'Not authorised'; END IF;
 SELECT * INTO c FROM academy_certificates WHERE enrollment_id=e.id; IF c.id IS NOT NULL THEN RETURN c; END IF;
 IF NOT(e.payment_status='exempt' OR(e.payment_status='paid' AND e.payment_environment='production' AND e.verification_checked_at IS NOT NULL)) THEN RAISE EXCEPTION 'Verified payment or authorised sponsorship required'; END IF;
 IF NOT EXISTS(SELECT 1 FROM academy_cohorts WHERE id=e.cohort_id AND status='completed') OR NOT EXISTS(SELECT 1 FROM academy_sessions WHERE cohort_id=e.cohort_id AND status='completed') OR EXISTS(SELECT 1 FROM academy_sessions WHERE cohort_id=e.cohort_id AND status IN ('scheduled','live')) THEN RAISE EXCEPTION 'The cohort must finish before certification'; END IF;
 rate:=public.academy_attendance_rate(e.id); IF rate<80 THEN RAISE EXCEPTION 'At least 80 percent active attendance is required'; END IF;
 serial:='CCAK-CERT-'||extract(year FROM current_date)||'-'||upper(replace(e.id::text,'-',''));
 SELECT coalesce(full_name,'CCAK Learner') INTO nm FROM profiles WHERE id=e.student_id; SELECT t.title INTO title FROM academy_courses t JOIN academy_cohorts h ON h.course_id=t.id WHERE h.id=e.cohort_id;
 INSERT INTO academy_certificates(enrollment_id,certificate_number,student_id,course_id,student_name,course_title,final_attendance_rate,signature_hash,verification_url) SELECT e.id,serial,e.student_id,h.course_id,nm,title,rate,encode(sha256(convert_to('David Muigai Miringu|National President, Coffee Champions Association of Kenya|'||serial||'|'||e.student_id||'|'||h.course_id||'|'||rate||'|'||current_date,'UTF8')),'hex'),'https://coffeechampions.co.ke/academy/verify/'||serial FROM academy_cohorts h WHERE h.id=e.cohort_id RETURNING * INTO c;
 UPDATE academy_enrollments SET status='graduated' WHERE id=e.id; INSERT INTO audit_logs(user_id,action,affected_table,record_id,details) VALUES(auth.uid(),'issue_certificate','academy_certificates',c.id,jsonb_build_object('attendance_rate',rate)); RETURN c;
END $$;
CREATE FUNCTION public.academy_verify_certificate(p_number text) RETURNS TABLE(certificate_number text,student_name text,course_title text,issue_date date,final_attendance_rate numeric,signature_hash text,verification_url text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public AS $$ SELECT c.certificate_number,c.student_name,c.course_title,c.issue_date,c.final_attendance_rate,c.signature_hash,c.verification_url FROM academy_certificates c WHERE c.certificate_number=p_number LIMIT 1 $$;
REVOKE ALL ON FUNCTION public.academy_enroll(uuid),public.academy_heartbeat(uuid,boolean),public.academy_attendance_rate(uuid),public.academy_issue_certificate(uuid) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION public.academy_enroll(uuid),public.academy_heartbeat(uuid,boolean),public.academy_attendance_rate(uuid),public.academy_issue_certificate(uuid) TO authenticated;
REVOKE ALL ON FUNCTION public.academy_verify_certificate(text) FROM PUBLIC; GRANT EXECUTE ON FUNCTION public.academy_verify_certificate(text) TO anon,authenticated,service_role;
CREATE FUNCTION public.academy_manage(p_kind text,p_payload jsonb) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE row_id uuid:=coalesce(nullif(p_payload->>'id','')::uuid,gen_random_uuid()); cohort uuid; course academy_courses; c academy_cohorts; s academy_sessions; BEGIN
 IF p_kind='session' THEN cohort:=(p_payload->>'cohort_id')::uuid; END IF;
 IF NOT public.is_national_admin() AND NOT(p_kind='session' AND public.academy_is_lecturer(cohort)) THEN RAISE EXCEPTION 'National administration permission required'; END IF;
 IF p_kind='course' THEN
 course:=jsonb_populate_record(NULL::academy_courses,p_payload);
 INSERT INTO academy_courses(id,slug,title,summary,description,modules,price_kes,level,duration_weeks,thumbnail_url,status) VALUES(row_id,course.slug,course.title,course.summary,course.description,coalesce(course.modules,'[]'),coalesce(course.price_kes,0),coalesce(course.level,'all_levels'),coalesce(course.duration_weeks,4),course.thumbnail_url,coalesce(course.status,'draft')) ON CONFLICT(id) DO UPDATE SET slug=excluded.slug,title=excluded.title,summary=excluded.summary,description=excluded.description,modules=excluded.modules,price_kes=excluded.price_kes,level=excluded.level,duration_weeks=excluded.duration_weeks,thumbnail_url=excluded.thumbnail_url,status=excluded.status,updated_at=now();
 ELSIF p_kind='cohort' THEN
 c:=jsonb_populate_record(NULL::academy_cohorts,p_payload); INSERT INTO academy_cohorts(id,course_id,name,start_date,end_date,max_students,status) VALUES(row_id,c.course_id,c.name,c.start_date,c.end_date,coalesce(c.max_students,50),coalesce(c.status,'enrolling')) ON CONFLICT(id) DO UPDATE SET course_id=excluded.course_id,name=excluded.name,start_date=excluded.start_date,end_date=excluded.end_date,max_students=excluded.max_students,status=excluded.status;
 ELSIF p_kind='assignment' THEN
 INSERT INTO academy_lecturer_assignments(id,cohort_id,lecturer_id,role) VALUES(row_id,(p_payload->>'cohort_id')::uuid,(p_payload->>'lecturer_id')::uuid,coalesce(p_payload->>'role','lead_instructor')) ON CONFLICT(cohort_id,lecturer_id) DO UPDATE SET role=excluded.role;
 ELSIF p_kind='session' THEN
 s:=jsonb_populate_record(NULL::academy_sessions,p_payload);
 IF EXISTS(SELECT 1 FROM academy_sessions WHERE id=row_id AND cohort_id<>cohort) THEN RAISE EXCEPTION 'Cannot move a session between cohorts'; END IF;
 INSERT INTO academy_sessions(id,cohort_id,title,session_number,scheduled_start,scheduled_end,meeting_url,rural_audio_stream_url,slides_manifest,recording_url,status) VALUES(row_id,s.cohort_id,s.title,s.session_number,s.scheduled_start,s.scheduled_end,s.meeting_url,s.rural_audio_stream_url,coalesce(s.slides_manifest,'[]'),s.recording_url,coalesce(s.status,'scheduled')) ON CONFLICT(id) DO UPDATE SET title=excluded.title,session_number=excluded.session_number,scheduled_start=excluded.scheduled_start,scheduled_end=excluded.scheduled_end,meeting_url=excluded.meeting_url,rural_audio_stream_url=excluded.rural_audio_stream_url,slides_manifest=excluded.slides_manifest,recording_url=excluded.recording_url,status=excluded.status;
 ELSIF p_kind='sponsor' THEN
 UPDATE academy_enrollments SET payment_status='exempt',payment_method='sponsored',payment_ref=p_payload->>'reason' WHERE id=(p_payload->>'id')::uuid AND payment_status<>'paid'; IF NOT FOUND OR length(coalesce(p_payload->>'reason',''))<5 THEN RAISE EXCEPTION 'An eligible enrolment and sponsorship reason are required'; END IF;
 ELSIF p_kind='remove_assignment' THEN
 DELETE FROM academy_lecturer_assignments WHERE id=row_id;
 ELSE RAISE EXCEPTION 'Invalid operation'; END IF;
 INSERT INTO audit_logs(user_id,action,affected_table,record_id,details) VALUES(auth.uid(),'academy_'||p_kind,'academy',row_id,p_payload); RETURN row_id;
END $$;
CREATE FUNCTION public.academy_excuse(p_attendance uuid,p_reason text,p_excused boolean) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$ DECLARE cohort uuid; BEGIN
 SELECT s.cohort_id INTO cohort FROM academy_session_attendance a JOIN academy_sessions s ON s.id=a.session_id WHERE a.id=p_attendance;
 IF NOT public.is_national_admin() AND NOT public.academy_is_lecturer(cohort) THEN RAISE EXCEPTION 'Not authorised'; END IF;
 IF length(trim(p_reason))<5 THEN RAISE EXCEPTION 'A reason is required'; END IF;
 UPDATE academy_session_attendance SET excused=p_excused,excuse_reason=p_reason WHERE id=p_attendance;
 INSERT INTO audit_logs(user_id,action,affected_table,record_id,details) VALUES(auth.uid(),'excuse_attendance','academy_session_attendance',p_attendance,jsonb_build_object('reason',p_reason,'excused',p_excused)); END $$;
CREATE FUNCTION public.academy_evaluate(p_session uuid,p_answers jsonb) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$ DECLARE cohort uuid; BEGIN
 SELECT cohort_id INTO cohort FROM academy_sessions WHERE id=p_session AND status='completed'; IF NOT public.academy_has_access(cohort) OR jsonb_array_length(p_answers)<>3 THEN RAISE EXCEPTION 'Three answers and an authorised completed session are required'; END IF;
 INSERT INTO academy_session_attendance(session_id,student_id,evaluation) VALUES(p_session,auth.uid(),p_answers) ON CONFLICT(session_id,student_id) DO UPDATE SET evaluation=excluded.evaluation; END $$;
REVOKE ALL ON FUNCTION public.academy_manage(text,jsonb),public.academy_excuse(uuid,text,boolean),public.academy_evaluate(uuid,jsonb) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION public.academy_manage(text,jsonb),public.academy_excuse(uuid,text,boolean),public.academy_evaluate(uuid,jsonb) TO authenticated;
INSERT INTO public.academy_courses(slug,title,summary,description,modules,price_kes,level,duration_weeks,status) VALUES
('central-highlands-agronomy','Central Highlands Agronomy','Master sustainable coffee production for Kenya’s central highlands.','Practical six-week programme covering soil health, shade, pest control and climate-resilient cultivars. Builds on the Ward Coffee Champions’ Coffee Revitalization training heritage.','[{"title":"Soil & Shade Systems","description":"Volcanic soils and multi-storey shade.","learning_outcomes":["Map microclimates","Design shade layouts"]},{"title":"Integrated Pest Management","description":"Coffee berry borer, leaf rust and integrated controls.","learning_outcomes":["Identify pests","Build a spray calendar"]},{"title":"Harvest & Post-Harvest","description":"Selective picking and fermentation.","learning_outcomes":["Grade cherry","Control fermentation"]}]',4500,'intermediate',6,'published'),
('export-readiness-cooperatives','Export Readiness for Cooperatives','Prepare cooperatives for direct trade and specialty export.','Quality control systems, documentation, cupping and buyer relationships.','[{"title":"Quality Systems","description":"Farm gate to dry mill.","learning_outcomes":["Create QC checklists","Train cuppers"]},{"title":"Documentation","description":"Lot tracking and certificates.","learning_outcomes":["Prepare lot cards","Build export dossiers"]}]',6500,'advanced',4,'published'),
('introduction-to-coffee-processing','Introduction to Coffee Processing','Washed, natural and honey processing fundamentals.','For new factory managers and lead farmers.','[{"title":"Washed Process","description":"Depulping, fermentation and drying.","learning_outcomes":["Operate a wet mill","Monitor fermentation"]},{"title":"Naturals & Honeys","description":"Raised beds and moisture.","learning_outcomes":["Design a drying setup","Avoid over-fermentation"]}]',3200,'beginner',4,'published');
INSERT INTO public.academy_cohorts(course_id,name,start_date,end_date,max_students,status) SELECT id,'Cohort 2026-A: Central Highlands Agronomy','2026-02-02','2026-03-15',40,'completed' FROM public.academy_courses WHERE slug='central-highlands-agronomy';