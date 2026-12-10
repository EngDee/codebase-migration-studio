import { queryOptions } from '@tanstack/react-query';
import { getWebsiteContent } from './content.functions';
export const websiteQuery = queryOptions({queryKey:['website-content'],queryFn:()=>getWebsiteContent(),staleTime:0,refetchOnWindowFocus:true});
