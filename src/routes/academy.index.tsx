import { createFileRoute } from '@tanstack/react-router';
import { AcademyCatalog } from '@/features/academy/catalog';
import { academyCatalogQuery } from '@/lib/academy/queries';
import { AcademyError,AcademyNotFound,academyHead } from '@/features/academy/shared';
export const Route=createFileRoute('/academy/')({validateSearch:(s:Record<string,unknown>):{level?:string}=>typeof s['level']==='string'?{level:s['level']}:{},loader:({context})=>context.queryClient.ensureQueryData(academyCatalogQuery),head:()=>academyHead('Coffee training in Kenya','Explore CCAK Coffee Academy courses in agronomy, coffee processing and cooperative export readiness. Learn with Kenya’s Ward Coffee Champions.'),component:Page,errorComponent:AcademyError,notFoundComponent:AcademyNotFound});
function Page(){const {level}=Route.useSearch();return <AcademyCatalog {...(level?{level}:{})}/>;}
