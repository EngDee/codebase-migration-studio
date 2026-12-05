import { createFileRoute,notFound } from '@tanstack/react-router';
import { AcademyCourse } from '@/features/academy/catalog';
import { academyCatalogQuery } from '@/lib/academy/queries';
import { AcademyError,AcademyNotFound,academyHead } from '@/features/academy/shared';
export const Route=createFileRoute('/academy/$slug')({loader:async({context,params})=>{const catalog=await context.queryClient.ensureQueryData(academyCatalogQuery);const course=catalog.courses.find(c=>c.slug===params.slug);if(!course)throw notFound();return course;},head:({loaderData})=>academyHead(loaderData?.title??'Course unavailable',loaderData?.summary??'CCAK Coffee Academy course syllabus and enrolment.'),component:Page,errorComponent:AcademyError,notFoundComponent:AcademyNotFound});
function Page(){return <AcademyCourse slug={Route.useParams().slug}/>;}
