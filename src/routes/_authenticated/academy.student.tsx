import { createFileRoute } from '@tanstack/react-router';
import { AcademyStudent } from '@/features/academy/student';
import { academyStudentQuery } from '@/lib/academy/queries';
import { AcademyError,AcademyNotFound,academyHead } from '@/features/academy/shared';
export const Route=createFileRoute('/_authenticated/academy/student')({loader:({context})=>context.queryClient.ensureQueryData(academyStudentQuery),head:()=>academyHead('My learning','Your CCAK Academy enrolments, class timetable, attendance and verified completion certificates.',true),component:AcademyStudent,errorComponent:AcademyError,notFoundComponent:AcademyNotFound});
