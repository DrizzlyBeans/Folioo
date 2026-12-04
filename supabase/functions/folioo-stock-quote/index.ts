const ORIGIN='https://drizzlybeans.github.io';
const cors={'Access-Control-Allow-Origin':ORIGIN,'Access-Control-Allow-Headers':'authorization, apikey, content-type, x-client-info','Access-Control-Allow-Methods':'POST, OPTIONS','Vary':'Origin','Cache-Control':'no-store'};
function reply(status,body){return new Response(JSON.stringify(body),{status,headers:{...cors,'Content-Type':'application/json'}});}
function configuredKey(name,legacy){try{return JSON.parse(Deno.env.get(name)||'{}').default||Deno.env.get(legacy)||'';}catch{return Deno.env.get(legacy)||'';}}
const root=Deno.env.get('SUPABASE_URL')||'';
const publicKey=configuredKey('SUPABASE_PUBLISHABLE_KEYS','SUPABASE_ANON_KEY');
const serverKey=configuredKey('SUPABASE_SECRET_KEYS','SUPABASE_SERVICE_ROLE_KEY');
const adminHeaders={'apikey':serverKey,'Content-Type':'application/json',...(serverKey.startsWith('sb_secret_')?{}:{Authorization:'Bearer '+serverKey})};
async function getQuote(req){
 if(req.method==='OPTIONS')return new Response(null,{status:204,headers:cors});
 if(req.method!=='POST')return reply(405,{message:'Method not allowed'});
 if(req.headers.get('origin')&&req.headers.get('origin')!==ORIGIN)return reply(403,{message:'Origin not allowed'});
 // Anonymous callers may read only bounded stock quotes. No access to portfolios.
 const key=Deno.env.get('EQUIBLES_API_KEY');
 const active=!!key&&Deno.env.get('EQUIBLES_DISPLAY_APPROVED')==='true';
 let body;try{const raw=await req.text();if(raw.length>300)return reply(400,{message:'Invalid request'});body=JSON.parse(raw);}catch{return reply(400,{message:'Invalid request'});}
 if(body?.status===true)return reply(200,{active,source:'Equibles',frequency:'daily'});
 if(!active)return reply(503,{message:'Daily stock prices await administrator activation'});
 const ticker=typeof body?.ticker==='string'?body.ticker.trim().toUpperCase():'';
 if(!/^[A-Z][A-Z0-9.-]{0,14}$/.test(ticker))return reply(400,{message:'Enter a valid US exchange ticker'});
 const claim=await fetch(root+'/rest/v1/rpc/folioo_claim_stock_quote',{method:'POST',headers:adminHeaders,body:JSON.stringify({symbol:ticker}),signal:AbortSignal.timeout(8000)});
 if(!claim.ok)return reply(503,{message:'Stock quote cache unavailable'});
 const reservation=await claim.json();
 if(reservation.status==='cached')return reply(200,{ticker,price:reservation.price,date:reservation.date,fxDate:reservation.fxDate,source:'Equibles'});
 if(reservation.status!=='fetch')return reply(429,{message:'Price feed busy; try again shortly'});
 const startDate=new Date(Date.now()-7*86400000).toISOString().slice(0,10);
 const endpoint='https://api.equibles.com/v1/stocks/'+encodeURIComponent(ticker)+'/prices?'+new URLSearchParams({startDate,limit:'20'});
 const [quotes,fx]=await Promise.all([fetch(endpoint,{headers:{Authorization:'Bearer '+key},signal:AbortSignal.timeout(12000)}),fetch('https://api.frankfurter.dev/v1/latest?base=USD&symbols=GBP',{signal:AbortSignal.timeout(12000)})]);
 if(!quotes.ok||!fx.ok)return reply(503,{message:'Market quote or currency rate unavailable'});
 const result=await quotes.json(),currency=await fx.json(),now=Date.now();
 const rows=Array.isArray(result?.data)?result.data:[];
 const bar=rows.filter(x=>typeof x?.date==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x.date)&&Number.isFinite(x.close)&&x.close>0&&Number(x.volume)>0&&Date.parse(x.date)<=now&&Date.parse(x.date)>=now-7*86400000).sort((x,y)=>y.date.localeCompare(x.date))[0];
 const rate=Number(currency?.rates?.GBP);
 if(!bar||!Number.isFinite(rate)||rate<=0||typeof currency.date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(currency.date)||Date.parse(currency.date)>now+86400000||Date.parse(currency.date)<now-7*86400000)return reply(503,{message:'No recent valid closing price for this ticker'});
 // Store noon UTC as a date marker, not an asserted trade time.
 const price=bar.close*rate,date=bar.date+'T12:00:00.000Z',fxDate=currency.date;
 if(!Number.isFinite(price)||price<=0)return reply(503,{message:'Invalid converted quote'});
 const store=await fetch(root+'/rest/v1/folioo_stock_quotes?ticker=eq.'+encodeURIComponent(ticker),{method:'PATCH',headers:adminHeaders,body:JSON.stringify({price_gbp:price,quote_at:date,fx_date:fxDate,fetched_at:new Date().toISOString()}),signal:AbortSignal.timeout(8000)});
 if(!store.ok)return reply(503,{message:'Quote cache unavailable'});
 return reply(200,{ticker,price,date,fxDate,source:'Equibles'});
}
Deno.serve(async req=>{try{return await getQuote(req);}catch{return reply(503,{message:'Stock price service temporarily unavailable'});}});
