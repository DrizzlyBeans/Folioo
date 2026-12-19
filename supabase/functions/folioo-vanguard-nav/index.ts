// Public quote for one fixed Vanguard share class; no holdings or user data.
const ORIGIN="https://drizzlybeans.github.io";
const SOURCE="https://www.vanguard.co.uk/professional/product/fund/equity/8617/ftse-global-all-cap-index-fund-gbp-acc";
const ISIN="GB00BD3RZ582", UA="FoliooNAV/1.0";
const api=Deno.env.get("SUPABASE_URL")||"", service=Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")||"";
const cors={"Access-Control-Allow-Origin":ORIGIN,"Access-Control-Allow-Headers":"apikey, authorization, content-type","Access-Control-Allow-Methods":"POST, OPTIONS","Vary":"Origin","Cache-Control":"no-store"};
function reply(status:number,body:unknown){return new Response(JSON.stringify(body),{status,headers:{...cors,"Content-Type":"application/json"}});}
function publicKey(){try{return JSON.parse(Deno.env.get("SUPABASE_PUBLISHABLE_KEYS")||"{}").default||Deno.env.get("SUPABASE_ANON_KEY")||"";}catch{return Deno.env.get("SUPABASE_ANON_KEY")||"";}}
function decode(s){return s.replace(/&(?:nbsp|amp|pound|quot|apos|lt|gt);|&#(?:x[0-9a-f]+|\d+);/gi,x=>{const t=x.slice(1,-1).toLowerCase();if(t[0]==="#"){const n=t[1]==="x"?parseInt(t.slice(2),16):Number(t.slice(1));return n>=0&&n<=0x10ffff?String.fromCodePoint(n):"";}return ({nbsp:" ",amp:"&",pound:"£",quot:'"',apos:"'",lt:"<",gt:">"})[t]||x;});}
function visible(s){return decode(s.replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/gi," ").replace(/<[^>]+>/g," ")).replace(/[\u200b\u200e\u200f\ufeff]/g,"").replace(/\s+/g," ").trim();}
function robotAllowed(txt,path){let groups=[],agents=[],rules=[],sawRule=false;for(const line of txt.split(/\r?\n/)){const l=line.split("#")[0].trim(),m=l.match(/^([^:]+):\s*(.*)$/);if(!m)continue;const k=m[1].toLowerCase(),v=m[2].trim();if(k==="user-agent"){if(sawRule){groups.push({agents,rules});agents=[];rules=[];sawRule=false;}agents.push(v.toLowerCase());}else if(k==="allow"||k==="disallow"){sawRule=true;if(v)rules.push({allow:k==="allow",v});}}if(agents.length)groups.push({agents,rules});const specific=groups.filter(g=>g.agents.some(a=>a!=="*"&&"folioonav".startsWith(a))),selected=specific.length?specific:groups.filter(g=>g.agents.includes("*"));let winner=null;for(const g of selected)for(const r of g.rules){const end=r.v.endsWith("$"),pattern=(end?r.v.slice(0,-1):r.v).split("*").map(s=>[...s].map(ch=>".+?^$()[]{}|\\".includes(ch)?"\\"+ch:ch).join("")).join(".*");if(new RegExp("^"+pattern+(end?"$":"")).test(path)){const len=r.v.replace(/[*$]/g,"").length;if(!winner||len>winner.len||len===winner.len&&r.allow)winner={len,allow:r.allow};}}return !winner||winner.allow;}
function ukParts(now=new Date()){const p=new Intl.DateTimeFormat("en-GB",{timeZone:"Europe/London",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",hourCycle:"h23"}).formatToParts(now);const get=(t:string)=>p.find(x=>x.type===t)?.value||"";return {day:get("year")+"-"+get("month")+"-"+get("day"),hour:Number(get("hour"))};}
function dateISO(s:string){const d=new Date(s+"T00:00:00Z");return /^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(+d)&&d.toISOString().slice(0,10)===s;}
function parseNav(raw:string,today:string){
  const t=visible(raw);
  if(!t.includes(ISIN)||!/FTSE Global All Cap Index Fund/i.test(t))throw Error("Fund identity not confirmed");
  let best:{date:string,nav:number}|null=null;
  for(const section of t.split(/Historical Prices/i).slice(1)){
    const table=section.match(/Date\s+NAV(?:\s+Price)?\s*\(GBP\)(.{0,4500})/i);if(!table)continue;
    for(const m of table[1].matchAll(/(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})\s*£\s*([\d,]+\.\d+)/g)){
      const month=["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"].indexOf(m[2].slice(0,3).toLowerCase())+1;
      const date=m[3]+"-"+String(month).padStart(2,"0")+"-"+m[1].padStart(2,"0"),nav=Number(m[4].replace(/,/g,""));
      if(month&&dateISO(date)&&date<=today&&Date.parse(today)-Date.parse(date)<=7*86400000&&Number.isFinite(nav)&&nav>0&&nav<100000&&(!best||date>best.date))best={date,nav};
    }
  }
  if(!best)throw Error("No recent dated GBP NAV in historical table");
  return best;
}
class SourceBlocked extends Error{}
async function getText(url:string,limit:number,accept:string,allowMissing=false){
 const r=await fetch(url,{redirect:"error",signal:AbortSignal.timeout(7500),headers:{"User-Agent":UA,Accept:accept,"Cache-Control":"no-cache"}});
 if(allowMissing&&(r.status===404||r.status===410))return "";
 if(r.status===403||r.status===429)throw new SourceBlocked("Source HTTP "+r.status);
 if(!r.ok)throw Error("Source HTTP "+r.status);
 if(!r.body)throw Error("Empty source response");
 const reader=r.body.getReader(),decoder=new TextDecoder();let size=0,result="";
 try{for(;;){const {value,done}=await reader.read();if(done)break;size+=value.byteLength;if(size>limit)throw Error("Source response too large");result+=decoder.decode(value,{stream:true});}result+=decoder.decode();}finally{await reader.cancel().catch(()=>{});}
 return result;
}
async function fetchNav(today:string){
 const u=new URL(SOURCE),robots=await getText(u.origin+"/robots.txt",512*1024,"text/plain",true);
 if(/<html\b|<!doctype\s+html/i.test(robots.slice(0,500)))throw new SourceBlocked("Source robots policy unavailable");
 if(!robotAllowed(robots,u.pathname))throw new SourceBlocked("Source policy disallows access");
 const raw=await getText(SOURCE,5*1024*1024,"text/html");
 if(/captcha|verify you are human|access denied|just a moment/i.test(raw.slice(0,1500)))throw new SourceBlocked("Source access verification required");
 return parseNav(raw,today);
}
type CacheRow={id:number,nav_gbp:number,nav_date:string,next_check:string,checked_at:string|null,status:string};
async function db(query:string,patch?:Record<string,unknown>):Promise<CacheRow[]>{
 const r=await fetch(api+"/rest/v1/folioo_vanguard_nav_cache?"+query,{method:patch?"PATCH":"GET",headers:{apikey:service,Authorization:"Bearer "+service,"Content-Type":"application/json",Prefer:"return=representation"},...(patch?{body:JSON.stringify(patch)}:{}),signal:AbortSignal.timeout(6000)});
 if(!r.ok)throw Error("NAV cache HTTP "+r.status);
 return await r.json();
}
function quote(row:CacheRow){return {isin:ISIN,currency:"GBP",nav:Number(row.nav_gbp),date:row.nav_date,source:SOURCE,status:row.status,checked_at:row.checked_at};}
async function handle(req:Request){
 if(req.method==="OPTIONS")return new Response(null,{status:204,headers:cors});
 if(req.method!=="POST")return reply(405,{message:"Method not allowed"});
 if(req.headers.get("origin")!==ORIGIN)return reply(403,{message:"Origin not allowed"});
 // This endpoint is intentionally usable without signing in: it serves one public price.
 // The project key is public; the database-backed lease is the actual upstream rate limit.
 const key=req.headers.get("apikey");
 if(!key||key!==publicKey())return reply(401,{message:"Project key required"});
 const row=(await db("id=eq.1"))[0];if(!row)throw Error("NAV cache missing");
 const now=new Date(),start=now.toISOString();
 if(Date.parse(row.next_check)>+now)return reply(200,quote(row));
 const {day,hour}=ukParts(now),minutes=hour<9?10:30;
 const lease=new Date(+now+minutes*60000).toISOString();
 // Conditional PATCH serializes refreshes across all Edge Function instances.
 const locked=(await db("id=eq.1&next_check=lte."+encodeURIComponent(start),{next_check:lease,checked_at:start,status:"checking"}))[0];
 if(!locked)return reply(200,quote((await db("id=eq.1"))[0]));
 try{
   const q=await fetchNav(day);
   if(q.date<locked.nav_date){const [retained]=await db("id=eq.1",{status:"unavailable"});return reply(200,quote(retained));}
   const [updated]=await db("id=eq.1&nav_date=lte."+q.date,{nav_gbp:q.nav,nav_date:q.date,status:"verified"});
   return reply(200,quote(updated||(await db("id=eq.1"))[0]));
 }catch(e){
   const status=e instanceof SourceBlocked?"blocked":"unavailable";
   console.warn("Vanguard quote refresh:",status,e instanceof Error?e.message:"Unknown error");
   const [retained]=await db("id=eq.1",{status,next_check:new Date(Date.now()+(status==="blocked"?60:minutes)*60000).toISOString()});return reply(200,quote(retained));
 }
}
Deno.serve(async req=>{try{return await handle(req);}catch(e){console.error("Vanguard cache request unavailable",e instanceof Error?e.message:"Unknown error");return reply(503,{message:"NAV service temporarily unavailable"});}});
