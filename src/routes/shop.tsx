import { createFileRoute } from '@tanstack/react-router';
import { ShopPage,WebsiteError,WebsiteNotFound,websiteHead } from '@/features/website/site';
import { websiteQuery } from '@/lib/cms/website-query';
import { saleCatalogQuery } from '@/lib/shop/catalog-query';
export const Route=createFileRoute('/shop')({loader:async({context})=>{await context.queryClient.ensureQueryData(saleCatalogQuery);return context.queryClient.ensureQueryData(websiteQuery);},head:()=>websiteHead('Kenyan coffee marketplace','Shop Kenyan coffee and CCAK materials with trusted pricing and automatic Kenyan delivery quotes at checkout.'),component:ShopPage,errorComponent:WebsiteError,notFoundComponent:WebsiteNotFound});
