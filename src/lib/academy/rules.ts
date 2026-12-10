export const ATTENDANCE_THRESHOLD = 80;
export const HEARTBEAT_INTERVAL_MS = 60_000;
export const CLASSROOM_EARLY_MINUTES = 15;
export const CLASSROOM_LATE_MINUTES = 30;
export function paidAccess(e: { payment_status: string; payment_environment: string; verification_checked_at: string | null; status?: string }) {
  return (e.status === undefined || e.status === 'active' || e.status === 'graduated') && (e.payment_status === 'exempt' || (e.payment_status === 'paid' && e.payment_environment === 'production' && Boolean(e.verification_checked_at)));
}
export function classroomOpen(start: string, end: string, now = Date.now()) {
  return now >= Date.parse(start) - CLASSROOM_EARLY_MINUTES * 60_000 && now <= Date.parse(end) + CLASSROOM_LATE_MINUTES * 60_000;
}
export function attendanceCredit(elapsed: number, remainingSessionSeconds = 60) { return elapsed >= 55 && elapsed <= 90 ? Math.min(60, elapsed, Math.max(0, remainingSessionSeconds)) : 0; }
export function attendanceRate(activeSeconds: number, sessionSeconds: number) {
  if (!Number.isFinite(activeSeconds) || !Number.isFinite(sessionSeconds) || sessionSeconds <= 0 || activeSeconds < 0) return 0;
  const rate = Math.min(activeSeconds, sessionSeconds) / sessionSeconds * 100;
  return Math.floor(rate * 100 + 1e-9) / 100;
}
export function certificateEligible(rate: number, completed: boolean, access: boolean) { return completed && access && Number.isFinite(rate) && rate >= ATTENDANCE_THRESHOLD; }
export function canCheckPayment(e: {payment_status: string; payment_environment: string; checkout_request_id: string | null; payment_started_at: string | null; verification_checked_at: string | null}, environment: string | undefined, now = Date.now()) {
  return e.payment_status === 'pending' && e.payment_environment === environment && Boolean(e.checkout_request_id) && Boolean(e.payment_started_at) && now - Date.parse(e.payment_started_at ?? '') < 24 * 60 * 60_000 && (!e.verification_checked_at || now - Date.parse(e.verification_checked_at) >= 60_000);
}
export function safeMediaUrl(url: string | null | undefined) { if (!url) return null; try { const u = new URL(url); return u.protocol === 'https:' ? u.href : null; } catch { return null; } }

/** Convert a saved instant to the browser's local datetime input without shifting it on save. */
export function localDateTimeInput(value: string) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return '';
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}
export function paymentRetryAllowed(e: { payment_status: string; checkout_request_id: string | null; payment_started_at: string | null; payment_method: string | null }, method: 'mpesa' | 'crypto' = 'mpesa') {
  return (method === 'mpesa' && e.payment_status === 'failed') || (!e.checkout_request_id && !e.payment_started_at && e.payment_method !== 'crypto');
}
