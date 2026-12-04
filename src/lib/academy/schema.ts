import { z } from 'zod';
import type { Tables } from '@/integrations/supabase/types';
export type Course = Tables<'academy_courses'>;
export type Cohort = Tables<'academy_cohorts'>;
export type Enrollment = Tables<'academy_enrollments'>;
export type Session = Tables<'academy_sessions'>;
export type Certificate = Tables<'academy_certificates'>;
export type Attendance = Tables<'academy_session_attendance'>;
export interface Module { title: string; description: string; learning_outcomes: string[] }
export const modulesSchema = z.array(z.object({ title: z.string().min(1).max(200), description: z.string().max(5000), learning_outcomes: z.array(z.string().max(500)).max(30) })).max(100);
export const media = z.string().max(2000).refine(v => !v || /^https:\/\//.test(v), 'Use an HTTPS address').nullable().optional();
const id = z.string().uuid().optional();
export const courseSchema = z.object({ id, slug: z.string().regex(/^[a-z0-9-]{2,100}$/), title: z.string().min(2).max(200), summary: z.string().min(2).max(1000), description: z.string().max(10000), modules: modulesSchema, price_kes: z.number().int().min(0).max(1000000), level: z.enum(['beginner','intermediate','advanced','all_levels']), duration_weeks: z.number().int().min(1).max(104), thumbnail_url: media, status: z.enum(['draft','published','archived']) });
export const cohortSchema = z.object({ id, course_id: z.string().uuid(), name: z.string().min(2).max(200), start_date: z.string().date(), end_date: z.string().date(), max_students: z.number().int().min(1).max(10000), status: z.enum(['enrolling','in_progress','completed']) }).refine(c=>c.end_date >= c.start_date,'End date must follow start date');
export const sessionSchema = z.object({ id, cohort_id: z.string().uuid(), title: z.string().min(2).max(200), session_number: z.number().int().min(1), scheduled_start: z.string().datetime({offset:true}), scheduled_end: z.string().datetime({offset:true}), meeting_url: media, rural_audio_stream_url: media, recording_url: media, slides_manifest: z.array(z.object({title:z.string().max(200),url:z.string().url().refine(v=>v.startsWith('https://'))})).max(100), status: z.enum(['scheduled','live','completed','cancelled']) }).refine(s=>Date.parse(s.scheduled_end)>Date.parse(s.scheduled_start),'End time must follow start time');
export const manageSchema = z.discriminatedUnion('kind', [z.object({kind:z.literal('course'),payload:courseSchema}),z.object({kind:z.literal('cohort'),payload:cohortSchema}),z.object({kind:z.literal('session'),payload:sessionSchema}),z.object({kind:z.literal('assignment'),payload:z.object({cohort_id:z.string().uuid(),lecturer_id:z.string().uuid(),role:z.enum(['lead_instructor','assistant','guest_expert'])})}),z.object({kind:z.literal('remove_assignment'),payload:z.object({id:z.string().uuid()})}),z.object({kind:z.literal('sponsor'),payload:z.object({id:z.string().uuid(),reason:z.string().min(5).max(1000)})})]);
export interface Workspace { courses: Course[]; cohorts: Cohort[]; sessions: Session[]; enrollments: (Enrollment & {full_name:string|null;email:string|null})[]; attendance: Attendance[]; assignments: (Tables<'academy_lecturer_assignments'> & {full_name:string|null})[]; people: {id:string;full_name:string|null;email:string|null}[] }
