import { createFileRoute } from '@tanstack/react-router';
import { CollectionPage,WebsiteError,WebsiteNotFound,websiteHead } from '@/features/website/site';
import { websiteQuery } from '@/lib/cms/website-query';
export const Route=createFileRoute('/leadership')({validateSearch:(s:Record<string,unknown>):{q?:string;group?:string}=>({...(typeof s['q']==='string'?{q:s['q']}:{}),...(typeof s['group']==='string'?{group:s['group']}:{})}),loader:({context})=>context.queryClient.ensureQueryData(websiteQuery),head:()=>websiteHead('Leadership & governance','Explore published CCAK leadership and connect with the Coffee Champions Association of Kenya.'),component:Page,errorComponent:WebsiteError,notFoundComponent:WebsiteNotFound});
function Page(){const search=Route.useSearch();const navigate=Route.useNavigate();return <CollectionPage kind="leadership" {...search} onFilter={(q,group)=>void navigate({to:'.',search:{...(q?{q}:{}),...(group?{group}:{})},replace:true})}/>;}
