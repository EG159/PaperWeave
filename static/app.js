const $=id=>document.getElementById(id);
const activeStatuses=new Set(['queued','running','cancel_requested']);
let strings={},english={},locale='en',requestedLocale='auto',config,chosenFile,currentId,currentJob;
let jobs=[],report,auditLimit=20,view='original.pdf',pollBusy=false,previewUrl='',toastTimer;
let languageMap=new Map(),uiLanguageMap=new Map(),languageLabels=new Map(),languageBusy=false;
let previewInfo=null,previewPage=1,previewGeneration=0,previewKey='';

function t(key,params={}) {return (strings[key]||english[key]||key).replace(/\{(\w+)\}/g,(_,name)=>params[name]??`{${name}}`);}
function message(value) {
  if(!value)return '';
  if(typeof value==='object')return t(value.key,value.params||{});
  try {const parsed=JSON.parse(value);if(parsed.key)return t(parsed.key,parsed.params||{});}catch{}
  return strings[value]?t(value):value;
}
function notify(text){$('toast').textContent=text;$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>{$('toast').hidden=true;},6000);}
async function api(path,options){
  const response=await fetch(path,options);
  if(!response.ok){let error;try{error=await response.json();}catch{}throw new Error(error?.detail?.key?message(error.detail):typeof error?.detail==='string'?error.detail:t('err.request',{status:response.status}));}
  return response.json();
}
function post(path,value){return api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});}
function node(tag,text,className){const element=document.createElement(tag);if(text!==undefined)element.textContent=text;if(className)element.className=className;return element;}
function fileUrl(name){return `/api/jobs/${encodeURIComponent(currentId)}/files/${encodeURIComponent(name)}`;}
function statusName(status){return t(`status.${status}`);}

function renderStatic(){
  document.documentElement.lang=locale;document.title=t('app.title');
  document.querySelectorAll('[data-i18n]').forEach(element=>{element.textContent=t(element.dataset.i18n);});
  for(const attribute of ['placeholder','aria-label','title','alt'])document.querySelectorAll(`[data-i18n-${attribute}]`).forEach(element=>{element.setAttribute(attribute,t(element.getAttribute(`data-i18n-${attribute}`)));});
  if(config){$('upload-limit').textContent=t('import.limits',{size:config.max_upload_mb,pages:config.max_pages});$('engine-model').textContent=config.api_configured?config.api_model:t('settings.notConfigured');$('key-hint').textContent=config.has_key?t('settings.keyKept'):t('settings.apiKeyLocal');}
  $('service-status').lastElementChild.textContent=t('top.connected');
  if(chosenFile)$('file-size').textContent=t('import.selected',{size:(chosenFile.size/1024/1024).toFixed(2)});
  renderHistory();if(currentJob)renderJob(currentJob);else{$('result-title').textContent=t('result.welcome');$('result-badge').textContent=t('result.waiting');}
  renderConfiguration();
}
async function renderLanguages(){
  const list=await api(`/api/languages?locale=${encodeURIComponent(locale)}`);
  languageMap=new Map();uiLanguageMap=new Map();languageLabels=new Map();
  $('languages').replaceChildren();$('ui-languages').replaceChildren();
  const automatic=node('option');automatic.value=t('settings.auto');$('ui-languages').append(automatic);uiLanguageMap.set(automatic.value,'auto');
  for(const item of list){const label=`${item.code} — ${item.name} · ${item.native}`;languageMap.set(label,item.code);uiLanguageMap.set(label,item.code);languageLabels.set(item.code,label);
    for(const id of ['languages','ui-languages']){const option=node('option');option.value=label;$(id).append(option);}}
  $('interface-language').value=requestedLocale==='auto'?t('settings.auto'):(languageLabels.get(requestedLocale)||requestedLocale);
}
function applyBundle(bundle){strings=bundle.strings;locale=bundle.locale;document.documentElement.dir=bundle.direction;renderStatic();}
async function switchLanguage(requested,{generate=true}={}){
  if(languageBusy)return;
  languageBusy=true;$('apply-language').disabled=true;
  try{
    let bundle=await api(`/api/i18n?locale=${encodeURIComponent(requested)}`);
    if(bundle.needs_translation&&generate&&config.api_configured){$('locale-status').textContent=t('settings.generating');$('locale-status').hidden=false;bundle=await post('/api/i18n',{locale:requested});}
    else if(!bundle.needs_translation&&generate)bundle=await post('/api/i18n',{locale:requested});
    if(bundle.needs_translation){applyBundle(bundle);$('locale-status').textContent=t('settings.fallback');$('locale-status').hidden=false;requestedLocale=requested;}
    else{requestedLocale=requested;applyBundle(bundle);$('locale-status').hidden=true;}
    await renderLanguages();
    return !bundle.needs_translation;
  }finally{languageBusy=false;$('apply-language').disabled=false;}
}
$('apply-language').onclick=async()=>{
  const raw=$('interface-language').value.trim(),selected=uiLanguageMap.get(raw)||raw;
  try{const changed=await switchLanguage(selected);notify(t(changed?'settings.generated':'settings.fallback'));}catch(error){notify(error.message);$('locale-status').hidden=true;}
};

function renderConfiguration(){
  if(!config)return;
  $('config-checklist').replaceChildren(node('div',t(config.api_configured?'settings.configured':'settings.notConfigured')),node('div',t(config.compiler_available?'settings.compilerReady':'settings.compilerMissing')));
}
function fillSettings(){if(!config)return;$('api-base').value=config.api_base_url;$('api-model').value=config.api_model;$('api-json').checked=config.api_json_mode;$('api-key').value='';$('reasoning-effort').value=config.reasoning_effort||'auto';$('max-tokens').value=config.model_max_tokens||8192;$('page-concurrency').value=config.page_concurrency||2;renderConfiguration();}
async function saveAPI(){
  config=await post('/api/settings',{base_url:$('api-base').value,model:$('api-model').value,key:$('api-key').value,json_mode:$('api-json').checked,reasoning_effort:$('reasoning-effort').value,max_tokens:Number($('max-tokens').value),concurrency:Number($('page-concurrency').value)});
  $('api-key').value='';renderStatic();return config;
}
$('settings-form').onsubmit=async event=>{
  event.preventDefault();$('save-settings').disabled=true;
  try{await saveAPI();notify(t('settings.saved'));await switchLanguage(requestedLocale);}catch(error){notify(error.message);}finally{$('save-settings').disabled=false;}
};
$('check-services').onclick=async()=>{
  if(!$('settings-form').reportValidity())return;
  $('check-services').disabled=true;$('check-result').textContent=t('settings.testing');
  try{await saveAPI();const result=await api('/api/check-services',{method:'POST'});$('check-result').textContent=t(result.key);}catch(error){$('check-result').textContent=error.message;}finally{$('check-services').disabled=false;}
};
$('settings-button').onclick=()=>{fillSettings();$('settings-dialog').showModal();};
$('help-button').onclick=()=>$('help-dialog').showModal();
document.querySelectorAll('.close-dialog').forEach(button=>button.onclick=()=>button.closest('dialog').close());
document.querySelectorAll('dialog').forEach(dialog=>dialog.addEventListener('click',event=>{if(event.target===dialog){const rect=dialog.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)dialog.close();}}));

function chooseFile(file){
  if(!file)return;
  if(!/\.pdf$/i.test(file.name))return notify(t('err.pdfInvalid'));
  if(config&&file.size>config.max_upload_mb*1024*1024)return notify(t('err.uploadSize',{size:config.max_upload_mb}));
  chosenFile=file;$('dropzone').hidden=true;$('selected-file').hidden=false;$('file-name').textContent=file.name;$('file-size').textContent=t('import.selected',{size:(file.size/1024/1024).toFixed(2)});
}
function clearFile(){chosenFile=null;$('file-input').value='';$('dropzone').hidden=false;$('selected-file').hidden=true;}
function resetTask(){document.querySelector('.workspace-grid').classList.remove('comparing');currentId=null;currentJob=null;report=null;clearFile();$('welcome-result').hidden=false;$('active-result').hidden=true;$('result-title').textContent=t('result.welcome');$('result-badge').textContent=t('result.waiting');$('pdf-page-image').removeAttribute('src');previewKey='';previewGeneration++;renderHistory();window.scrollTo({top:0,behavior:'smooth'});}
$('new-task').onclick=resetTask;$('workspace-nav').onclick=resetTask;
$('file-input').onchange=event=>chooseFile(event.target.files[0]);$('dropzone').onclick=()=>$('file-input').click();$('remove-file').onclick=clearFile;
for(const event of ['dragenter','dragover'])$('dropzone').addEventListener(event,e=>{e.preventDefault();$('dropzone').classList.add('drag-over');});
for(const event of ['dragleave','drop'])$('dropzone').addEventListener(event,e=>{e.preventDefault();$('dropzone').classList.remove('drag-over');});
$('dropzone').addEventListener('drop',event=>chooseFile(event.dataTransfer.files[0]));
$('translate-toggle').onchange=()=>{$('translation-options').hidden=!$('translate-toggle').checked;};
$('convert-form').onsubmit=async event=>{
  event.preventDefault();if(!chosenFile)return notify(t('err.pdfSelect'));
  if(!config?.api_configured){notify(t('err.apiMissing'));fillSettings();return $('settings-dialog').showModal();}
  const translating=$('translate-toggle').checked,inputLanguage=$('language').value.trim();
  if(translating&&!inputLanguage)return notify(t('err.languageSelect'));
  const options={target_language:translating?(languageMap.get(inputLanguage)||inputLanguage):'',glossary:$('glossary').value};
  const form=new FormData();form.append('file',chosenFile);form.append('options',JSON.stringify(options));
  $('submit-button').disabled=true;$('submit-button').firstElementChild.textContent=t('convert.uploading');
  try{const job=await api('/api/jobs',{method:'POST',body:form});await selectJob(job.id);await refreshJobs();clearFile();notify(t('job.queuedToast'));}catch(error){notify(error.message);}finally{$('submit-button').disabled=false;$('submit-button').firstElementChild.textContent=t('convert.start');}
};

function renderHistory(){
  $('job-count').textContent=jobs.length;$('history').replaceChildren();
  if(!jobs.length){$('history').append(node('p',t('nav.empty'),'history-empty'));return;}
  for(const job of jobs){const button=node('button',undefined,'history-item'+(job.id===currentId?' selected':''));button.append(node('strong',job.filename));const small=node('small');small.append(node('span',statusName(job.status)),node('span',new Date(job.created).toLocaleDateString(locale,{month:'2-digit',day:'2-digit'})));button.append(small);button.onclick=()=>selectJob(job.id).catch(error=>notify(error.message));$('history').append(button);}
}
async function refreshJobs(){jobs=await api('/api/jobs');renderHistory();}
async function selectJob(id){comparison=null;previewGeneration++;previewInfo=null;$('original-sheet').hidden=true;$('pdf-page-image').hidden=true;currentId=id;report=null;auditLimit=20;view='original.pdf';previewKey='';previewPage=1;const job=await api(`/api/jobs/${encodeURIComponent(id)}`);if(id!==currentId)return;renderJob(job);renderHistory();}
function renderJob(job){
  const previousStatus=currentJob?.id===job.id?currentJob.status:null;currentJob=job;
  $('welcome-result').hidden=true;$('active-result').hidden=false;$('result-title').textContent=t('result.title');$('result-badge').textContent=statusName(job.status);$('job-filename').textContent=job.filename;
  $('job-meta').textContent=[job.result?t('job.pages',{count:job.result.pages}):config?.api_model,job.options.target_language?t('job.target',{language:job.options.target_language}):t('job.original')].filter(Boolean).join(' · ');
  $('job-stage').textContent=message(job.stage||'stage.queued');$('job-percent').textContent=`${job.progress}%`;$('job-progress').value=job.progress;
  $('job-error').hidden=!job.error;$('job-error').textContent=message(job.error);
  const warnings=job.result?.warnings||[];$('job-warnings').hidden=!warnings.length&&!job.result?.review_issue_count;
  $('job-warnings').textContent=warnings.slice(0,4).map(message).join('\n')+(warnings.length>4?'\n'+t('job.moreWarnings',{count:warnings.length-4}):'')+(job.result?.review_issue_count?'\n'+t('job.reviewIssues',{count:job.result.review_issue_count}):'');
  $('download-zip').hidden=!job.result;$('download-zip').href=fileUrl('result.zip');$('download-zip').setAttribute('download','PaperWeave-project.zip');
  const active=activeStatuses.has(job.status);$('cancel-job').hidden=!active;$('cancel-job').disabled=job.status==='cancel_requested';$('retry-job').hidden=active;$('delete-job').hidden=active;
  document.querySelectorAll('[data-view]').forEach(button=>{const target=button.dataset.view;button.hidden=target==='complete.pdf' && job.result?.layout_mode==='reflow';button.disabled=target!=='original.pdf'&&!(job.result?.files.includes(target)||(target==='audit'&&job.result)||(target==='compare'&&job.result?.files.includes('complete.pdf')));});
  showView(view);if(job.result&&(!report||previousStatus!==job.status))loadReport().catch(error=>notify(error.message));
}
function showView(value){
  if(value!==view){previewKey='';previewPage=1;previewGeneration++;}
  const comparing=value==='compare';
  document.querySelector('.workspace-grid').classList.toggle('comparing',comparing);
  $('compare-reader').hidden=!comparing;
  view=value;document.querySelectorAll('[data-view]').forEach(button=>button.setAttribute('aria-selected',String(button.dataset.view===view)));$('preview-container').hidden=comparing||view==='audit';$('audit-container').hidden=view!=='audit';
  $('preview-tools').hidden=comparing||view==='audit';
  if(comparing){
    $('original-sheet').hidden=true;
    const key=currentId+'/compare/'+currentJob.updated;
    if(previewKey!==key){previewKey=key;loadComparison(key);}
    return;
  }
  const native=view==='original.pdf' && $('original-mode').value==='pdf';
  $('original-mode').hidden=view!=='original.pdf';
  for(const id of ['preview-prev','preview-page-count','preview-next','preview-zoom']) $(id).hidden=native;
  if(!native)$('original-sheet').hidden=true;
  if(view==='audit'){renderAudit();return;}
  const exists=view==='original.pdf'||currentJob?.result?.files.includes(view);
  if(!exists){$('pdf-page-image').hidden=true;$('preview-empty').hidden=false;$('preview-empty').textContent=t('preview.missing');return;}
  const key=`${currentId}/${view}/${view==='original.pdf'?'':currentJob.updated}`;
  if(previewKey!==key){previewKey=key;loadPreview().catch(error=>{if(previewKey===key){$('preview-empty').textContent=error.message;$('preview-empty').hidden=false;}});}
}
let comparison=null, leftPage=1, rightPage=1;

async function loadComparison(key){
  comparison=null;
  $('compare-message').textContent=t('preview.loading');
  for(const side of ['left','right']){
    $(side+'-sheet').removeAttribute('src');
    $(side+'-page').textContent='';
    $(side+'-prev').disabled=$(side+'-next').disabled=true;
  }
  try{
    const data=await api(`/api/jobs/${encodeURIComponent(currentId)}/comparison`);
    if(previewKey!==key)return;
    comparison=data;
    leftPage=1;
    rightPage=data.ranges[0]?.[0]||1;
    renderComparison();
  }catch(error){if(previewKey===key)$('compare-message').textContent=error.message;}
}

function renderComparison(){
  if(!comparison)return;
  const range=comparison.ranges[leftPage-1];
  $('compare-message').textContent=range?t('compare.range',{first:range[0],last:range[1]}):t('compare.manual');
  for(const [side,kind,page,info] of [
      ['left','original',leftPage,comparison.original],['right','complete',rightPage,comparison.translated]]){
    $(side+'-page').textContent=t('preview.pageCount',{page,total:info.pages});
    $(side+'-prev').disabled=page<=1;
    $(side+'-next').disabled=page>=info.pages;
    const img=$(side+'-sheet'),src=`/api/jobs/${encodeURIComponent(currentId)}/preview/${kind}/pages/${page}?width=1600&revision=${info.revision}`;
    if(img.getAttribute('src')!==src){
      img.onerror=()=>{if(view==='compare'&&img.getAttribute('src')===src)$('compare-message').textContent=t('preview.missing');};
      img.src=src;
      img.parentElement.scrollTop=0;
    }
  }
}
for(const [action,delta] of [['prev',-1],['next',1]]){
  $('left-'+action).onclick=()=>{
    if(!comparison)return;
    leftPage=Math.max(1,Math.min(leftPage+delta,comparison.original.pages));
    rightPage=comparison.ranges[leftPage-1]?.[0]||rightPage;
    renderComparison();
  };
  $('right-'+action).onclick=()=>{
    if(!comparison)return;
    rightPage=Math.max(1,Math.min(rightPage+delta,comparison.translated.pages));
    renderComparison();
  };
}
function previewBase(){const kind={'original.pdf':'original','source.pdf':'source','translation.pdf':'translated','complete.pdf':'complete'}[view];return `/api/jobs/${encodeURIComponent(currentId)}/preview/${kind}`;}
async function loadPreview(){
  $('original-sheet').hidden=true;
  const generation=++previewGeneration,base=previewBase();$('pdf-page-image').hidden=true;$('preview-empty').hidden=false;$('preview-empty').textContent=t('preview.loading');
  if(view==='original.pdf' && $('original-mode').value==='pdf'){
    const frame=$('original-sheet');
    // Open the uploaded file itself: the PDF viewer owns navigation and document-level resources.
    frame.src=fileUrl(view);frame.hidden=false;$('preview-empty').hidden=true;
    $('preview-open').href=fileUrl(view);return;
  }
  const info=await api(base);if(generation!==previewGeneration)return;
  previewInfo=info;previewPage=Math.min(previewPage,info.pages);$('preview-open').href=fileUrl(view);renderPreviewPage();
}
function renderPreviewPage(){
  if(!previewInfo)return;
  $('preview-prev').disabled=previewPage<=1;$('preview-next').disabled=previewPage>=previewInfo.pages;
  $('preview-page-count').textContent=t('preview.pageCount',{page:previewPage,total:previewInfo.pages});
  const zoom=Number($('preview-zoom').value),image=$('pdf-page-image');
  $('original-sheet').hidden=true;
  image.style.width=`${zoom*100}%`;image.onload=()=>{image.hidden=false;$('preview-empty').hidden=true;};image.onerror=()=>{$('preview-empty').textContent=t('preview.missing');$('preview-empty').hidden=false;};
  image.src=`${previewBase()}/pages/${previewPage}?width=${Math.min(2400,Math.round(1600*zoom))}&revision=${encodeURIComponent(previewInfo.revision)}`;
}
$('original-mode').value=localStorage.getItem('pw-original-mode') || (navigator.pdfViewerEnabled===false?'image':'pdf');
$('original-mode').onchange=()=>{localStorage.setItem('pw-original-mode',$('original-mode').value);previewKey='';showView(view);};
$('preview-prev').onclick=()=>{if(previewPage>1){previewPage--;renderPreviewPage();}};
$('preview-next').onclick=()=>{if(previewInfo&&previewPage<previewInfo.pages){previewPage++;renderPreviewPage();}};
$('preview-zoom').onchange=renderPreviewPage;
document.querySelectorAll('[data-view]').forEach(button=>button.onclick=()=>showView(button.dataset.view));
async function loadReport(){const id=currentId,result=await api(fileUrl('report.json'));if(id!==currentId)return;report=result;renderAudit();}
function renderAudit(){
  $('audit-list').replaceChildren();if(!report){$('audit-list').append(node('p',t('audit.pending'),'field-hint'));return;}
  const query=$('audit-search').value.trim().toLowerCase();
  const figures=(report.figure_audit||[]).map(figure=>({id:figure.block_id+' · '+t('audit.figure'),source:figure.labels.map(v=>v.source).join('\n'),target:figure.labels.map(v=>v.target).join('\n'),issues:figure.issues}));
  const allItems=[...(report.translation_audit||[]),...figures];
  const items=allItems.filter(item=>[item.source,item.target,...item.issues].join(' ').toLowerCase().includes(query));
  items.sort((a,b)=>Number(b.issues.length>0)-Number(a.issues.length>0));$('audit-count').textContent=t('audit.count',{count:items.length});
  if(!items.length)$('audit-list').append(node('p',t(query?'audit.noMatch':'audit.noTranslation'),'field-hint'));
  for(const item of items.slice(0,auditLimit)){const details=node('details',undefined,'audit-row');details.open=!!item.issues.length;details.append(node('summary',item.id+(item.issues.length?' · '+t('audit.needsReview'):'')),node('div',t('audit.source'),'audit-label'),node('p',item.source,'audit-source'),node('div',t('audit.target'),'audit-label'),node('p',item.target));if(item.issues.length)details.append(node('p',item.issues.map(message).join('\n'),'audit-issues'));$('audit-list').append(details);}
  $('audit-more').hidden=items.length<=auditLimit;
}
$('audit-search').oninput=()=>{auditLimit=20;renderAudit();};$('audit-more').onclick=()=>{auditLimit+=20;renderAudit();};
$('cancel-job').onclick=async()=>{try{renderJob(await api(`/api/jobs/${currentId}/cancel`,{method:'POST'}));}catch(error){notify(error.message);}};
$('retry-job').onclick=async()=>{try{report=null;previewKey='';renderJob(await api(`/api/jobs/${currentId}/retry`,{method:'POST'}));await refreshJobs();}catch(error){notify(error.message);}};
$('delete-job').onclick=async()=>{if(!window.confirm(t('job.confirmDelete')))return;try{await api(`/api/jobs/${currentId}`,{method:'DELETE'});resetTask();await refreshJobs();notify(t('job.deleted'));}catch(error){notify(error.message);}};

async function initialize(){
  try{english=await api('/locales/en.json');strings=english;config=await api('/api/config');requestedLocale=config.ui_language;await switchLanguage(requestedLocale);fillSettings();await refreshJobs();}
  catch(error){$('service-status').lastElementChild.textContent=t('top.disconnected');notify(error.message||t('err.unexpected'));}
}
await initialize();
setInterval(async()=>{
  if(pollBusy||document.hidden)return;
  if(!jobs.some(job=>activeStatuses.has(job.status))&&!(currentJob&&activeStatuses.has(currentJob.status)))return;
  pollBusy=true;try{await refreshJobs();if(currentId){const job=jobs.find(job=>job.id===currentId);if(job)renderJob(job);}}catch(error){console.warn(error.message);}finally{pollBusy=false;}
},1800);
