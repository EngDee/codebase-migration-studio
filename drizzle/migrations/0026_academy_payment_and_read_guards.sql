ALTER POLICY courses_authenticated ON public.academy_courses USING(status='published' OR (SELECT public.is_national_admin()));
CREATE FUNCTION public.academy_claim_payment(p_enrollment uuid,p_user uuid,p_phone text,p_environment text) RETURNS public.academy_enrollments LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$ DECLARE e academy_enrollments; BEGIN
 SELECT * INTO e FROM academy_enrollments WHERE id=p_enrollment AND student_id=p_user FOR UPDATE;
 IF e.id IS NULL OR e.status<>'active' OR e.payment_status IN ('paid','exempt') OR e.amount_kes<1 OR p_environment NOT IN ('production','sandbox') THEN RAISE EXCEPTION 'Payment is not available for this enrolment'; END IF;
 IF e.checkout_request_id IS NOT NULL OR e.payment_started_at>now()-interval '5 minutes' THEN RAISE EXCEPTION 'A payment is already awaiting confirmation'; END IF;
 UPDATE academy_enrollments SET phone=p_phone,payment_environment=p_environment,payment_method='mpesa',payment_started_at=now(),payment_status='pending' WHERE id=e.id RETURNING * INTO e; RETURN e;
END $$;
CREATE FUNCTION public.academy_settle_payment(p_enrollment uuid,p_checkout text,p_environment text,p_result integer,p_receipt text DEFAULT NULL) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=public AS $$ DECLARE e academy_enrollments; BEGIN
 SELECT * INTO e FROM academy_enrollments WHERE id=p_enrollment FOR UPDATE;
 IF e.checkout_request_id IS DISTINCT FROM p_checkout OR e.payment_environment IS DISTINCT FROM p_environment OR e.payment_status<>'pending' THEN RETURN; END IF;
 IF p_result=0 THEN
 UPDATE academy_enrollments SET payment_status='paid',payment_ref=coalesce(p_receipt,p_checkout),verification_checked_at=now() WHERE id=e.id;
 ELSIF p_result NOT IN (1037,4999) THEN UPDATE academy_enrollments SET payment_status='failed',verification_checked_at=now() WHERE id=e.id; END IF;
 INSERT INTO audit_logs(action,affected_table,record_id,details) VALUES('academy_payment_verification','academy_enrollments',e.id,jsonb_build_object('environment',p_environment,'result',p_result,'checkout',p_checkout));
END $$;
REVOKE ALL ON FUNCTION public.academy_claim_payment(uuid,uuid,text,text),public.academy_settle_payment(uuid,text,text,integer,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.academy_claim_payment(uuid,uuid,text,text),public.academy_settle_payment(uuid,text,text,integer,text) TO service_role;