import { createFileRoute } from '@tanstack/react-router';
import { AboutPage,WebsiteError,WebsiteNotFound,websiteHead } from '@/features/website/site';
import { websiteQuery } from '@/lib/cms/website-query';
export const Route=createFileRoute('/about')({loader:async({context})=>{return context.queryClient.ensureQueryData(websiteQuery);},head:()=>websiteHead('About & heritage','Discover the grassroots origins of CCAK and the Ward Coffee Champions movement, training heritage, mission and National President’s address.'),component:AboutPage,errorComponent:WebsiteError,notFoundComponent:WebsiteNotFound});
