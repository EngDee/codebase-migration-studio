import { createFileRoute } from '@tanstack/react-router';
import { parseStkCallback,queryStkResult,requireDarajaConfiguration } from '@/lib/payments/daraja';
import { callbackMatchesPayment } from '@/lib/payments/rules';
export const Route=createFileRoute('/api/public/academy/mpesa/callback')({server:{handlers:{POST:async({request})=>{
 let parsed;try{const text=await request.text();if(text.length>16000)return new Response(null,{status:413});parsed=parseStkCallback(JSON.parse(text));}catch{return new Response(null,{status:400});}
 try{requireDarajaConfiguration();const result=await queryStkResult(parsed.checkoutRequestId);if(result!==parsed.resultCode)return new Response(null,{status:409});
 const {supabaseAdmin}=await import('@/integrations/supabase/client.server');const r=await supabaseAdmin.from('academy_enrollments').select('*').eq('checkout_request_id',parsed.checkoutRequestId).maybeSingle();if(r.error)throw r.error;const e=r.data;if(!e||e.merchant_request_id!==parsed.merchantRequestId)return new Response(null,{status:404});
 if(e.payment_environment!==process.env['DARAJA_ENV']||!e.phone)return new Response(null,{status:409});
 if(parsed.success&&(!parsed.mpesaReceiptNumber||!callbackMatchesPayment(parsed,{...e,phone:e.phone})))return new Response(null,{status:409});
 const saved=await supabaseAdmin.rpc('academy_settle_payment',{p_enrollment:e.id,p_checkout:parsed.checkoutRequestId,p_environment:e.payment_environment,p_result:result,...(parsed.mpesaReceiptNumber?{p_receipt:parsed.mpesaReceiptNumber}:{})});if(saved.error)throw saved.error;return Response.json({ResultCode:0,ResultDesc:'Accepted'});
 }catch{return new Response(null,{status:503});}
}}}});
