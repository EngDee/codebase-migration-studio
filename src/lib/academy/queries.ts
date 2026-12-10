import { queryOptions } from '@tanstack/react-query';
import { getAcademyCatalog,getAcademyStudent,getAcademyClass,getAcademyWorkspace,getPublicCertificate,getAcademyNavigation } from './academy.functions';
export const academyNavigationQuery=queryOptions({queryKey:['academy','navigation'],queryFn:()=>getAcademyNavigation(),staleTime:60_000});
export const academyCatalogQuery=queryOptions({queryKey:['academy','catalog'],queryFn:()=>getAcademyCatalog(),staleTime:0,refetchInterval:30_000});
export const academyStudentQuery=queryOptions({queryKey:['academy','student'],queryFn:()=>getAcademyStudent(),staleTime:0,refetchInterval:30_000});
export const academyClassQuery=(id:string)=>queryOptions({queryKey:['academy','class',id],queryFn:()=>getAcademyClass({data:{id}}),refetchInterval:30_000});
export const academyWorkspaceQuery=(admin:boolean)=>queryOptions({queryKey:['academy','workspace',admin],queryFn:()=>getAcademyWorkspace({data:{admin}}),refetchInterval:30_000});
export const academyCertificateQuery=(number:string)=>queryOptions({queryKey:['academy','certificate',number],queryFn:()=>getPublicCertificate({data:{number}})});
