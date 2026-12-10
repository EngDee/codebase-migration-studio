import { createFileRoute } from '@tanstack/react-router';
import { DocumentsPage,WebsiteError,WebsiteNotFound,websiteHead } from '@/features/website/site';
import { websiteQuery } from '@/lib/cms/website-query';
export const Route=createFileRoute('/documents')({validateSearch:(s:Record<string,unknown>):{q?:string}=>typeof s['q']==='string'?{q:s['q']}:{},loader:({context})=>context.queryClient.ensureQueryData(websiteQuery),head:()=>websiteHead('Documents & publications','Explore CCAK official publications, practical coffee guides and protected member documents.'),component:Page,errorComponent:WebsiteError,notFoundComponent:WebsiteNotFound});
function Page(){const search=Route.useSearch();const navigate=Route.useNavigate();return <DocumentsPage {...search} onSearch={q=>void navigate({to:'.',search:q?{q}:{},replace:true})}/>;}
