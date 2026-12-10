import { createFileRoute } from '@tanstack/react-router';
import { NewsPage,WebsiteError,WebsiteNotFound,websiteHead } from '@/features/website/site';
import { websiteQuery } from '@/lib/cms/website-query';
export const Route=createFileRoute('/news')({loader:async({context})=>{return context.queryClient.ensureQueryData(websiteQuery);},head:()=>websiteHead('Coffee newsroom','Explore Kenyan coffee-sector updates and research from trusted news and institutional sources.'),component:NewsPage,errorComponent:WebsiteError,notFoundComponent:WebsiteNotFound});
