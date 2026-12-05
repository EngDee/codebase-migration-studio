import { createFileRoute } from '@tanstack/react-router';
import { AcademyWorkspace } from '@/features/academy/workspace';
import { academyWorkspaceQuery } from '@/lib/academy/queries';
import { AcademyError,AcademyNotFound,academyHead } from '@/features/academy/shared';
export const Route=createFileRoute('/_authenticated/academy/lecturer')({loader:({context})=>context.queryClient.ensureQueryData(academyWorkspaceQuery(false)),head:()=>academyHead('Lecturer portal','Manage your assigned CCAK Academy cohorts, teaching sessions, learner rosters and attendance reviews.',true),component:Page,errorComponent:AcademyError,notFoundComponent:AcademyNotFound});
function Page(){return <AcademyWorkspace admin={false}/>;}
