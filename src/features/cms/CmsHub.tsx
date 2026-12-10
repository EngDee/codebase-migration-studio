import { forwardRef, useEffect, useState, type HTMLAttributes, type FormEvent } from 'react';
import { useServerFn } from '@tanstack/react-start';
import { Plus, Pencil, Trash2, RefreshCw, Search, Megaphone, Users, Sprout, ShoppingBag, FileText, Images, Settings, Upload, ExternalLink, Save } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { supabase } from '@/integrations/supabase/client';
import { copyGroups, siteCopy } from '@/lib/cms/site-copy';
import { cn } from '@/lib/utils';
import { getAdminContent, saveWebsiteContent, deleteWebsiteContent } from '@/lib/cms/content.functions';
import { modules, type CmsModule, type CmsRecord, type CmsContent, type CmsValue, stringDetail } from '@/lib/cms/schema';

interface Field { key: string; label: string; type?: 'textarea' | 'number' | 'email' | 'boolean' | 'image' | 'document'; options?: string[]; required?: boolean }
const sections = {
 site_notices: { label: 'Notices', singular: 'notice', icon: Megaphone, fields: [{key:'message',label:'Notice message',type:'textarea',required:true},{key:'priority',label:'Priority',options:['info','warning','urgent']},{key:'action_label',label:'Link text'},{key:'action_url',label:'Link address'}] },
 leadership_profiles: { label: 'Leadership', singular: 'leader', icon: Users, fields: [{key:'constitutional_title',label:'Leadership position',required:true},{key:'role_category',label:'Group',options:['national_executive','national_board','county_director','patron']},{key:'biography',label:'Autobiography',type:'textarea',required:true},{key:'image_url',label:'Portrait',type:'image'},{key:'email',label:'Public email',type:'email'},{key:'phone',label:'Public phone'}] },
 site_programs: { label: 'Programs & activities', singular: 'program or activity', icon: Sprout, fields: [{key:'code',label:'Short code'},{key:'tagline',label:'Tagline'},{key:'summary',label:'Description',type:'textarea',required:true},{key:'image_url',label:'Cover photo',type:'image'},{key:'status',label:'Program status',options:['active','upcoming','completed']},{key:'is_featured',label:'Featured',type:'boolean'}] },
 shop_products: { label: 'Items for sale', singular: 'shop item', icon: ShoppingBag, fields: [{key:'tag',label:'Category',required:true},{key:'price_kes',label:'Price (KES)',type:'number',required:true},{key:'is_physical',label:'Physical item — delivery required',type:'boolean'},{key:'quantity_description',label:'Quantity description',required:true},{key:'unit_weight_grams',label:'Weight per item (grams)',type:'number'},{key:'image_url',label:'Product photo',type:'image'},{key:'stock_status',label:'Availability',options:['in_stock','low_stock','out_of_stock']}] },
 site_documents: { label: 'Documents', singular: 'document', icon: FileText, fields: [{key:'description',label:'Description',type:'textarea'},{key:'category',label:'Category',options:['constitution','agronomy','market_report','policy_brief','annual_report','other']},{key:'file_path',label:'PDF document',type:'document',required:true},{key:'access_level',label:'Who can download?',options:['public','members_only']},{key:'publication_date',label:'Publication date'}] },
 site_gallery: { label: 'Photos & gallery', singular: 'photo', icon: Images, fields: [{key:'caption',label:'Caption',type:'textarea'},{key:'album_name',label:'Album name'},{key:'image_url',label:'Photo',type:'image',required:true},{key:'is_homepage_featured',label:'Show on homepage',type:'boolean'}] },
 site_settings: { label: 'Website pages & appearance', singular: 'website settings', icon: Settings, fields: Object.entries(siteCopy).map(([key,value]) => ({key,label:key.replace(/_/g,' '),type:typeof value==='boolean'?'boolean':key.endsWith('_image_url')?'image':key.includes('_url')?'text':'textarea'} as Field)) },
} satisfies Record<CmsModule, {label:string;singular:string;icon:typeof Settings;fields:Field[]}>;
const readable = (value:string) => value.replace(/_/g,' ').replace(/^./,c=>c.toUpperCase());
function defaults(module:CmsModule): Record<string,CmsValue> {
 const fields:Field[] = sections[module].fields;
 const details:Record<string,CmsValue> = {};
 for (const field of fields) details[field.key] = module==='site_settings' ? (siteCopy as Record<string,CmsValue>)[field.key] ?? '' : field.type==='boolean' ? ['is_physical','is_homepage_featured'].includes(field.key) : field.type==='number' ? null : field.options?.[0] ?? '';
 return details;
}
export interface CmsHubProps extends HTMLAttributes<HTMLDivElement> {}
export const CmsHub = forwardRef<HTMLDivElement,CmsHubProps>(function CmsHub({className,...props},ref) {
 const [content,setContent]=useState<CmsContent|null>(null);
 const [module,setModule]=useState<CmsModule>('site_notices');
 const [search,setSearch]=useState(''); const [filter,setFilter]=useState('all');
 const [error,setError]=useState(''); const [notice,setNotice]=useState(''); const [loading,setLoading]=useState(false);
 const [editing,setEditing]=useState<CmsRecord|null>(null); const [deleting,setDeleting]=useState<CmsRecord|null>(null);
 const [busy,setBusy]=useState(false);
 const fetchContent=useServerFn(getAdminContent); const save=useServerFn(saveWebsiteContent); const remove=useServerFn(deleteWebsiteContent);
 const load=async()=>{setLoading(true);setError('');try {setContent(await fetchContent());}catch(e){setError(e instanceof Error?e.message:'Could not load content.');}finally{setLoading(false);}};
 useEffect(()=>{void load();},[]);
 const records=(content?.[module]??[]).filter(r=>r.title.toLowerCase().includes(search.toLowerCase())&&(filter==='all'||r.is_active===(filter==='published')));
 const select=(value:CmsModule)=>{setModule(value);setSearch('');setFilter('all');setNotice('');};
 const start=()=>setEditing({id:'',title:module==='site_settings'?'Website settings':'',details:defaults(module),is_active:false,display_order:content?.[module].length??0,starts_at:null,expires_at:null,updated_at:''});
 const onSave=async(record:CmsRecord)=>{setBusy(true);setError('');try {await save({data:{module,...record,...(!record.id?{id:undefined}: {})}});setEditing(null);setNotice(record.is_active?'Published on the website.':'Draft saved.');await load();}catch(e){setError(e instanceof Error?e.message:'Changes were not saved.');}finally{setBusy(false);}};
 const onDelete=async()=>{if(!deleting)return;setBusy(true);try{await remove({data:{module,id:deleting.id,updated_at:deleting.updated_at}});setDeleting(null);setNotice('Item deleted.');await load();}catch(e){setError(e instanceof Error?e.message:'Not deleted.');}finally{setBusy(false);}};
 return <div ref={ref} className={cn('cms-hub',className)} {...props}>
  <div className="cms-heading"><div><p className="eyebrow">Website content</p><h2>Website CMS</h2></div><Button asChild variant="outline"><a href="/" target="_blank" rel="noreferrer"><ExternalLink/>View website</a></Button></div>
  <div className="cms-sections" role="tablist" aria-label="Content sections">{modules.map(m=>{const Icon=sections[m].icon;return <Button key={m} role="tab" aria-selected={m===module} variant={m===module?'default':'outline'} className={m===module?'cms-selected':''} onClick={()=>select(m)}><Icon/><span>{sections[m].label}</span><small>{content?.[m].length??'—'}</small></Button>;})}</div>
  <div className="cms-toolbar"><h3>{sections[module].label}</h3><Button variant="ghost" size="icon" title="Refresh content" aria-label="Refresh content" disabled={loading} onClick={load}><RefreshCw/></Button><Button onClick={start} disabled={!content||loading||(module==='site_settings'&&(content?.site_settings.length??0)>0)}><Plus/>Add {sections[module].singular}</Button></div>
  <div className="cms-search"><label><Search/><input aria-label="Search content" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search by title"/></label><select aria-label="Publication filter" value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">All content</option><option value="published">Published</option><option value="draft">Drafts</option></select></div>
  {notice&&<p className="cms-success" role="status">{notice}</p>}{error&&!editing&&!deleting&&<p role="alert" className="cms-error">{error}</p>}
  {loading&&!content?<p role="status">Loading your content…</p>:records.length===0?<div className="cms-empty"><sections.site_documents.icon/><h3>{search?'No matching items':'No '+sections[module].label.toLowerCase()+' yet'}</h3></div>:<div className="cms-list">{records.map(record=><article key={record.id} className="cms-row">{stringDetail(record,'image_url')&&<img src={stringDetail(record,'image_url')} alt=""/>}<div className="cms-row-copy"><h4>{record.title}</h4><p>{module==='shop_products'?`KES ${record.details['price_kes']} · ${stringDetail(record,'quantity_description')}`:stringDetail(record,'constitutional_title')||stringDetail(record,'tagline')||stringDetail(record,'album_name')||stringDetail(record,'support_email')}</p><small>{record.is_active?'Published':'Draft'}{record.starts_at?' · Scheduled '+new Date(record.starts_at).toLocaleDateString():''} · Order {record.display_order}</small></div><Button variant="outline" onClick={()=>{setError('');setEditing(record);}}><Pencil/>Edit</Button>{module!=='site_settings'&&<Button variant="ghost" size="icon" title={'Delete '+record.title} aria-label={'Delete '+record.title} onClick={()=>{setError('');setDeleting(record);}}><Trash2/></Button>}</article>)}</div>}
  <Dialog open={!!editing} onOpenChange={open=>{if(!open&&!busy)setEditing(null);}}><DialogContent className="cms-dialog"><DialogTitle>{editing?.id?'Edit':'Add'} {sections[module].singular}</DialogTitle><DialogDescription>{editing?.is_active?'Published':'Draft'}</DialogDescription>{editing&&<ContentEditor key={module+editing.id} module={module} record={editing} busy={busy} error={error} onSave={onSave}/>}</DialogContent></Dialog>
  <Dialog open={!!deleting} onOpenChange={open=>{if(!open&&!busy)setDeleting(null);}}><DialogContent className="cms-dialog"><DialogTitle>Delete {deleting?.title}?</DialogTitle><DialogDescription>This removes this item from the website. Existing purchases and payment records are unchanged.</DialogDescription>{error&&<p role="alert">{error}</p>}<div className="cms-actions"><Button variant="outline" disabled={busy} onClick={()=>setDeleting(null)}>Cancel</Button><Button variant="destructive" disabled={busy} onClick={onDelete}><Trash2/>{busy?'Deleting…':'Delete item'}</Button></div></DialogContent></Dialog>
 </div>;
});
interface ContentEditorProps { module:CmsModule;record:CmsRecord;busy:boolean;error:string;onSave:(record:CmsRecord)=>Promise<void> }
function ContentEditor({module,record,busy,error,onSave}:ContentEditorProps) {
 const [draft,setDraft]=useState(record);const [uploading,setUploading]=useState(false);const [uploadError,setUploadError]=useState('');
 const detail=(key:string,value:CmsValue)=>setDraft(d=>({...d,details:{...d.details,[key]:value}}));
 const [copyGroup,setCopyGroup]=useState(Object.keys(copyGroups)[0] ?? "");
 const fields:Field[]=sections[module].fields.filter(field=>module!=="site_settings" || copyGroups[copyGroup]?.includes(field.key as keyof typeof siteCopy));
 const upload=async(file:File|undefined,field:Field)=>{if(!file)return;setUploadError('');const document=field.type==='document';
  if(!(document?file.type==='application/pdf':['image/jpeg','image/png','image/webp'].includes(file.type))||file.size>(document?20:10)*1024*1024){setUploadError(document?'Choose a PDF smaller than 20 MB.':'Choose a JPG, PNG or WebP smaller than 10 MB.');return;}
  setUploading(true);const bucket=document?'website-documents':'website-media';const path=`${module}/${crypto.randomUUID()}.${document?'pdf':file.type.split('/')[1]}`;
  try{const result=await supabase.storage.from(bucket).upload(path,file,{contentType:file.type,upsert:false});if(result.error)throw new Error('Upload failed. Please try again.');const signed=await supabase.storage.from(bucket).createSignedUrl(path,3600);if(signed.error)throw new Error('File uploaded, but preview is unavailable.');
   setDraft(d=>({...d,details:{...d.details,...(document?{file_path:path,filename:file.name}:{[field.key]:signed.data.signedUrl,image_path:path})}}));
  }catch(e){setUploadError(e instanceof Error?e.message:'Upload failed.');}finally{setUploading(false);}
 };
 const submit=(e:FormEvent)=>{e.preventDefault();void onSave(draft);};
 const dateValue=(v:string|null)=>v?new Date(new Date(v).getTime()-new Date(v).getTimezoneOffset()*60000).toISOString().slice(0,16):'';
 return <form className="cms-editor portal-form" onSubmit={submit}>
  <label>{module==='leadership_profiles'?'Full name':module==='shop_products'?'Product name':'Title'}<input required minLength={2} maxLength={200} value={draft.title} onChange={e=>setDraft({...draft,title:e.target.value})}/></label>
  {module==='site_settings'&&<><p>Empty text stays empty. Switch sections off to hide them. Impact and quotes require real, approved evidence.</p><div className="cms-copy-tabs">{Object.keys(copyGroups).map(group=><Button key={group} type="button" variant={group===copyGroup?'default':'outline'} onClick={()=>setCopyGroup(group)}>{group}</Button>)}</div></>}
   {fields.map(field=><div key={field.key} className={field.type==='boolean'?'cms-switch-field':'cms-field'}>
    {field.type==='boolean'?<label className="cms-switch"><Switch checked={draft.details[field.key]===true} onCheckedChange={value=>detail(field.key,value)}/>{field.label}</label>:
     field.type==='image'||field.type==='document'?<div><span className="cms-field-label">{field.label}</span><label className="cms-upload" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(!busy&&!uploading)void upload(e.dataTransfer.files[0],field);}}><Upload/><span>{uploading?'Uploading…':'Choose or drop '+(field.type==='document'?'a PDF':'a photo')}</span><input aria-label={field.label} type="file" accept={field.type==='document'?'application/pdf':'image/jpeg,image/png,image/webp'} disabled={busy||uploading} onChange={e=>void upload(e.target.files?.[0],field)}/></label>{field.type==='image'&&typeof draft.details[field.key]==='string'&&draft.details[field.key]&&<img className="cms-image-preview" src={String(draft.details[field.key])} alt="Photo preview"/>}{field.type==='document'&&<p>{String(draft.details['filename']??'')}</p>}</div>:
     <label>{field.label}{field.type==='textarea'?<textarea rows={5} maxLength={10000} required={field.required} value={String(draft.details[field.key]??'')} onChange={e=>detail(field.key,e.target.value)}/>:field.options?<select value={String(draft.details[field.key]??field.options[0])} onChange={e=>detail(field.key,e.target.value)}>{field.options.map(o=><option key={o} value={o}>{readable(o)}</option>)}</select>:<input type={field.type??(field.key==='publication_date'?'date':'text')} min={field.type==='number'?1:undefined} step={field.key==='unit_weight_grams'?'any':1} required={field.required||(field.key==='unit_weight_grams'&&draft.details['is_physical']===true)} value={String(draft.details[field.key]??'')} onChange={e=>detail(field.key,field.type==='number'?(e.target.value?Number(e.target.value):null):e.target.value)}/>}</label>}
  </div>)}
  <div className="cms-editor-meta"><label className="cms-switch"><Switch checked={draft.is_active} onCheckedChange={is_active=>setDraft({...draft,is_active})}/>Published on website</label><label>Display order<input type="number" min={0} max={10000} value={draft.display_order} onChange={e=>setDraft({...draft,display_order:Number(e.target.value)})}/></label>{module!=='site_settings'&&<><label>Start date & time (optional)<input type="datetime-local" value={dateValue(draft.starts_at)} onChange={e=>setDraft({...draft,starts_at:e.target.value?new Date(e.target.value).toISOString():null})}/></label><label>End date & time (optional)<input type="datetime-local" value={dateValue(draft.expires_at)} onChange={e=>setDraft({...draft,expires_at:e.target.value?new Date(e.target.value).toISOString():null})}/></label></>}</div>
  {(error||uploadError)&&<p className="cms-error" role="alert">{uploadError||error}</p>}
  <div className="cms-sticky-save"><Button type="submit" disabled={busy||uploading}><Save/>{busy?'Saving…':draft.is_active?'Save & publish':'Save draft'}</Button></div>
 </form>;
}
