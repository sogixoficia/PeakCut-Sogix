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
const creator={privacy_level_options:['SELF_ONLY','PUBLIC_TO_EVERYONE'],comment_disabled:false,duet_disabled:true,stitch_disabled:true};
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
const inputs={title:'GTA 6',description:'Criador exemplo gaming',hashtags:'#gta6'};
const ui={
  D:{tt:{id:'acc_tt',creator,loading:false,error:null},jid:'job1',cid:'clip1'},
  S:{accounts:[{id:'acc_tt',platform:'tiktok'},{id:'acc_ig',platform:'instagram'}]},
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
assert.equal(selected.caption,'GTA 6\\nCriador exemplo gaming\\n#gta6'.replaceAll('\\n','\n'));
assert.equal(ui.ttPayloadForSelection(['acc_ig']),null);
const brand={checked:false}, paid={checked:true}, commercial={checked:true},
  onlyMe={disabled:false}, privacy={value:'PUBLIC_TO_EVERYONE',querySelector:()=>onlyMe},
  publishButton={disabled:false};
panel.querySelector=(selector)=>selector.includes('brand_organic')?brand:
  selector.includes('branded_content')?paid:selector.includes('commercial_content')?commercial:
  selector.includes('privacy_level')?privacy:null;
const disclosureLabel={textContent:''}, policyText={innerHTML:''}, hint={textContent:''};
ui.$=(selector)=>({'#ttreview':panel,'#ttlabel':disclosureLabel,'#ttpolicy':policyText,
  '#ttprivacyhint':hint,'#clipdlg [data-act=cdgo]':publishButton}[selector]||null);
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
brand.checked=false; paid.checked=true; privacy.value='SELF_ONLY'; ui.ttDisclosureRefresh();
assert.equal(paid.checked,false,'paid partnership must not coexist with already-selected Only me');
assert.match(hint.textContent,/cannot.*Only me/i);
paid.checked=false; commercial.checked=true; ui.ttDisclosureRefresh();
assert.equal(publishButton.disabled,true,'incomplete TikTok disclosure disabled button');
ui.ttReviewRefresh(); // no TikTok account selected; Instagram/YouTube must still post
assert.equal(publishButton.disabled,false,'deselecting TikTok restores non-TikTok posting');
console.log('PASS browser review consent, visibility, commercial settings, rendered controls and payload');