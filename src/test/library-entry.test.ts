import { readFileSync,readdirSync } from 'node:fs';
import { describe,expect,it } from 'vitest';
const entry=readFileSync('src/index.ts','utf8');
describe('local library entry wiring',()=>{
 it('exports each authored UI module including its public providers',()=>{
  for(const file of readdirSync('src/components/ui').filter(f=>f.endsWith('.tsx'))){
   expect(entry).toContain(`from "./components/ui/${file.slice(0,-4)}"`);
  }
  expect(entry).toContain('TooltipProvider');
  expect(entry).toContain('SidebarProvider');
 });
 it('loads the canonical Tailwind token mapping and points extraction at the component entry',()=>{
  expect(entry).toContain('import "./styles.css"');
  expect(readFileSync('.lovable/sources.yaml','utf8')).toContain('file: src/index.ts');
 });
});
