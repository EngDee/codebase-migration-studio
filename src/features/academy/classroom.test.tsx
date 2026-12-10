import { act,cleanup,render,screen } from '@testing-library/react';
import { afterEach,beforeEach,describe,expect,it,vi } from 'vitest';
const mocks=vi.hoisted(()=>({ping:vi.fn(),data:{session:{title:'Live agronomy class',scheduled_start:'2026-12-19T06:00:00Z',scheduled_end:'2026-12-19T08:00:00Z',status:'live',slides_manifest:[],meeting_url:null,rural_audio_stream_url:null,recording_url:null},staff:false,questions:[]}}));
vi.mock('@tanstack/react-query',()=>({useSuspenseQuery:()=>({data:mocks.data}),useQueryClient:()=>({invalidateQueries:vi.fn()})}));
vi.mock('@tanstack/react-start',()=>({useServerFn:(v:unknown)=>v}));
vi.mock('@/lib/academy/academy.functions',()=>({recordSessionHeartbeat:mocks.ping,askAcademyQuestion:vi.fn(),answerAcademyQuestion:vi.fn(),evaluateAcademySession:vi.fn()}));
vi.mock('@/lib/academy/queries',()=>({academyClassQuery:()=>({})}));
vi.mock('./shared',()=>({AcademyShell:({children}:{children:React.ReactNode})=><div>{children}</div>,formatTime:(v:string)=>v,errorText:()=>''}));
import { AcademyClassroom } from './classroom';
describe('live learner telemetry',()=>{
 beforeEach(()=>{vi.useFakeTimers();vi.setSystemTime(new Date('2026-12-19T06:00:00Z'));Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});mocks.ping.mockReset().mockResolvedValue({total_active_seconds:0});});
 afterEach(()=>{cleanup();vi.useRealTimers();Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});});
 it('starts in low-data mode and sends the next heartbeat after 60 seconds',async()=>{
  render(<AcademyClassroom id="5bc39ca2-d0bd-482a-9518-f443f93d74a7"/>);
  await act(async()=>{await Promise.resolve();});
  expect(mocks.ping).toHaveBeenCalledTimes(1);
  expect(mocks.ping).toHaveBeenCalledWith({data:{id:'5bc39ca2-d0bd-482a-9518-f443f93d74a7',rural:true}});
  mocks.ping.mockResolvedValue({total_active_seconds:60});
  await act(async()=>{await vi.advanceTimersByTimeAsync(60_000);});
  expect(mocks.ping).toHaveBeenCalledTimes(2);
  expect(screen.getByText('Recorded active time: 1 minutes')).toBeInTheDocument();
 });
 it('does not send attendance when the tab is hidden or the class has ended',async()=>{
  Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});
  render(<AcademyClassroom id="5bc39ca2-d0bd-482a-9518-f443f93d74a7"/>);
  await act(async()=>{await vi.advanceTimersByTimeAsync(60_000);});
  expect(mocks.ping).not.toHaveBeenCalled();
  Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});
  vi.setSystemTime(new Date('2026-12-19T08:00:01Z'));
  await act(async()=>{await vi.advanceTimersByTimeAsync(60_000);});
  expect(mocks.ping).not.toHaveBeenCalled();
 });
});
