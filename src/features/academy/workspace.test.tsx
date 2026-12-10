import { fireEvent,render,screen,waitFor } from '@testing-library/react';
import { beforeEach,describe,expect,it,vi } from 'vitest';
const mocks=vi.hoisted(()=>({save:vi.fn(),invalidate:vi.fn(),data:{courses:[],cohorts:[],sessions:[{id:'5bc39ca2-d0bd-482a-9518-f443f93d74a7',cohort_id:'097d4818-cc97-40ad-8c49-27d517587db9',title:'Soil & Shade Systems',session_number:1,scheduled_start:'2026-12-19T06:00:00+00:00',scheduled_end:'2026-12-19T08:00:00+00:00',meeting_url:null,rural_audio_stream_url:null,recording_url:null,slides_manifest:[],status:'scheduled'}],enrollments:[],attendance:[],assignments:[],people:[]}}));
vi.mock('@tanstack/react-query',()=>({useSuspenseQuery:()=>({data:mocks.data}),useQueryClient:()=>({invalidateQueries:mocks.invalidate}),queryOptions:(v:unknown)=>v}));
vi.mock('@tanstack/react-start',()=>({useServerFn:(v:unknown)=>v}));
vi.mock('@/lib/academy/academy.functions',()=>({manageAcademy:mocks.save,excuseAcademyAttendance:vi.fn()}));
vi.mock('@/lib/academy/queries',()=>({academyWorkspaceQuery:()=>({})}));
vi.mock('./shared',()=>({AcademyShell:({children}:{children:React.ReactNode})=><div>{children}</div>,formatTime:(v:string)=>v,money:(v:number)=>String(v),errorText:(v:unknown)=>v instanceof Error?v.message:'Error'}));
vi.mock('@tanstack/react-router',()=>({Link:({children}:{children:React.ReactNode})=><span>{children}</span>}));
import { AcademyWorkspace } from './workspace';
describe('Academy session editor',()=>{
 beforeEach(()=>{mocks.save.mockReset().mockResolvedValue({id:'saved'});mocks.invalidate.mockReset().mockResolvedValue(undefined);});
 it('saves an existing offset timestamp without losing or shifting class times',async()=>{
  render(<AcademyWorkspace admin/>);
  fireEvent.click(screen.getByRole('button',{name:'Sessions'}));
  fireEvent.click(screen.getByRole('button',{name:'Edit class'}));
  const input=screen.getByLabelText('Start time (your local time)') as HTMLInputElement;
  expect(input.value).not.toBe('');
  expect(new Date(input.value).toISOString()).toBe('2026-12-19T06:00:00.000Z');
  fireEvent.submit(screen.getByRole('button',{name:'Save'}).closest('form')!);
  await waitFor(()=>expect(mocks.save).toHaveBeenCalledWith({data:{kind:'session',payload:expect.objectContaining({scheduled_start:'2026-12-19T06:00:00.000Z',scheduled_end:'2026-12-19T08:00:00.000Z'})}}));
  await waitFor(()=>expect(mocks.invalidate).toHaveBeenCalledWith({queryKey:['academy']}));
 });
});
