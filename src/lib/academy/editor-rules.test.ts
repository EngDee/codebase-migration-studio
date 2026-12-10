import { describe,expect,it } from 'vitest';
import { localDateTimeInput,paymentRetryAllowed } from './rules';
describe('session editing time conversion',()=>{
 it('accepts offset and Z timestamps as the same instant',()=>{
  expect(localDateTimeInput('2026-12-19T09:00:00+03:00')).toBe(localDateTimeInput('2026-12-19T06:00:00Z'));
 });
 it('preserves the instant when an unchanged local input is saved',()=>{
  const input=localDateTimeInput('2026-12-19T09:00:00+03:00');
  expect(new Date(input).toISOString()).toBe('2026-12-19T06:00:00.000Z');
 });
 it('rejects an invalid time',()=>expect(localDateTimeInput('bad date')).toBe(''));
});
describe('M-Pesa retry controls',()=>{
 const pending={payment_status:'pending',checkout_request_id:'tracked-request',payment_started_at:'2026-12-10T06:00:00Z',payment_method:'mpesa'};
 it('never retries an awaiting tracked request',()=>expect(paymentRetryAllowed(pending)).toBe(false));
 it('allows retry after a confirmed failure',()=>expect(paymentRetryAllowed({...pending,payment_status:'failed'})).toBe(true));
 it('does not offer crypto against a failed M-Pesa request that still has tracking',()=>expect(paymentRetryAllowed({...pending,payment_status:'failed'},'crypto')).toBe(false));
 it('does not replace a treasury verification request',()=>expect(paymentRetryAllowed({...pending,checkout_request_id:null,payment_method:'crypto'})).toBe(false));
});
