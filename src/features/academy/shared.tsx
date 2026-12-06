import { Link,useRouter,type ErrorComponentProps } from '@tanstack/react-router';
import { forwardRef,type HTMLAttributes } from 'react';
import { Button } from '@/components/ui/button';
import { useAccount } from '@/hooks/use-account';
import logo from '@/assets/ccak-logo.png.asset.json';
import { cn } from '@/lib/utils';
import './academy.css';
export interface AcademyShellProps extends HTMLAttributes<HTMLDivElement> {}
export const AcademyShell=forwardRef<HTMLDivElement,AcademyShellProps>(function AcademyShell({children,className,...props},ref){const {data:account}=useAccount();return <div ref={ref} className={cn('academy-app',className)} {...props}><header className="academy-top"><Link to="/academy" className="academy-brand"><img src={logo.url} alt="CCAK seal"/><span>CCAK<br/>Coffee Academy</span></Link><nav aria-label="Academy"><Button asChild variant="ghost"><Link to="/academy">Courses</Link></Button><Button asChild variant="ghost"><Link to="/academy/student">My learning</Link></Button><Button asChild variant="ghost"><Link to="/academy/lecturer">Lecturer portal</Link></Button><Button asChild variant="outline"><Link to={account?'/membership':'/auth'}>{account?'My account':'Sign in'}</Link></Button><Button asChild variant="ghost"><Link to="/">CCAK website</Link></Button></nav></header><main className="academy-main">{children}</main></div>;});
export type AcademyErrorProps=ErrorComponentProps;
export function AcademyError({error}:AcademyErrorProps){const router=useRouter();return <AcademyShell><h1>Academy unavailable</h1><p role="alert">{error instanceof Error?error.message:'The Academy page could not be loaded.'}</p><Button onClick={()=>router.invalidate()}>Try again</Button></AcademyShell>;}
export function AcademyNotFound(){return <AcademyShell><h1>Not found</h1><Button asChild><Link to="/academy">Browse courses</Link></Button></AcademyShell>;}
export function academyHead(title:string,description:string,privatePage=false){return {meta:[{title:`${title} — CCAK Coffee Academy`},{name:'description',content:description},{property:'og:title',content:`${title} — CCAK Coffee Academy`},{property:'og:description',content:description},{property:'og:type',content:'website'},{name:'twitter:card',content:'summary'},...(privatePage?[{name:'robots',content:'noindex'}]:[])]};}
export const money=(n:number)=>`KES ${n.toLocaleString('en-KE')}`;
export const formatTime=(s:string)=>new Date(s).toLocaleString('en-KE',{timeZone:'Africa/Nairobi',dateStyle:'medium',timeStyle:'short'});
export const errorText=(e:unknown)=>e instanceof Error?e.message:'This action could not be saved. Please try again.';
