// Run with: node scripts/test_vanguard_refresh.js
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8');
const block=html.slice(html.indexOf('  function storedIsaNav('),html.indexOf('  function renderIsaQuote()'))+html.slice(html.indexOf('  let isaRefreshRequest=null;'),html.indexOf('  function activeTaoPrice()'));
const historyBlock=html.slice(html.indexOf('  function normaliseRejectedIsaSnapshots('),html.indexOf('  function historyPoints('));
const harness=new Function('assert','console',`
const Date=class extends globalThis.Date{constructor(...args){super(...(args.length?args:["2026-12-19T02:45:00Z"]));}static now(){return +new Date();}};
const londonDate=now=>now.toISOString().slice(0,10);
const num=v=>v===null||v===undefined||v===''?0:Number(v);
const validScheduleDate=s=>typeof s==='string'&&/^\\d{4}-\\d{2}-\\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const CLOUD_URL='https://example.invalid',CLOUD_KEY='test',AbortSignal={timeout:()=>undefined};
let state,mode='live',calls=0,saves=0,renders=0;
const older={isin:'GB00BD3RZ582',currency:'GBP',nav:285.9654,date:'2026-12-17'};
const latest={...older,nav:288.6585,date:'2026-12-18',status:'verified'};
function fresh(){return {isaNav:older.nav,isaNavDate:older.date,investments:[{fundIsin:older.isin,priceMode:'auto',livePrice:older.nav,quoteDate:older.date},{fundIsin:older.isin,priceMode:'manual',livePrice:100,quoteDate:older.date},{fundIsin:older.isin,priceMode:'auto',livePrice:300,quoteDate:'2026-12-19'}]};}
const fetch=async url=>{calls++;if(url.includes('/functions/')&&mode==='offline')throw Error('unavailable');return {ok:true,json:async()=>url.includes('/functions/')?latest:mode==='offline'?latest:older};};
const refreshFundCatalog=()=>{},renderIsaQuote=()=>{},updateInvestmentForm=()=>{},renderAll=()=>{renders++;},saveState=()=>{saves++;};
${block}
${historyBlock}
return async()=>{
 assert.equal(validIsaQuote(latest),true);
 state={isaUnits:30,isaNav:290,isaNavDate:'2026-12-10',isaValue:8500,isaCash:12};
 // Nine calendar days without a fresh quote must not reset the investment to an old manual balance.
 assert.equal(isaMarketValue(),8700);assert.equal(isaAccountValue(),8712);
 assert.equal(storedIsaNav({...state,isaNavDate:'2026-12-20'}),null);
 assert.equal(storedIsaNav({...state,isaNav:Infinity}),null);
 assert.equal(storedIsaNav({...state,isaNavDate:'2026-02-31'}),null);
 state.isaNav=null;assert.equal(isaMarketValue(),8500);
 const bad={at:'2026-12-18T03:10:00.000Z',assets:{isa:8500,tao:100},prices:{isa:280},value:8600};
 const good={...bad,at:'2026-12-18T03:11:00.000Z',assets:{isa:8700},prices:{isa:290},value:8800};
 const sameTimeDifferentPrice={...bad,prices:{isa:281}};
 const rejected=normaliseRejectedIsaSnapshots([{at:bad.at,value:8500,price:280},{at:bad.at,value:8500,price:280},{at:'bad',value:8500,price:280}]);
 assert.equal(rejected.length,1);
 assert.deepEqual(excludeRejectedIsaRows([bad,good,sameTimeDifferentPrice],rejected,'isa'),[good,sameTimeDifferentPrice]);
 assert.deepEqual(excludeRejectedIsaRows([bad,good],rejected,null),[good]);
 assert.deepEqual(excludeRejectedIsaRows([bad,good],rejected,'tao'),[bad,good]);
 for(const q of [{...latest,date:'2026-12-20'},{...latest,date:'2026-02-31'},{...latest,isin:'OTHER'},{...latest,currency:'USD'},{...latest,nav:0},{...latest,nav:NaN}])assert.equal(validIsaQuote(q),false);
 const fulfilled=(q,priority)=>({status:'fulfilled',value:{q,priority}});
 assert.equal(selectIsaQuote([fulfilled(older,3),fulfilled(latest,2)]).nav,latest.nav);
 assert.equal(selectIsaQuote([fulfilled(latest,3),fulfilled({...latest,nav:1},2)]).nav,latest.nav);
 assert.equal(selectIsaQuote([{status:'rejected'}]),null);
 state=fresh();assert.equal(applyIsaQuote(state,latest),true);assert.equal(state.isaNav,latest.nav);assert.equal(state.investments[0].livePrice,latest.nav);assert.equal(state.investments[1].livePrice,100);assert.equal(state.investments[2].livePrice,300);
 assert.equal(applyIsaQuote(state,older),false);assert.equal(state.isaNav,latest.nav);assert.equal(applyIsaQuote(state,latest),false);
 state=fresh();await Promise.all([refreshIsa(),refreshIsa()]);assert.equal(calls,3);assert.equal(saves,1);assert.equal(state.isaNav,latest.nav);assert.equal(renders,1);
 mode='offline';state=fresh();await refreshIsa();assert.equal(state.isaNav,latest.nav);assert.equal(saves,2);
 console.log('PASS: validation, chronological selection, manual overrides, stale-price retention, exact bad-snapshot exclusion, request deduplication and fallback');
};
`);
harness(assert,console)().catch(err=>{console.error(err);process.exitCode=1;});
