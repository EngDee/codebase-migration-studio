CREATE FUNCTION public.academy_submit_crypto(p_enrollment uuid,p_asset text,p_txid text) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$ DECLARE e academy_enrollments; result jsonb; BEGIN
 SELECT * INTO e FROM academy_enrollments WHERE id=p_enrollment AND student_id=auth.uid() FOR UPDATE;
 IF e.id IS NULL OR e.payment_status IN ('paid','exempt') OR e.checkout_request_id IS NOT NULL OR e.amount_kes<1 THEN RAISE EXCEPTION 'This enrolment cannot accept a treasury submission'; END IF;
 result:=public.submit_crypto_payment(jsonb_build_object('purpose','academy','reference',e.id,'asset_id',p_asset,'txid',p_txid,'amount_kes',e.amount_kes));
 UPDATE academy_enrollments SET payment_method='crypto',payment_ref=result->>'id',payment_status='pending' WHERE id=e.id; RETURN result;
END $$;
CREATE FUNCTION public.academy_crypto_verified() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$ BEGIN
 IF NEW.purpose='academy' AND NEW.status='verified' AND OLD.status='pending' AND NEW.reviewed_by IS NOT NULL THEN
 UPDATE academy_enrollments SET payment_status='paid',payment_environment='production',verification_checked_at=now() WHERE payment_ref=NEW.id::text AND payment_method='crypto' AND student_id=NEW.user_id AND amount_kes=NEW.amount_kes AND payment_status='pending';
 END IF; RETURN NEW; END $$;
CREATE TRIGGER academy_treasury_review AFTER UPDATE ON public.crypto_payments FOR EACH ROW EXECUTE FUNCTION public.academy_crypto_verified();
REVOKE ALL ON FUNCTION public.academy_submit_crypto(uuid,text,text) FROM PUBLIC,anon; GRANT EXECUTE ON FUNCTION public.academy_submit_crypto(uuid,text,text) TO authenticated;
CREATE FUNCTION public.academy_workspace(p_admin boolean DEFAULT false) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$ DECLARE cohorts uuid[]; result jsonb; BEGIN
 IF auth.uid() IS NULL OR (p_admin AND NOT public.is_national_admin()) THEN RAISE EXCEPTION 'Not authorised'; END IF;
 SELECT array_agg(id) INTO cohorts FROM (SELECT id FROM academy_cohorts WHERE p_admin OR public.academy_is_lecturer(id) ORDER BY start_date DESC LIMIT 200) x;
 SELECT jsonb_build_object('courses',coalesce((SELECT jsonb_agg(t) FROM(SELECT * FROM academy_courses WHERE p_admin OR id IN(SELECT course_id FROM academy_cohorts WHERE id=ANY(cohorts)) ORDER BY title LIMIT 200)t),'[]'::jsonb),'cohorts',coalesce((SELECT jsonb_agg(t) FROM(SELECT * FROM academy_cohorts WHERE id=ANY(cohorts) ORDER BY start_date DESC)t),'[]'::jsonb),'sessions',coalesce((SELECT jsonb_agg(t) FROM(SELECT * FROM academy_sessions WHERE cohort_id=ANY(cohorts) ORDER BY scheduled_start DESC LIMIT 500)t),'[]'::jsonb),'enrollments',coalesce((SELECT jsonb_agg(t) FROM(SELECT e.*,p.full_name,p.email FROM academy_enrollments e LEFT JOIN profiles p ON p.id=e.student_id WHERE e.cohort_id=ANY(cohorts) ORDER BY e.enrolled_at DESC LIMIT 500)t),'[]'::jsonb),'attendance',coalesce((SELECT jsonb_agg(t) FROM(SELECT a.* FROM academy_session_attendance a JOIN academy_sessions s ON s.id=a.session_id WHERE s.cohort_id=ANY(cohorts) ORDER BY a.last_ping_at DESC LIMIT 1000)t),'[]'::jsonb),'assignments',coalesce((SELECT jsonb_agg(t) FROM(SELECT a.*,p.full_name FROM academy_lecturer_assignments a JOIN profiles p ON p.id=a.lecturer_id WHERE a.cohort_id=ANY(cohorts) LIMIT 500)t),'[]'::jsonb),'people',CASE WHEN p_admin THEN coalesce((SELECT jsonb_agg(t) FROM(SELECT id,full_name,email FROM profiles ORDER BY full_name LIMIT 500)t),'[]'::jsonb) ELSE '[]'::jsonb END) INTO result; RETURN result;
END $$;
REVOKE ALL ON FUNCTION public.academy_workspace(boolean) FROM PUBLIC,anon; GRANT EXECUTE ON FUNCTION public.academy_workspace(boolean) TO authenticated;
CREATE TABLE public.academy_questions(id uuid PRIMARY KEY DEFAULT gen_random_uuid(),session_id uuid NOT NULL REFERENCES public.academy_sessions(id),student_id uuid NOT NULL REFERENCES public.profiles(id),question text NOT NULL CHECK(length(question) BETWEEN 1 AND 1000),answer text,answered_by uuid,created_at timestamptz NOT NULL DEFAULT now());
GRANT SELECT ON public.academy_questions TO authenticated; GRANT ALL ON public.academy_questions TO service_role;
ALTER TABLE public.academy_questions ENABLE ROW LEVEL SECURITY;
CREATE INDEX ON public.academy_questions(session_id,created_at); CREATE INDEX ON public.academy_questions(student_id);
CREATE POLICY questions_read ON public.academy_questions FOR SELECT TO authenticated USING(student_id=(SELECT auth.uid()) OR (SELECT public.is_national_admin()) OR EXISTS(SELECT 1 FROM academy_sessions s WHERE s.id=session_id AND public.academy_is_lecturer(s.cohort_id)));
CREATE FUNCTION public.academy_question(p_session uuid,p_question text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$ DECLARE cohort uuid; BEGIN
 SELECT cohort_id INTO cohort FROM academy_sessions WHERE id=p_session; IF NOT public.academy_has_access(cohort) THEN RAISE EXCEPTION 'Not authorised'; END IF;
 IF (SELECT count(*) FROM academy_questions WHERE student_id=auth.uid() AND created_at>now()-interval '1 minute')>=3 THEN RAISE EXCEPTION 'Please wait before sending another question'; END IF;
 INSERT INTO academy_questions(session_id,student_id,question) VALUES(p_session,auth.uid(),trim(p_question)); END $$;
CREATE FUNCTION public.academy_answer(p_question uuid,p_answer text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$ DECLARE cohort uuid; BEGIN
 SELECT s.cohort_id INTO cohort FROM academy_questions q JOIN academy_sessions s ON s.id=q.session_id WHERE q.id=p_question;
 IF NOT public.is_national_admin() AND NOT public.academy_is_lecturer(cohort) THEN RAISE EXCEPTION 'Not authorised'; END IF;
 IF length(p_answer) NOT BETWEEN 1 AND 2000 THEN RAISE EXCEPTION 'Answer must be 1 to 2000 characters'; END IF;
 UPDATE academy_questions SET answer=trim(p_answer),answered_by=auth.uid() WHERE id=p_question; END $$;
REVOKE ALL ON FUNCTION public.academy_question(uuid,text),public.academy_answer(uuid,text) FROM PUBLIC,anon; GRANT EXECUTE ON FUNCTION public.academy_question(uuid,text),public.academy_answer(uuid,text) TO authenticated;