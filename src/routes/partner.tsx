import { createFileRoute } from '@tanstack/react-router';
import { ContactPage,WebsiteError,WebsiteNotFound,websiteHead } from '@/features/website/site';
import { websiteQuery } from '@/lib/cms/website-query';
export const Route=createFileRoute('/partner')({loader:({context})=>context.queryClient.ensureQueryData(websiteQuery),head:()=>websiteHead('Partner with CCAK','Connect with CCAK to discuss coffee-sector collaboration, community programs and institutional partnerships.'),component:Page,errorComponent:WebsiteError,notFoundComponent:WebsiteNotFound});
function Page(){return <ContactPage partner/>;}
