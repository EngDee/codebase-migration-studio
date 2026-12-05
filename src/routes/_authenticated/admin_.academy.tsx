import { createFileRoute } from '@tanstack/react-router';
import { AcademyWorkspace } from '@/features/academy/workspace';
import { academyWorkspaceQuery } from '@/lib/academy/queries';
import { AcademyError,AcademyNotFound,academyHead } from '@/features/academy/shared';
export const Route=createFileRoute('/_authenticated/admin_/academy')({loader:({context})=>context.queryClient.ensureQueryData(academyWorkspaceQuery(true)),head:()=>academyHead('Academy management','National administration for CCAK courses, cohorts, lecturers, classes, enrolment sponsorships and attendance.',true),component:Page,errorComponent:AcademyError,notFoundComponent:AcademyNotFound});
function Page(){return <AcademyWorkspace admin/>;}
