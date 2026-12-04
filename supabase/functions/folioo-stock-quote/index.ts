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
 const auth=req.headers.get('authorization')||'';
 if(!/^Bearer [^\s]+$/.test(auth))return reply(401,{message:'Sign in to Folioo first'});
 const authResult=await fetch(root+'/auth/v1/user',{headers:{apikey:publicKey,Authorization:auth},signal:AbortSignal.timeout(8000)});
 if(!authResult.ok)return reply(401,{message:'Sign in to Folioo first'});
 const user=await authResult.json();if(!user.id||user.is_anonymous)return reply(401,{message:'Sign in to Folioo first'});
 const key=Deno.env.get('FINAZON_API_KEY');
 if(!key)return reply(503,{message:'Shared stock-price feed is not activated yet'});
 let body;try{const raw=await req.text();if(raw.length>300)return reply(400,{message:'Invalid request'});body=JSON.parse(raw);}catch{return reply(400,{message:'Invalid request'});}
 const ticker=typeof body.ticker==='string'?body.ticker.trim().toUpperCase():'';
 if(!/^[A-Z][A-Z0-9.-]{0,14}$/.test(ticker))return reply(400,{message:'Enter a valid US exchange ticker'});
 const claim=await fetch(root+'/rest/v1/rpc/folioo_claim_stock_quote',{method:'POST',headers:adminHeaders,body:JSON.stringify({symbol:ticker}),signal:AbortSignal.timeout(8000)});
 if(!claim.ok)return reply(503,{message:'Stock quote cache unavailable'});
 const reservation=await claim.json();
 if(reservation.status==='cached')return reply(200,{ticker,price:reservation.price,date:reservation.date,fxDate:reservation.fxDate,source:'Finazon'});
 if(reservation.status!=='fetch')return reply(429,{message:'Price feed busy; try again shortly'});
 const endpoint='https://api.finazon.io/v2/finazon/us_stocks_essential/time_series?'+new URLSearchParams({ticker,interval:'1m',page:'0',page_size:'1',adjust:'none',prepost:'false',order:'desc'});
 const [quotes,fx]=await Promise.all([fetch(endpoint,{headers:{Authorization:'apikey '+key},signal:AbortSignal.timeout(12000)}),fetch('https://api.frankfurter.dev/v1/latest?base=USD&symbols=GBP',{signal:AbortSignal.timeout(12000)})]);
 if(!quotes.ok||!fx.ok)return reply(503,{message:'Market quote or currency rate unavailable'});
 const result=await quotes.json(),currency=await fx.json(),bar=result?.data?.[0],usd=Number(bar?.c),timestamp=Number(bar?.t)*1000,rate=Number(currency?.rates?.GBP),now=Date.now();
 if(!Number.isFinite(usd)||usd<=0||!Number.isFinite(timestamp)||timestamp>now+300000||timestamp<now-7*86400000||!Number.isFinite(rate)||rate<=0||!/^\d{4}-\d{2}-\d{2}$/.test(currency.date)||Date.parse(currency.date)>now+86400000||Date.parse(currency.date)<now-7*86400000)return reply(503,{message:'No recent valid quote for this ticker'});
 const price=usd*rate,date=new Date(timestamp).toISOString(),fxDate=currency.date;
 const store=await fetch(root+'/rest/v1/folioo_stock_quotes?ticker=eq.'+encodeURIComponent(ticker),{method:'PATCH',headers:adminHeaders,body:JSON.stringify({price_gbp:price,quote_at:date,fx_date:fxDate,fetched_at:new Date().toISOString()}),signal:AbortSignal.timeout(8000)});
 if(!store.ok)return reply(503,{message:'Quote cache unavailable'});
 return reply(200,{ticker,price,date,fxDate,source:'Finazon'});
}
Deno.serve(async req=>{try{return await getQuote(req);}catch{return reply(503,{message:'Stock price service temporarily unavailable'});}});
