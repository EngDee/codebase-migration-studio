import { useSuspenseQuery } from '@tanstack/react-query';
import { ShieldCheck } from 'lucide-react';
import { academyCertificateQuery } from '@/lib/academy/queries';
import logo from '@/assets/ccak-logo.png.asset.json';
import { AcademyShell } from './shared';
export interface AcademyVerifyProps {number:string}
export function AcademyVerify({number}:AcademyVerifyProps){const {data:c}=useSuspenseQuery(academyCertificateQuery(number));return <AcademyShell><header className="academy-heading"><p className="academy-eyebrow">Public credential verification</p><h1>Verify an Academy certificate</h1></header>{c?<section className="academy-certificate"><img src={logo.url} alt="Coffee Champions Association of Kenya seal"/><ShieldCheck aria-hidden="true"/><h2>Verified certificate</h2><h3>{c.student_name}</h3><p>{c.course_title}</p><p>Issued {c.issue_date} · Active attendance {c.final_attendance_rate}%</p><p>{c.certificate_number}</p><p>David Muigai Miringu<br/>National President, Coffee Champions Association of Kenya</p><small>Verification seal: {c.signature_hash}</small></section>:<section><h2>No matching certificate</h2><p>This reference has not been issued by the CCAK Coffee Academy.</p></section>}</AcademyShell>;}
