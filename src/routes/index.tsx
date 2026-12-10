import { createFileRoute } from '@tanstack/react-router';
import { WebsiteHome, WebsiteError, WebsiteNotFound, websiteHead } from '@/features/website/site';
import { websiteQuery } from '@/lib/cms/website-query';
export const Route=createFileRoute('/')({loader:({context})=>context.queryClient.ensureQueryData(websiteQuery),head:()=>websiteHead('Coffee Champions Association of Kenya','Discover Kenya’s Ward Coffee Champions movement. Explore CCAK membership, leadership, coffee programs, training, resources and the marketplace.'),component:WebsiteHome,errorComponent:WebsiteError,notFoundComponent:WebsiteNotFound});
