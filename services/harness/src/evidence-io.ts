import { execFile } from 'node:child_process';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { HarnessError, type PlanRequest } from './types.js';

type Observation = {width_um:number; score:number|null; physics_status:string};
export type Candidate = {widths_um:number[];predicted_mean:number|null;uncertainty:number|null;reason:string};
export async function offlineV2(command:'list_device_packs'|'suggest_v2_candidates',input:unknown,signal:AbortSignal){
  const env:NodeJS.ProcessEnv={PYTHONPATH:resolve(fileURLToPath(new URL('../../../workers/lumerical/src',import.meta.url))),PYTHONIOENCODING:'utf-8'};
  for(const k of ['PATH','Path','SystemRoot','WINDIR','TEMP','TMP','LANG'])if(process.env[k])env[k]=process.env[k];
  return new Promise<unknown>((done,fail)=>{
    const child=execFile(process.env.PYTHON_BIN||'python',['-B','-m','photonpilot_worker.cli',command],{env,signal,maxBuffer:1<<20,timeout:12000,windowsHide:true},(err,out)=>{
      try{if(!err)return done(JSON.parse(out));}catch{}
      fail(new HarnessError('OPTIMIZER_FAILED','Offline device registry or suggestion unavailable'));
    });
    child.stdin?.on('error',()=>{});
    child.stdin?.end(JSON.stringify(input));
  });
}
export type Inspection = {run_id:string; status:string; parent_run_id:string; history:Observation[]; lessons:unknown[]; metrics?:unknown; spec?:unknown; physics_status?:string; evidence_bundle?:{ gates: {gate_id:string;status:string}[] }; diagnostics?:unknown};
export type EvidenceIO = { inspect(runId:string):Promise<Inspection>; suggest(rows:Observation[],n:number):Promise<Candidate[]> };
export function createEvidenceIO(request:PlanRequest, signal:AbortSignal):EvidenceIO {
  return {
    async inspect(runId) {
      const token=process.env.HARNESS_TOKEN;
      if (!token || !request.project_id) throw new HarnessError('EVIDENCE_UNAVAILABLE','Scoped internal evidence is unavailable');
      const base=new URL(process.env.CONTROL_PLANE_URL || 'http://127.0.0.1:8080');
      if (!['http:','https:'].includes(base.protocol) || base.username || base.password) throw new HarnessError('EVIDENCE_UNAVAILABLE','Invalid control-plane endpoint');
      const path=['internal','projects',request.project_id,'plans',request.run_id,'runs',runId].map(encodeURIComponent).join('/');
      const res=await fetch(new URL('/'+path,base),{headers:{Authorization:'Bearer '+token}, signal, redirect:'error'});
      if(!res.ok) throw new HarnessError('EVIDENCE_DENIED','No authorized evidence for that run');
      const value=await res.json() as Inspection;
      if(value.run_id!==runId) throw new HarnessError('EVIDENCE_DENIED','Response identity mismatch');
      return value;
    },
    async suggest(rows,n){
      const src=resolve(fileURLToPath(new URL('../../../workers/lumerical/src',import.meta.url)));
      const bin=process.env.PYTHON_BIN || 'python';
      const clean:NodeJS.ProcessEnv={PYTHONPATH:src,PYTHONIOENCODING:'utf-8'};
      for(const k of ['PATH','Path','SystemRoot','WINDIR','TEMP','TMP','LANG'])if(process.env[k])clean[k]=process.env[k];
      const data=await new Promise<{candidates:Candidate[]}>((done,fail)=>{
        const child=execFile(bin,['-B','-m','photonpilot_worker.optimizer'],{env:clean,signal,maxBuffer:1<<20,timeout:12000,windowsHide:true},(error,stdout)=>{
          if(error){fail(new HarnessError('OPTIMIZER_FAILED','Offline width suggestion failed'));return}
          try {done(JSON.parse(stdout));} catch {fail(new HarnessError('OPTIMIZER_FAILED','Invalid optimizer response'));}
        });
        child.stdin?.on('error',()=>{});
        child.stdin?.end(JSON.stringify({history:rows,budget:n,seed:42}));
      });
      if(!Array.isArray(data.candidates)||data.candidates.length===0||data.candidates.length>n||data.candidates.some(x=>x.widths_um?.length!==1||!Number.isFinite(x.widths_um[0])||(x.widths_um[0]??0)<.3||(x.widths_um[0]??0)>10))throw new HarnessError('OPTIMIZER_FAILED','Invalid candidate bounds');
      return data.candidates;
    },
  };
}

