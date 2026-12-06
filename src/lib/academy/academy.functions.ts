import { createServerFn } from '@tanstack/react-start';
import { z } from 'zod';
import { requireSupabaseAuth } from '@/integrations/supabase/auth-middleware';
import { manageSchema, type Workspace } from './schema';
import { canCheckPayment } from './rules';
const uuid = z.object({id:z.string().uuid()});
export const getAcademyNavigation = createServerFn({method:'GET'}).middleware([requireSupabaseAuth]).handler(async({context})=>{
  const assignments=await context.supabase.from('academy_lecturer_assignments').select('id').eq('lecturer_id',context.userId).limit(1);
  if(assignments.error)throw new Error('Academy navigation could not be loaded.');
  return {isLecturer:(assignments.data?.length??0)>0};
});
export const getAcademyCatalog = createServerFn({method:'GET'}).handler(async()=>{
  const { shopPublicClient } = await import('@/lib/shop/catalog.server');
  const db=shopPublicClient(process.env['SUPABASE_URL'],process.env['SUPABASE_PUBLISHABLE_KEY']);
  const [courses,cohorts]=await Promise.all([db.from('academy_courses').select('*').eq('status','published').order('title').limit(200),db.from('academy_cohorts').select('*').order('start_date',{ascending:false}).limit(200)]);
  if(courses.error||cohorts.error) throw new Error('The Academy catalogue is temporarily unavailable.');
  return {courses:courses.data??[],cohorts:cohorts.data??[]};
});
export const enrollInCohort = createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>uuid.parse(v)).handler(async({data,context})=>{
  const r=await context.supabase.rpc('academy_enroll',{p_cohort:data.id}); if(r.error) throw new Error(r.error.message);return r.data;
});
export const getAcademyStudent = createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).handler(async({context})=>{
  const [enrollments,certificates,cohorts,courses]=await Promise.all([context.supabase.from('academy_enrollments').select('*').eq('student_id',context.userId).order('enrolled_at',{ascending:false}).limit(200),context.supabase.from('academy_certificates').select('*').eq('student_id',context.userId).order('created_at',{ascending:false}).limit(100),context.supabase.from('academy_cohorts').select('*').order('start_date',{ascending:false}).limit(200),context.supabase.from('academy_courses').select('*').order('title').limit(200)]);
  if(enrollments.error||certificates.error||courses.error||cohorts.error)throw new Error('Your Academy records could not be loaded.');
  const lessons=await context.supabase.rpc('academy_student_schedule'); if(lessons.error)throw new Error('Your class timetable could not be loaded.');
  return {enrollments:enrollments.data??[],certificates:certificates.data??[],courses:courses.data??[],cohorts:cohorts.data??[],sessions:lessons.data??[]};
});
export const getAcademyWorkspace = createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>z.object({admin:z.boolean()}).parse(v)).handler(async({data,context})=>{
  const r=await context.supabase.rpc('academy_workspace',{p_admin:data.admin});if(r.error)throw new Error(r.error.message);return r.data as unknown as Workspace;
});
export const manageAcademy = createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>manageSchema.parse(v)).handler(async({data,context})=>{
  const payload=JSON.parse(JSON.stringify(data.payload)); const r=await context.supabase.rpc('academy_manage',{p_kind:data.kind,p_payload:payload});if(r.error)throw new Error(r.error.message);return {id:r.data};
});
export const getAcademyClass = createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>uuid.parse(v)).handler(async({data,context})=>{
  const s=await context.supabase.from('academy_sessions').select('*').eq('id',data.id).maybeSingle();if(s.error||!s.data)throw new Error('This classroom is unavailable. Learners can enter 15 minutes before the scheduled start.');
  const [questions,lecturer,admin]=await Promise.all([context.supabase.from('academy_questions').select('*').eq('session_id',data.id).order('created_at',{ascending:false}).limit(100),context.supabase.rpc('academy_is_lecturer',{p_cohort:s.data.cohort_id}),context.supabase.rpc('is_national_admin')]);
  if(questions.error||lecturer.error||admin.error)throw new Error('Could not load this classroom.');
  return {session:s.data,questions:questions.data??[],staff:Boolean(lecturer.data||admin.data)};
});
export const recordSessionHeartbeat=createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>z.object({id:z.string().uuid(),rural:z.boolean()}).parse(v)).handler(async({data,context})=>{const r=await context.supabase.rpc('academy_heartbeat',{p_session:data.id,p_rural:data.rural});if(r.error)throw new Error(r.error.message);return r.data;});
export const generateCertificate=createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>uuid.parse(v)).handler(async({data,context})=>{const r=await context.supabase.rpc('academy_issue_certificate',{p_enrollment:data.id});if(r.error)throw new Error(r.error.message);return r.data;});
export const getPublicCertificate=createServerFn({method:'GET'}).inputValidator((v:unknown)=>z.object({number:z.string().min(1).max(100)}).parse(v)).handler(async({data})=>{const { shopPublicClient }=await import('@/lib/shop/catalog.server');const db=shopPublicClient(process.env['SUPABASE_URL'],process.env['SUPABASE_PUBLISHABLE_KEY']);const r=await db.rpc('academy_verify_certificate',{p_number:data.number});if(r.error)throw new Error('Certificate verification is temporarily unavailable.');return r.data?.[0]??null;});
export const askAcademyQuestion=createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>z.object({id:z.string().uuid(),question:z.string().min(1).max(1000)}).parse(v)).handler(async({data,context})=>{const r=await context.supabase.rpc('academy_question',{p_session:data.id,p_question:data.question});if(r.error)throw new Error(r.error.message);return {ok:true};});
export const answerAcademyQuestion=createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>z.object({id:z.string().uuid(),answer:z.string().min(1).max(2000)}).parse(v)).handler(async({data,context})=>{const r=await context.supabase.rpc('academy_answer',{p_question:data.id,p_answer:data.answer});if(r.error)throw new Error(r.error.message);return {ok:true};});
export const excuseAcademyAttendance=createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>z.object({id:z.string().uuid(),reason:z.string().min(5).max(1000),excused:z.boolean()}).parse(v)).handler(async({data,context})=>{const r=await context.supabase.rpc('academy_excuse',{p_attendance:data.id,p_reason:data.reason,p_excused:data.excused});if(r.error)throw new Error(r.error.message);return {ok:true};});
export const evaluateAcademySession=createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>z.object({id:z.string().uuid(),answers:z.array(z.string().min(1).max(1000)).length(3)}).parse(v)).handler(async({data,context})=>{const r=await context.supabase.rpc('academy_evaluate',{p_session:data.id,p_answers:data.answers});if(r.error)throw new Error(r.error.message);return {ok:true};});
export const payAcademyMpesa=createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>z.object({id:z.string().uuid(),phone:z.string().min(9).max(15)}).parse(v)).handler(async({data,context})=>{
  const {requireDarajaConfiguration,normaliseMpesaPhone,initiateStkPush}=await import('@/lib/payments/daraja');requireDarajaConfiguration();
  const environment=process.env['DARAJA_ENV'];if(environment!=='production')throw new Error('Academy payments require activated production M-Pesa.');
  const owned=await context.supabase.from('academy_enrollments').select('id').eq('id',data.id).eq('student_id',context.userId).single();if(owned.error)throw new Error('Enrolment not found.');
  const {supabaseAdmin}=await import('@/integrations/supabase/client.server');
  const claim=await supabaseAdmin.rpc('academy_claim_payment',{p_enrollment:data.id,p_user:context.userId,p_phone:normaliseMpesaPhone(data.phone),p_environment:environment});if(claim.error||!claim.data)throw new Error(claim.error?.message??'Payment could not start.');
  try{const stk=await initiateStkPush({amount:claim.data.amount_kes,phone:data.phone,accountReference:`AC${data.id.replaceAll('-','').slice(0,10)}`,transactionDesc:'CCAK Academy',callbackUrl:`${(process.env['PUBLIC_APP_URL']||'https://coffeechampions.co.ke').replace(/\/$/,'')}/api/public/academy/mpesa/callback`});const saved=await supabaseAdmin.from('academy_enrollments').update({checkout_request_id:stk.checkoutRequestId,merchant_request_id:stk.merchantRequestId}).eq('id',data.id);if(saved.error)throw new Error('Payment tracking could not be saved. Contact CCAK before trying again.');return {message:stk.customerMessage};}
  catch(error){await supabaseAdmin.from('academy_enrollments').update({payment_status:'failed',payment_started_at:null}).eq('id',data.id).is('checkout_request_id',null);throw error;}
});
export const checkAcademyPayment=createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>uuid.parse(v)).handler(async({data,context})=>{
 const owned=await context.supabase.from('academy_enrollments').select('*').eq('id',data.id).eq('student_id',context.userId).single();if(owned.error||!owned.data)throw new Error('Enrolment not found.'); const e=owned.data;
 if(!canCheckPayment(e,process.env['DARAJA_ENV'])||!e.checkout_request_id)return {message:'Payment status unchanged. Pending treasury payments require staff verification.'};
 const {supabaseAdmin}=await import('@/integrations/supabase/client.server');let q=supabaseAdmin.from('academy_enrollments').update({verification_checked_at:new Date().toISOString()}).eq('id',e.id).eq('payment_status','pending');q=e.verification_checked_at?q.eq('verification_checked_at',e.verification_checked_at):q.is('verification_checked_at',null);const claim=await q.select('id').maybeSingle();if(!claim.data)return {message:'A verification check is already in progress.'};
 try{const {queryStkResult}=await import('@/lib/payments/daraja');const result=await queryStkResult(e.checkout_request_id);const settled=await supabaseAdmin.rpc('academy_settle_payment',{p_enrollment:e.id,p_checkout:e.checkout_request_id,p_environment:e.payment_environment,p_result:result});if(settled.error)throw settled.error;return {message:result===0?'Payment confirmed. Your course is unlocked.':'Payment has not been confirmed.'};}catch{return {message:'Safaricom confirmation is temporarily unavailable. Do not pay again while awaiting confirmation.'};}
});
export const submitAcademyCrypto=createServerFn({method:'POST'}).middleware([requireSupabaseAuth]).inputValidator((v:unknown)=>z.object({id:z.string().uuid(),asset:z.string().max(30),txid:z.string().regex(/^(0x)?[A-Za-z0-9]{40,120}$/)}).parse(v)).handler(async({data,context})=>{const r=await context.supabase.rpc('academy_submit_crypto',{p_enrollment:data.id,p_asset:data.asset,p_txid:data.txid});if(r.error)throw new Error(r.error.message);return {message:'Transaction submitted for national treasury verification. Access unlocks only after approval.'};});
