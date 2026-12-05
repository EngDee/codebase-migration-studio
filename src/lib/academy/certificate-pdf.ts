import type { Certificate } from './schema';
export async function certificatePdf(c:Certificate) {
  const [{PDFDocument,StandardFonts,rgb},{default:QRCode}]=await Promise.all([import('pdf-lib'),import('qrcode')]);
  const doc=await PDFDocument.create();const page=doc.addPage([842,595]);const font=await doc.embedFont(StandardFonts.Helvetica);const bold=await doc.embedFont(StandardFonts.HelveticaBold);
  const color=(variable:string)=>{const temporary=document.createElement('span');temporary.style.color=`var(${variable})`;document.body.append(temporary);const values=getComputedStyle(temporary).color.match(/[\d.]+/g)?.map(Number)??[0,0,0];temporary.remove();return rgb((values[0]??0)/255,(values[1]??0)/255,(values[2]??0)/255);};
  const ink=color('--coffee-deep'),green=color('--forest'),gold=color('--gold');
  const text=(value:string,y:number,size:number=16,heavy=false)=>{const safe=value.replace(/[^\x20-\x7E]/g,' ');const f=heavy?bold:font;const fitted=Math.min(size,740/Math.max(1,f.widthOfTextAtSize(safe,1)));page.drawText(safe,{x:(842-f.widthOfTextAtSize(safe,fitted))/2,y,size:fitted,font:f,color:ink});};
  page.drawRectangle({x:24,y:24,width:794,height:547,borderWidth:2,borderColor:gold});
  text('COFFEE CHAMPIONS ASSOCIATION OF KENYA',520,20,true);text('CCAK COFFEE ACADEMY',485,16,true);text('CERTIFICATE OF COMPLETION',425,30,true);text('Awarded to',385);text(c.student_name,345,30,true);text(`For successful completion of ${c.course_title}`,295,19);text(`Active attendance: ${c.final_attendance_rate}% | Issued: ${c.issue_date}`,255,14);text('David Muigai Miringu',205,18,true);text('National President, Coffee Champions Association of Kenya',180,12);
  const qr=await doc.embedPng(await QRCode.toDataURL(c.verification_url,{errorCorrectionLevel:'H',margin:1,width:200}));page.drawImage(qr,{x:680,y:75,width:85,height:85});
  page.drawLine({start:{x:330,y:168},end:{x:512,y:168},thickness:1,color:green});
  text(c.certificate_number,115,10);text(`Verification seal: ${c.signature_hash.slice(0,32)}`,92,10);text('Verify this certificate using its QR code at coffeechampions.co.ke',65,10);
  const bytes=await doc.save();return new Blob([new Uint8Array(bytes)],{type:'application/pdf'});
}
