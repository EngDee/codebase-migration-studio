import { createFileRoute } from '@tanstack/react-router';
import { AcademyClassroom } from '@/features/academy/classroom';
import { academyClassQuery } from '@/lib/academy/queries';
import { AcademyError,AcademyNotFound,academyHead } from '@/features/academy/shared';
export const Route=createFileRoute('/_authenticated/academy/classroom/$sessionId')({loader:({context,params})=>context.queryClient.ensureQueryData(academyClassQuery(params.sessionId)),head:()=>academyHead('Virtual classroom','Attend your CCAK Coffee Academy class with video or low-data audio, slides and lecturer questions.',true),component:Page,errorComponent:AcademyError,notFoundComponent:AcademyNotFound});
function Page(){return <AcademyClassroom id={Route.useParams().sessionId}/>;}
