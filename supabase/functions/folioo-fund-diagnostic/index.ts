const ORIGIN="https://drizzlybeans.github.io";
const cors={"Access-Control-Allow-Origin":ORIGIN,"Access-Control-Allow-Headers":"authorization, apikey, content-type","Access-Control-Allow-Methods":"POST, OPTIONS","Vary":"Origin","Cache-Control":"no-store"};
const funds=new Set(["GB00B0CNH163","GB00B0CNH387","GB00B5B71Q71","GB00B4PQW151"]);
function reply(status:number,body:unknown){return new Response(JSON.stringify(body),{status,headers:{...cors,"Content-Type":"application/json"}});}
function publicKey(){try{return JSON.parse(Deno.env.get("SUPABASE_PUBLISHABLE_KEYS")||"{}").default||Deno.env.get("SUPABASE_ANON_KEY")||"";}catch{return Deno.env.get("SUPABASE_ANON_KEY")||"";}}
async function provider(path:string,token:string,params:Record<string,string>={}){
 const url=new URL("https://eodhd.com/api/"+path);url.search=new URLSearchParams({...params,api_token:token,fmt:"json"}).toString();
 let r:Response;try{r=await fetch(url,{signal:AbortSignal.timeout(12000),redirect:"error",headers:{Accept:"application/json"}});}catch{throw Error("Provider connection failed or timed out");}
 if(!r.ok)throw Error("EODHD HTTP "+r.status+(r.status===401||r.status===403?" — check token and plan permissions":r.status===429?" — request limit reached":""));
 try{return await r.json();}catch{throw Error("Provider did not return JSON");}
}
async function handle(req:Request){
 if(req.method==="OPTIONS")return new Response(null,{status:204,headers:cors});
 if(req.method!=="POST")return reply(405,{message:"Method not allowed"});
 if(req.headers.get("origin")!==ORIGIN)return reply(403,{message:"Origin not allowed"});
 const auth=req.headers.get("authorization")||"";
 if(!auth.startsWith("Bearer "))return reply(401,{message:"Sign in to Folioo first"});
 const user=await fetch(Deno.env.get("SUPABASE_URL")+"/auth/v1/user",{headers:{apikey:publicKey(),Authorization:auth},signal:AbortSignal.timeout(8000)});
 if(!user.ok)return reply(401,{message:"Folioo session expired; sign in again"});
 const u=await user.json();if(!u.id||u.is_anonymous)return reply(403,{message:"Registered Folioo account required"});
 let b;try{const raw=await req.text();if(raw.length>512)return reply(400,{message:"Invalid request"});b=JSON.parse(raw);}catch{return reply(400,{message:"Invalid request"});}
 const approved=Deno.env.get("EODHD_FOLIOO_APPROVED")==="true";
 if(b?.status===true)return reply(200,{active:true,approved});
 if(b?.mode==="quote"&&!approved)return reply(403,{message:"Shared application pricing awaits provider licensing approval"});
 if(!funds.has(b?.isin)||typeof b?.token!=="string"||! /^[A-Za-z0-9._-]{4,160}$/.test(b.token))return reply(400,{message:"Invalid fund or API token"});
 const isin=b.isin,token=b.token;
 let symbol:string,hit:Record<string,unknown>;
 if(b.mode==="quote"){
   // Exact ISIN, exchange and currency verified by the successful coverage test.
   const currencies:Record<string,string>={"GB00B0CNH163":"GBX","GB00B0CNH387":"GBX","GB00B5B71Q71":"GBP","GB00B4PQW151":"GBP"};
   symbol=isin+".EUFUND";hit={Currency:currencies[isin]};
 }else{
 let hits;
 try{hits=await provider("search/"+isin,token,{type:"fund",limit:"50"});}catch(e){return reply(502,{message:e instanceof Error?e.message:"Search failed"});}
 if(!Array.isArray(hits))return reply(422,{message:"Provider returned no searchable fund list"});
 const exact=hits.filter(x=>x?.ISIN===isin&&String(x.Type).toLowerCase()==="fund");
 const unique=new Map<string,Record<string,unknown>>();
 for(const x of exact){if(["GBP","GBX","GBp"].includes(x.Currency)&&typeof x.Code==="string"&&typeof x.Exchange==="string"&&/^[A-Za-z0-9_.-]+$/.test(x.Code+"."+x.Exchange))unique.set(x.Code+"."+x.Exchange,x);}
 if(!unique.size)return reply(422,{message:exact.length?"Exact ISIN found, but no GBP/GBX quote (currencies: "+[...new Set(exact.map(x=>String(x.Currency).slice(0,8)))].join(", ")+")":"No exact fund match returned by EODHD"});
 // Prefer the canonical exact-ISIN European mutual fund listing, not a proxy or alternate share class.
 const canonical=isin+".EUFUND";
 if(!unique.has(canonical)&&unique.size!==1)return reply(422,{message:"Multiple exact GBP listings; canonical EUFUND listing missing: "+[...unique.keys()].join(", ")});
 [symbol,hit]=unique.has(canonical)?[canonical,unique.get(canonical)!]:unique.entries().next().value!;

 }
 const today=new Date().toISOString().slice(0,10),from=new Date(Date.now()-10*86400000).toISOString().slice(0,10),min=new Date(Date.now()-7*86400000).toISOString().slice(0,10);
 let rows;try{rows=await provider("eod/"+encodeURIComponent(symbol),token,{from,period:"d",order:"d"});}catch(e){return reply(502,{message:e instanceof Error?e.message:"Price request failed"});}
 if(!Array.isArray(rows))return reply(422,{message:"Exact fund found, but no price series returned"});
 const bar=rows.filter(x=>typeof x?.date==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x.date)&&x.date>=min&&x.date<=today&&Number.isFinite(x.close)&&x.close>0).sort((a,b)=>b.date.localeCompare(a.date))[0];
 if(!bar)return reply(422,{message:"Exact fund found, but no recent unadjusted closing price"});
 return reply(200,{isin,symbol,currency:hit.Currency,gbp:bar.close/(hit.Currency==="GBP"?1:100),date:bar.date});
}
Deno.serve(async req=>{try{return await handle(req);}catch{return reply(503,{message:"Diagnostic service temporarily unavailable"});}});