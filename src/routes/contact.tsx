import { createFileRoute } from '@tanstack/react-router';
import { ContactPage,WebsiteError,WebsiteNotFound,websiteHead } from '@/features/website/site';
import { websiteQuery } from '@/lib/cms/website-query';
export const Route=createFileRoute('/contact')({loader:async({context})=>{return context.queryClient.ensureQueryData(websiteQuery);},head:()=>websiteHead('Contact CCAK','Contact the Coffee Champions Association of Kenya for membership, coffee programs, county connections and collaboration.'),component:ContactPage,errorComponent:WebsiteError,notFoundComponent:WebsiteNotFound});
