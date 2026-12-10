import { describe, expect, it } from 'vitest';
import { attendanceCredit, attendanceRate, certificateEligible, classroomOpen, paidAccess } from './rules';
import { cohortSchema, courseSchema, sessionSchema } from './schema';

const START = '2026-12-19T06:00:00.000Z';
const END = '2026-12-19T08:00:00.000Z';

const verifiedPayment = {
  payment_status: 'paid',
  payment_environment: 'production',
  verification_checked_at: '2026-12-06T03:00:00.000Z',
};

const validCourse = {
  slug: 'coffee-agronomy',
  title: 'Coffee Agronomy',
  summary: 'Practical coffee production for Kenyan farmers.',
  description: 'Soil, canopy, pest and harvest management.',
  modules: [{ title: 'Soil health', description: 'Test and improve soil.', learning_outcomes: ['Read a soil test'] }],
  price_kes: 4500,
  level: 'beginner' as const,
  duration_weeks: 6,
  thumbnail_url: null,
  status: 'published' as const,
};

const validCohort = {
  course_id: '7bb0de54-c95c-4270-bfb4-f0af8a2f2ce3',
  name: 'Cohort 2026-B',
  start_date: '2026-12-14',
  end_date: '2027-01-25',
  max_students: 50,
  status: 'enrolling' as const,
};

const validSession = {
  cohort_id: '097d4818-cc97-40ad-8c49-27d517587db9',
  title: 'Soil & Shade Systems',
  session_number: 1,
  scheduled_start: START,
  scheduled_end: END,
  meeting_url: 'https://meet.jit.si/ccak-example',
  rural_audio_stream_url: null,
  recording_url: null,
  slides_manifest: [{ title: 'Objectives', url: 'https://coffeechampions.co.ke/academy/slides/objectives.svg' }],
  status: 'scheduled' as const,
};

describe('attendance and certification', () => {
  it('allows certification at exactly 80.00% attendance', () => {
    expect(attendanceRate(5_760, 7_200)).toBe(80);
    expect(certificateEligible(80, true, true)).toBe(true);
  });

  it('rejects certification at 79.99% attendance', () => {
    expect(attendanceRate(5_759.28, 7_200)).toBe(79.99);
    expect(certificateEligible(79.99, true, true)).toBe(false);
  });

  it('caps attendance at the completed session duration', () => {
    expect(attendanceRate(9_000, 7_200)).toBe(100);
  });
});

describe('heartbeat telemetry', () => {
  it('credits a 60-second heartbeat', () => {
    expect(attendanceCredit(60)).toBe(60);
  });

  it('rejects heartbeats outside the accepted elapsed range', () => {
    expect(attendanceCredit(54)).toBe(0);
    expect(attendanceCredit(91)).toBe(0);
  });

  it('caps a heartbeat to the remaining session duration', () => {
    expect(attendanceCredit(60, 30)).toBe(30);
  });
});

describe('classroom access window', () => {
  it('opens exactly 15 minutes before the scheduled start', () => {
    expect(classroomOpen(START, END, Date.parse(START) - 15 * 60_000)).toBe(true);
    expect(classroomOpen(START, END, Date.parse(START) - 15 * 60_000 - 1)).toBe(false);
  });

  it('closes exactly 30 minutes after the scheduled end', () => {
    expect(classroomOpen(START, END, Date.parse(END) + 30 * 60_000)).toBe(true);
    expect(classroomOpen(START, END, Date.parse(END) + 30 * 60_000 + 1)).toBe(false);
  });
});

describe('verified payment access', () => {
  it('locks pending and failed enrolments', () => {
    expect(paidAccess({ ...verifiedPayment, payment_status: 'pending' })).toBe(false);
    expect(paidAccess({ ...verifiedPayment, payment_status: 'failed' })).toBe(false);
  });

  it('unlocks verified production payments and authorised exemptions', () => {
    expect(paidAccess(verifiedPayment)).toBe(true);
    expect(paidAccess({ payment_status: 'exempt', payment_environment: 'unknown', verification_checked_at: null })).toBe(true);
  });

  it('does not unlock sandbox or unverified payments', () => {
    expect(paidAccess({ ...verifiedPayment, payment_environment: 'sandbox' })).toBe(false);
    expect(paidAccess({ ...verifiedPayment, verification_checked_at: null })).toBe(false);
  });
});

describe('Academy editor schemas', () => {
  it('accepts a valid published course and rejects an unknown publication state', () => {
    expect(courseSchema.safeParse(validCourse).success).toBe(true);
    expect(courseSchema.safeParse({ ...validCourse, status: 'demo' }).success).toBe(false);
  });

  it('accepts a valid cohort and rejects an end date before its start', () => {
    expect(cohortSchema.safeParse(validCohort).success).toBe(true);
    expect(cohortSchema.safeParse({ ...validCohort, end_date: '2026-12-01' }).success).toBe(false);
  });

  it('accepts a valid session and rejects insecure slides or reversed times', () => {
    expect(sessionSchema.safeParse(validSession).success).toBe(true);
    expect(sessionSchema.safeParse({ ...validSession, slides_manifest: [{ title: 'Unsafe', url: 'http://example.com/slide.svg' }] }).success).toBe(false);
    expect(sessionSchema.safeParse({ ...validSession, scheduled_end: START }).success).toBe(false);
  });
});

describe('final LMS eligibility guards', () => {
  it('never rounds attendance below the threshold up to certification', () => {
    expect(attendanceRate(5_759.99, 7_200)).toBe(79.99);
    expect(certificateEligible(attendanceRate(5_759.99, 7_200), true, true)).toBe(false);
  });
  it('requires a completed cohort and authorised access for certificates', () => {
    expect(certificateEligible(100, false, true)).toBe(false);
    expect(certificateEligible(100, true, false)).toBe(false);
    expect(certificateEligible(NaN, true, true)).toBe(false);
  });
  it('denies learning access to a dropped paid enrolment', () => {
    expect(paidAccess({...verifiedPayment, status:'dropped'})).toBe(false);
    expect(paidAccess({...verifiedPayment, status:'active'})).toBe(true);
  });
});
