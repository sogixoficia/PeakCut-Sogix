// Browser-side TikTok review contract exercised without DOM or outbound requests.
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const html=fs.readFileSync('web/index.html','utf8');
const mainStart=html.indexOf('<script>'), mainEnd=html.indexOf('</script>',mainStart);
assert.ok(mainStart>=0 && mainEnd>mainStart+1000,'main PeakCut script must be present');
new vm.Script(html.slice(mainStart+8,mainEnd));
const match=html.match(/\/\* TIKTOK_REVIEW_PURE_START \*\/([\s\S]*?)\/\* TIKTOK_REVIEW_PURE_END \*\//);
assert.ok(match, 'TikTok review validation module must exist');
const sandbox={}; vm.runInNewContext(match[1],sandbox);
const build=sandbox.ttBuildReview;
assert.equal(typeof build,'function');
assert.equal(typeof sandbox.ttDisclosureState,'function','commercial disclosures expose required TikTok policy');
assert.deepEqual({...sandbox.ttDisclosureState({brand_organic:true,branded_content:false})},
  {label:'Promotional content',blockSelfOnly:false,
   policy:"By posting, you agree to TikTok's Music Usage Confirmation."});
assert.deepEqual({...sandbox.ttDisclosureState({brand_organic:false,branded_content:true})},
  {label:'Paid partnership',blockSelfOnly:true,
   policy:"By posting, you agree to TikTok's Branded Content Policy and Music Usage Confirmation."});
assert.equal(typeof sandbox.ttCalendarAccounts,'function','schedule must filter TikTok');
assert.deepEqual(Array.from(sandbox.ttCalendarAccounts([{id:'tt',platform:'tiktok'},{id:'ig',platform:'instagram'}])).map(x=>x.id),['ig']);
const creator={privacy_level_options:['SELF_ONLY','PUBLIC_TO_EVERYONE'],comment_disabled:false,duet_disabled:true,stitch_disabled:true,max_video_post_duration_sec:60};
const form={privacy_level:'PUBLIC_TO_EVERYONE',allow_comment:false,allow_duet:false,allow_stitch:false,commercial_content:false,brand_organic:false,branded_content:false,music_confirmed:true,rights_confirmed:true,consent:true};
const valid=build(creator,'acc_tt','Approved gaming clip #gta6',form);
assert.equal(valid.account_id,'acc_tt');
assert.equal(valid.privacy_level,'PUBLIC_TO_EVERYONE');
assert.equal(valid.caption,'Approved gaming clip #gta6');
for (const [name,payload] of Object.entries({
  noPrivacy:{...form,privacy_level:''}, forbiddenVisibility:{...form,privacy_level:'MUTUAL_FOLLOW_FRIENDS'},
  noRights:{...form,rights_confirmed:false},noMusic:{...form,music_confirmed:false},noConsent:{...form,consent:false},
  forbiddenDuet:{...form,allow_duet:true}, commercialWithoutType:{...form,commercial_content:true},
  paidPartnershipPrivate:{...form,commercial_content:true,branded_content:true,privacy_level:'SELF_ONLY'}
})) assert.throws(()=>build(creator,'acc_tt','caption',payload),undefined,name);
assert.throws(()=>build(creator,'acc_tt',' ',form),undefined,'no blank caption');
assert.match(html,/id="ttreview"/,'review panel must be in posting dialog');
assert.match(html,/ttPayloadForSelection\(accs\)/,'submit must collect TikTok review');
assert.match(html,/\/api\/tiktok\/creator-info\?account_id=/,'reload creator options on TikTok selection');
assert.match(html,/TikTok requires per-video review and cannot auto-post/,'auto-post UI must explain TikTok limitation');
assert.ok(html.includes('#ttreview .sch-acc input{display:inline-block'),'TikTok interaction checkbox must be visible and keyboard accessible');
assert.ok(html.includes('#ttreview .sch-acc:has(input:disabled){opacity:'),'disabled TikTok interactions must be visibly greyed out');
const uiStart=html.indexOf('function postText()'), uiEnd=html.indexOf('$("#clipdlg").addEventListener("close"',uiStart);
assert.ok(uiStart>0 && uiEnd>uiStart,'browser review render and payload functions must be available');
const panel={hidden:true,innerHTML:'',querySelector(selector) {
  const key=selector.match(/data-tt="([^"]+)"/)?.[1];
  const values={privacy_level:'PUBLIC_TO_EVERYONE',allow_comment:false,allow_duet:false,allow_stitch:false,
    commercial_content:false,brand_organic:false,branded_content:false,music_confirmed:true,rights_confirmed:true,consent:true};
  return key==='privacy_level'?{value:values[key]}:{checked:values[key]};
}};
const inputs={title:'GTA 6',description:'Bistecone gaming',hashtags:'#gta6'};
const ui={
  D:{tt:{id:'acc_tt',creator,loading:false,error:null},jid:'job1',cid:'clip1'},
  S:{accounts:[{id:'acc_tt',platform:'tiktok'},{id:'acc_ig',platform:'instagram'}]},
  jobOf:()=>({clips:[{id:'clip1',start:0,end:30}]}),
  $:(selector)=>selector==='#ttreview'?panel:selector==='#ttcaption'?null:
    Object.keys(inputs).map(k=>({k,p:'[data-tx="'+k+'"]'})).some(x=>selector.includes(x.p))?
    {value:inputs[Object.keys(inputs).find(k=>selector.includes('[data-tx="'+k+'"]'))]}:null,
  $$:()=>[],document:{addEventListener:()=>{}},
  esc:v=>String(v).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;')
};
vm.runInNewContext(match[1]+html.slice(uiStart,uiEnd),ui);
ui.ttReviewRender();
assert.equal(panel.hidden,false);
assert.match(panel.innerHTML,/<option value="">Select who can watch/);
assert.match(panel.innerHTML,/data-tt="allow_duet" disabled/);
assert.match(panel.innerHTML,/data-tt="consent"/);
assert.match(panel.innerHTML,/data-tt="rights_confirmed"/);
assert.match(panel.innerHTML,/id="ttlabel"/,"must show commercial disclosure label");
assert.match(panel.innerHTML,/id="ttpolicy"/,"must show current TikTok Music Usage Confirmation");
assert.match(panel.innerHTML,/TikTok.*minutes to process/i,"must explain TikTok post processing");
assert.match(panel.innerHTML,/GTA 6/);
const selected=ui.ttPayloadForSelection(['acc_tt','acc_ig']);
assert.equal(selected.account_id,'acc_tt');
assert.equal(selected.caption,'GTA 6\\nBistecone gaming\\n#gta6'.replaceAll('\\n','\n'));
assert.equal(ui.ttPayloadForSelection(['acc_ig']),null);
const brand={checked:false}, paid={checked:true}, commercial={checked:true},
  onlyMe={disabled:false}, privacy={value:'PUBLIC_TO_EVERYONE',querySelector:()=>onlyMe},
  publishButton={disabled:false}, rights={checked:true}, music={checked:true}, consent={checked:true};
const toggles={allow_comment:{checked:false},allow_duet:{checked:false},allow_stitch:{checked:false},
  rights_confirmed:rights,music_confirmed:music,consent};
panel.querySelector=(selector)=>{
  const key=selector.match(/data-tt="([^"]+)"/)?.[1];
  return ({brand_organic:brand,branded_content:paid,commercial_content:commercial,
    privacy_level:privacy,...toggles})[key]||null;
};
const disclosureLabel={textContent:''}, policyText={innerHTML:''},
  hint={textContent:''}, readyHint={textContent:''}, originalDollar=ui.$;
ui.$=(selector)=>({'#ttreview':panel,'#ttlabel':disclosureLabel,'#ttpolicy':policyText,
  '#ttprivacyhint':hint,'#ttreadyhint':readyHint,'#clipdlg [data-act=cdgo]':publishButton}[selector]||
  (selector.startsWith('#ttreview [data-tt=') ? panel.querySelector(selector) : originalDollar(selector)));
ui.ttDisclosureRefresh();
assert.equal(onlyMe.disabled,true,'paid partnership must disable Only me');
assert.equal(disclosureLabel.textContent,"Your video will be labeled as 'Paid partnership'");
assert.match(policyText.innerHTML,/Branded Content Policy/);
assert.match(policyText.innerHTML,/https:\/\/www.tiktok.com\/legal\/page\/global\/bc-policy\/en/);
assert.match(policyText.innerHTML,/https:\/\/www.tiktok.com\/legal\/page\/global\/music-usage-confirmation\/en/);
assert.match(hint.textContent,/cannot use Only me/);
paid.checked=false; brand.checked=true;
ui.ttDisclosureRefresh();
assert.equal(onlyMe.disabled,false,'own brand may use Only me');
assert.equal(disclosureLabel.textContent,"Your video will be labeled as 'Promotional content'");
assert.doesNotMatch(policyText.innerHTML,/Branded Content Policy/);
brand.checked=false; ui.ttDisclosureRefresh();
assert.equal(publishButton.disabled,true,'commercial without category disables publish button');
assert.match(hint.textContent,/need to indicate/i);
brand.checked=true; ui.ttDisclosureRefresh();
assert.equal(publishButton.disabled,false,'selecting category re-enables publish button');
for (const [field,control] of [['rights',rights],['music',music],['consent',consent]]) {
  control.checked=false; ui.ttDisclosureRefresh();
  assert.equal(publishButton.disabled,true,'missing '+field+' must disable publish button');
  assert.match(readyHint.textContent,/confirm|rights|music|consent/i);
  control.checked=true;
}
privacy.value=''; ui.ttDisclosureRefresh();
assert.equal(publishButton.disabled,true,'no selected TikTok visibility must disable publish button');
privacy.value='PUBLIC_TO_EVERYONE'; ui.ttDisclosureRefresh();
assert.equal(publishButton.disabled,false,'all mandatory TikTok choices enable publishing');
creator.max_video_post_duration_sec=20; ui.ttDisclosureRefresh();
assert.equal(publishButton.disabled,true,'video beyond creator duration limit must block publish');
assert.match(readyHint.textContent,/duration|limit/i);
creator.max_video_post_duration_sec=60; ui.ttDisclosureRefresh();
assert.equal(publishButton.disabled,false,'allowed clip duration restores readiness');
ui.ttSyncCaption();
assert.equal(consent.checked,false,'editing caption invalidates the prior upload consent');
assert.equal(publishButton.disabled,true,'editing caption must immediately lock publishing');
consent.checked=true; ui.ttDisclosureRefresh();
assert.equal(publishButton.disabled,false,'fresh consent unlocks publishing');
brand.checked=false; paid.checked=true; privacy.value='SELF_ONLY'; ui.ttDisclosureRefresh();
assert.equal(paid.checked,false,'paid partnership must not coexist with already-selected Only me');
assert.match(hint.textContent,/cannot.*Only me/i);
paid.checked=false; commercial.checked=true; ui.ttDisclosureRefresh();
assert.equal(publishButton.disabled,true,'incomplete TikTok disclosure disabled button');
ui.ttReviewRefresh(); // no TikTok account selected; Instagram/YouTube must still post
assert.equal(publishButton.disabled,false,'deselecting TikTok restores non-TikTok posting');
const errors={location:{hostname:'localhost'},APPS_BAR:{tiktok:['TikTok'],instagram:['Instagram']}};
const whyCode=html.slice(html.indexOf('const schLocalCopy ='),html.indexOf('function schOpen('));
assert.ok(whyCode.includes('function schWhy('));
vm.runInNewContext(whyCode,errors);
const permanent={id:'p1',platform:'tiktok',account_name:'@blazeelectric',status:'failed',
  error:'TikTok API error: unaudited_client_can_only_post_to_private_accounts'};
const temporary={...permanent,error:'temporary internal upload timeout'};
const uncertain={...permanent,error:'TikTok initiation state unknown; review before another attempt.'};
const unknownResult={...permanent,error:'TikTok initiation result is unknown; do not initialize another post.'};
assert.equal(errors.schWhy(unknownResult)[2],'none','unknown TikTok init result must prevent duplicate posting');
assert.equal(errors.schWhy(uncertain)[2],'none','uncertain TikTok initiation must require manual review');
assert.match(errors.schWhy(uncertain)[1],/review|verify|manual/i);
assert.equal(errors.schWhy(permanent)[2],'none','non-audited public post must not be retryable');
assert.match(errors.schWhy(permanent)[1],/approval|private/i);
assert.equal(errors.schWhy(temporary)[2],'retry','transient failures may offer retry');
const actsCode=html.slice(html.indexOf('function schActs('),html.indexOf('// Add a video to a day:',html.indexOf('function schActs(')));
const acts={...errors,ic:()=>'',esc:String};
vm.runInNewContext(whyCode+actsCode,acts);
assert.doesNotMatch(acts.schActs(permanent,true),/schretry|schnow/);
assert.doesNotMatch(acts.schActs(uncertain,true),/schretry|schnow/);
assert.match(acts.schActs(temporary,true),/schretry/);
assert.match(acts.schActs({...permanent,status:'posted',url:'https://www.tiktok.com/@test/video/1'},true),
  /Open post/,'posted links must remain available despite residual error codes');
const clipCode=html.slice(html.indexOf('function clipWhere('),html.indexOf('const clipDots',html.indexOf('function clipWhere(')));
const clips={...errors,ic:()=>'',esc:String,schPlat:()=>'',clock:()=>'',schWhy:errors.schWhy};
vm.runInNewContext(clipCode,clips);
assert.match(clips.clipWhere({posts:{p1:permanent}},true),/approval|private/i);
assert.doesNotMatch(clips.clipWhere({posts:{p1:permanent}},true),/data-act="cpnow"/);
assert.match(clips.clipWhere({posts:{p1:temporary}},true),/data-act="cpnow"/);
assert.match(html,/p.status === "failed" && schCanRetry\(p\)/,'overview queue must hide permanent TikTok retry');
assert.ok(html.includes('schCanRetry(p) ? esc(p.error) : esc(schWhy(p).slice(0, 2).join(". "))'),
  'home queue must explain permanent errors in plain language instead of exposing raw API codes');
assert.match(html,/fix !== "none" && fix !== "move"/,'schedule modal must hide permanent retry controls');
assert.ok(html.includes('"Not posted · blocked"'),'legacy scheduled permanent errors must not claim a retry is underway');
console.log('PASS TikTok rights/privacy readiness, permanent error UX and cross-platform retry');