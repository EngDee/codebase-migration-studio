import { createFileRoute } from '@tanstack/react-router';
import { AcademyVerify } from '@/features/academy/verify';
import { academyCertificateQuery } from '@/lib/academy/queries';
import { AcademyError,AcademyNotFound,academyHead } from '@/features/academy/shared';
export const Route=createFileRoute('/academy/verify/$certId')({loader:({context,params})=>context.queryClient.ensureQueryData(academyCertificateQuery(params.certId)),head:()=>academyHead('Certificate verification','Verify a completion certificate issued by the CCAK Coffee Academy without exposing private student account details.'),component:Page,errorComponent:AcademyError,notFoundComponent:AcademyNotFound});
function Page(){return <AcademyVerify number={Route.useParams().certId}/>;}
