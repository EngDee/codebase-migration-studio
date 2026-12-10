CREATE OR REPLACE FUNCTION public.academy_attendance_rate(p_enrollment uuid) RETURNS numeric LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE e academy_enrollments; rate numeric;
BEGIN
 SELECT * INTO e FROM academy_enrollments WHERE id=p_enrollment;
 IF e.id IS NULL OR (e.student_id IS DISTINCT FROM auth.uid() AND NOT public.is_national_admin() AND NOT public.academy_is_lecturer(e.cohort_id)) THEN RAISE EXCEPTION 'Not authorised'; END IF;
 SELECT trunc(100*coalesce(sum(CASE WHEN a.excused THEN extract(epoch FROM s.scheduled_end-s.scheduled_start) ELSE least(coalesce(a.total_active_seconds,0),extract(epoch FROM s.scheduled_end-s.scheduled_start)) END),0)/nullif(sum(extract(epoch FROM s.scheduled_end-s.scheduled_start)),0),2) INTO rate FROM academy_sessions s LEFT JOIN academy_session_attendance a ON a.session_id=s.id AND a.student_id=e.student_id WHERE s.cohort_id=e.cohort_id AND s.status='completed';
 rate:=coalesce(rate,0); UPDATE academy_enrollments SET attendance_rate=rate WHERE id=e.id; RETURN rate;
END $$;
CREATE OR REPLACE FUNCTION public.academy_sync_attendance() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE target_cohort uuid;
BEGIN
 IF TG_TABLE_NAME='academy_sessions' THEN
  IF TG_OP='DELETE' THEN target_cohort:=OLD.cohort_id; ELSE target_cohort:=NEW.cohort_id; END IF;
 ELSE
  IF TG_OP='DELETE' THEN SELECT cohort_id INTO target_cohort FROM academy_sessions WHERE id=OLD.session_id;
  ELSE SELECT cohort_id INTO target_cohort FROM academy_sessions WHERE id=NEW.session_id; END IF;
 END IF;
 UPDATE academy_enrollments e SET attendance_rate=coalesce((SELECT trunc(100*coalesce(sum(CASE WHEN a.excused THEN extract(epoch FROM s.scheduled_end-s.scheduled_start) ELSE least(coalesce(a.total_active_seconds,0),extract(epoch FROM s.scheduled_end-s.scheduled_start)) END),0)/nullif(sum(extract(epoch FROM s.scheduled_end-s.scheduled_start)),0),2) FROM academy_sessions s LEFT JOIN academy_session_attendance a ON a.session_id=s.id AND a.student_id=e.student_id WHERE s.cohort_id=e.cohort_id AND s.status='completed'),0) WHERE e.cohort_id=target_cohort;
 RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION public.academy_sync_attendance() FROM PUBLIC,anon,authenticated;
CREATE TRIGGER academy_session_attendance_sync AFTER INSERT OR UPDATE OR DELETE ON public.academy_sessions FOR EACH ROW EXECUTE FUNCTION public.academy_sync_attendance();
CREATE TRIGGER academy_learner_attendance_sync AFTER INSERT OR UPDATE OR DELETE ON public.academy_session_attendance FOR EACH ROW EXECUTE FUNCTION public.academy_sync_attendance();
CREATE OR REPLACE FUNCTION public.academy_heartbeat(p_session uuid,p_rural boolean) RETURNS academy_session_attendance LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE s academy_sessions; a academy_session_attendance; seconds integer; duration integer;
BEGIN
 SELECT * INTO s FROM academy_sessions WHERE id=p_session;
 IF NOT public.academy_has_access(s.cohort_id) OR s.status<>'live' OR now()<s.scheduled_start OR now()>s.scheduled_end THEN RAISE EXCEPTION 'Attendance is available only during an authorised live class'; END IF;
 INSERT INTO academy_session_attendance(session_id,student_id,heartbeat_count,rural_mode_used) VALUES(p_session,auth.uid(),1,p_rural) ON CONFLICT(session_id,student_id) DO NOTHING;
 SELECT * INTO a FROM academy_session_attendance WHERE session_id=p_session AND student_id=auth.uid() FOR UPDATE;
 seconds:=extract(epoch FROM now()-a.last_ping_at)::integer; duration:=extract(epoch FROM s.scheduled_end-s.scheduled_start)::integer;
 IF seconds>=55 THEN UPDATE academy_session_attendance SET heartbeat_count=heartbeat_count+1,total_active_seconds=least(duration,total_active_seconds+CASE WHEN seconds<=90 THEN least(60,seconds) ELSE 0 END),last_ping_at=now(),rural_mode_used=rural_mode_used OR p_rural WHERE id=a.id RETURNING * INTO a; END IF;
 RETURN a;
END $$;
CREATE OR REPLACE FUNCTION public.academy_issue_certificate(p_enrollment uuid) RETURNS academy_certificates LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE e academy_enrollments; c academy_certificates; rate numeric; serial text; nm text; title text;
BEGIN
 SELECT * INTO e FROM academy_enrollments WHERE id=p_enrollment FOR UPDATE;
 IF e.id IS NULL OR (e.student_id IS DISTINCT FROM auth.uid() AND NOT public.is_national_admin()) THEN RAISE EXCEPTION 'Not authorised'; END IF;
 SELECT * INTO c FROM academy_certificates WHERE enrollment_id=e.id; IF c.id IS NOT NULL THEN RETURN c; END IF;
 IF e.status NOT IN ('active','graduated') THEN RAISE EXCEPTION 'An active enrolment is required for certification'; END IF;
 IF NOT(e.payment_status='exempt' OR(e.payment_status='paid' AND e.payment_environment='production' AND e.verification_checked_at IS NOT NULL)) THEN RAISE EXCEPTION 'Verified payment or authorised sponsorship required'; END IF;
 IF NOT EXISTS(SELECT 1 FROM academy_cohorts WHERE id=e.cohort_id AND status='completed') OR NOT EXISTS(SELECT 1 FROM academy_sessions WHERE cohort_id=e.cohort_id AND status='completed') OR EXISTS(SELECT 1 FROM academy_sessions WHERE cohort_id=e.cohort_id AND status IN ('scheduled','live')) THEN RAISE EXCEPTION 'The cohort must finish before certification'; END IF;
 rate:=public.academy_attendance_rate(e.id); IF rate<80 THEN RAISE EXCEPTION 'At least 80 percent active attendance is required'; END IF;
 serial:='CCAK-CERT-'||extract(year FROM current_date)||'-'||upper(replace(e.id::text,'-',''));
 SELECT coalesce(full_name,'CCAK Learner') INTO nm FROM profiles WHERE id=e.student_id; SELECT t.title INTO title FROM academy_courses t JOIN academy_cohorts h ON h.course_id=t.id WHERE h.id=e.cohort_id;
 INSERT INTO academy_certificates(enrollment_id,certificate_number,student_id,course_id,student_name,course_title,final_attendance_rate,signature_hash,verification_url) SELECT e.id,serial,e.student_id,h.course_id,nm,title,rate,encode(sha256(convert_to('David Muigai Miringu|National President, Coffee Champions Association of Kenya|'||serial||'|'||e.student_id||'|'||h.course_id||'|'||rate||'|'||current_date,'UTF8')),'hex'),'https://coffeechampions.co.ke/academy/verify/'||serial FROM academy_cohorts h WHERE h.id=e.cohort_id RETURNING * INTO c;
 UPDATE academy_enrollments SET status='graduated' WHERE id=e.id; INSERT INTO audit_logs(user_id,action,affected_table,record_id,details) VALUES(auth.uid(),'issue_certificate','academy_certificates',c.id,jsonb_build_object('attendance_rate',rate)); RETURN c;
END $$;
CREATE OR REPLACE FUNCTION public.academy_claim_payment(p_enrollment uuid,p_user uuid,p_phone text,p_environment text) RETURNS academy_enrollments LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$
DECLARE e academy_enrollments;
BEGIN
 SELECT * INTO e FROM academy_enrollments WHERE id=p_enrollment AND student_id=p_user FOR UPDATE;
 IF e.id IS NULL OR e.status<>'active' OR e.payment_status IN ('paid','exempt') OR e.amount_kes<1 OR p_environment NOT IN ('production','sandbox') THEN RAISE EXCEPTION 'Payment is not available for this enrolment'; END IF;
 IF e.payment_status<>'failed' AND (e.checkout_request_id IS NOT NULL OR e.payment_started_at>now()-interval '5 minutes' OR e.payment_method='crypto') THEN RAISE EXCEPTION 'A payment is already awaiting confirmation'; END IF;
 UPDATE academy_enrollments SET phone=p_phone,payment_environment=p_environment,payment_method='mpesa',payment_started_at=now(),payment_status='pending',checkout_request_id=NULL,merchant_request_id=NULL,verification_checked_at=NULL WHERE id=e.id RETURNING * INTO e; RETURN e;
END $$;