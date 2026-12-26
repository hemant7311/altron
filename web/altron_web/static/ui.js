'use strict';
let csrf = '';
const $ = id => document.getElementById(id);
let lastProfileLoaded = false;
let dubbingVoices = [];
let dubbingPiperReady = false;
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

// V25 defense-in-depth: HTML escaping does not block javascript: URL schemes.
// External links are HTTPS-only; invalid or credential-bearing URLs are inert.
function safeExternalHref(value) {
  try {
    const parsed = new URL(String(value ?? ''));
    if (parsed.protocol !== 'https:' || !parsed.hostname || parsed.username || parsed.password) return '#';
    return escapeHtml(parsed.href);
  } catch (_) { return '#'; }
}

let pendingMutations=0;
let navigationLoading=false;
function syncProgress(){
  const indicator=$('ui-progress');
  if(!indicator)return;
  indicator.hidden=!(navigationLoading || pendingMutations>0);
  indicator.textContent=pendingMutations>0?'Saving changes…':'Loading module…';
}
async function api(path, method='GET', data=null) {
  const mutating=method!=='GET';
  if(mutating){pendingMutations++;syncProgress();}
  try{
    const headers = {'Accept':'application/json'};
    if (mutating) { headers['Content-Type']='application/json'; headers['X-CSRF-Token']=csrf; }
    const res = await fetch(path, {method,headers,body:data?JSON.stringify(data):undefined,credentials:'same-origin'});
    const body = await res.json().catch(()=>({}));
    if (!res.ok) throw new Error(body.detail || 'Request failed');
    return body;
  }finally{
    if(mutating){pendingMutations--;syncProgress();}
  }
}
function notice(text){$('alert').textContent=text;}
function fromForm(form){return Object.fromEntries(new FormData(form).entries());}
// V22: A single, accessible route surface; no extra API calls or external effects.
const viewNames={overview:'Command overview',jobs:'Job Hunter',approvals:'Approval queue',drafts:'Content studio',video:'Video publishing',editor:'Video Studio',dubbing:'Dubbing Studio',speech:'Speech & Translation',design:'Design Studio',research:'Research studio',modules:'Modules & health',tasks:'Task queue',security:'Security settings',communications:'Communications',interviews:'Interview Manager',notifications:'Notifications',voice:'Voice Assistant'};
let navigationSequence=0;
let previousNavFocus=null;
function closeNav(restoreFocus=false){
  document.body.classList.remove('mobile-nav-open');
  $('nav-open').setAttribute('aria-expanded','false');
  $('nav-backdrop').hidden=true;
  if(restoreFocus && previousNavFocus && document.contains(previousNavFocus))previousNavFocus.focus();
}
function openNav(){
  if(window.matchMedia('(min-width: 761px)').matches)return;
  previousNavFocus=document.activeElement;
  document.body.classList.add('mobile-nav-open');
  $('nav-open').setAttribute('aria-expanded','true');
  $('nav-backdrop').hidden=false;
  const selected=$('sidebar-nav').querySelector('.nav-btn.active');
  (selected||$('nav-search')).focus();
}
function setView(view){
  if(!Object.prototype.hasOwnProperty.call(viewNames,view))return;
  const sequence=++navigationSequence;
  document.querySelectorAll('.view').forEach(el=>{
    el.hidden=el.id!==view;
    if(el.id!==view)el.removeAttribute('aria-busy');
  });
  document.querySelectorAll('.nav-btn').forEach(button=>{
    const active=button.dataset.view===view;
    button.classList.toggle('active',active);
    if(active)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');
  });
  $('page-title').textContent=viewNames[view];
  $('breadcrumb').textContent=viewNames[view];
  closeNav();
  $('nav-search').value='';filterNavigation('');
  $('alert').textContent='';
  const panel=$(view);
  panel.setAttribute('aria-busy','true');
  navigationLoading=true;syncProgress();
  refresh(view).catch(error=>{
    if(sequence===navigationSequence)notice(`Unable to load ${viewNames[view]}: ${error.message}`);
  }).finally(()=>{
    if(sequence===navigationSequence){panel.removeAttribute('aria-busy');navigationLoading=false;syncProgress();}
  });
}
function filterNavigation(query){
  const q=String(query||'').toLocaleLowerCase().trim();
  let shown=0;
  $('sidebar-nav').querySelectorAll('.nav-section').forEach(section=>{
    let visible=0;
    section.querySelectorAll('.nav-btn').forEach(button=>{
      const matches=button.textContent.toLocaleLowerCase().includes(q);
      button.hidden=!matches;
      if(matches){visible++;shown++;}
    });
    section.hidden=visible===0;
  });
  $('nav-empty').hidden=shown!==0;
}
function renderList(target, items, render){$(target).innerHTML=items.length?items.map(render).join(''):'<div class="record"><p>No verified records yet.</p></div>';}
async function refresh(view){if(view==='communications'){await refreshCommunications();}
if(view==='interviews'){await refreshInterviews();}
if(view==='notifications'){await refreshNotifications();}
if(view==='overview'){const data=await api('/api/overview');$('metric-jobs').textContent=data.verified_applications;$('metric-approvals').textContent=data.pending_approvals;$('metric-drafts').textContent=data.content_drafts;$('metric-posts').textContent=data.published_posts;}
 if(view==='design'){
   const [data,caps,assets]=await Promise.all([api('/api/design/jobs'),api('/api/design/capabilities'),api('/api/design/assets')]);
   refreshAssetPicker(assets.items);
   $('design-capabilities').textContent=`Image templates: ${caps.pillow_available?'ready':'Pillow missing'} • Motion engine: ${caps.ffmpeg_available&&caps.ffprobe_available?'ready':'FFmpeg missing'} • Templates: ${(caps.motion_templates||[]).join(', ')} • Offline render only.`;
   renderList('design-jobs-list',data.items,r=>`<div class="record design-card"><div class="application-record-head"><strong>Design #${r.id}</strong><span class="review-state">${escapeHtml(r.state)}</span></div><small>${escapeHtml(r.created_at)}</small>${r.error_code?`<p class="review-warning">${escapeHtml(r.error_code)} — check local dependencies and create a new render.</p>`:''}${r.state==='RENDERED'?(r.output_file.endsWith('.png')?`<img loading="lazy" alt="Rendered graphic design ${r.id}" src="/api/design/jobs/${r.id}/output">`:`<video controls preload="metadata" src="/api/design/jobs/${r.id}/output"></video>`)+`<a href="/api/design/jobs/${r.id}/output" target="_blank" rel="noopener">Open private output</a>`:''}</div>`);
 }
 if(view==='editor'){
   const results=await api('/api/media-edits');
   renderList('media-edits-list',results.items,r=>`<div class="record"><div class="application-record-head"><strong>Render #${r.id}</strong><span class="review-state">${escapeHtml(r.state)}</span></div><p>${escapeHtml(r.created_at)} · ${escapeHtml(r.result_name||'Render not yet complete')}</p>${r.result_duration?`<small>Actual output duration: ${Number(r.result_duration).toFixed(2)} seconds</small>`:''}${r.error_code?`<p class="review-warning">${escapeHtml(r.error_code)} — inspect the input or queue a NEW job</p>`:''}${r.state==='RENDERED'?`<div><video controls preload="metadata" style="max-width:100%;max-height:350px;border-radius:12px" src="/api/media-edits/${r.id}/output"></video><p><a href="/api/media-edits/${r.id}/output" target="_blank" rel="noopener">Open private MP4 output</a></p></div>`:''}</div>`);
 }
 if(view==='dubbing'){
   const [items,caps]=await Promise.all([api('/api/dubbing/jobs'),api('/api/dubbing/capabilities')]);
   $('dubbing-capabilities').textContent=`eSpeak: ${caps.offline_tts_available?'available':'not installed'} • Piper: ${caps.piper_available?'installed':'not installed'} • Local voice models: ${(caps.piper_voices||[]).length} • FFmpeg: ${caps.ffmpeg_available?'available':'not installed'} • Subtitle review required.`;
   dubbingVoices = caps.piper_voices || [];
   dubbingPiperReady = Boolean(caps.piper_available && dubbingVoices.length);
   $('dubbing-voice-engine').querySelector('[value="piper"]').disabled=!dubbingPiperReady;
   if(!dubbingPiperReady)$('dubbing-voice-engine').value='espeak';
   updateDubbingVoicePicker();
   renderList('dubbing-jobs-list',items.items,r=>`<div class="record"><div class="application-record-head"><strong>Dub #${r.id}</strong><span class="review-state">${escapeHtml(r.state)}</span></div><p>${escapeHtml(r.created_at)} • ${escapeHtml(r.result_name||'Waiting for worker')}</p>${r.result_duration?`<small>Output: ${Number(r.result_duration).toFixed(2)} seconds</small>`:''}${r.error_code?`<p class="review-warning">${escapeHtml(r.error_code)} — review input SRT, then queue a new job.</p>`:''}${r.state==='RENDERED'?`<video controls preload="metadata" style="max-width:100%;max-height:350px;border-radius:12px" src="/api/dubbing/jobs/${r.id}/output"></video><p><a href="/api/dubbing/jobs/${r.id}/output" target="_blank" rel="noopener">Open private dubbed MP4</a></p>`:''}</div>`);
 }
 if(view==='speech'){
   const [response,caps]=await Promise.all([api('/api/speech/jobs'),api('/api/speech/capabilities')]);
   const ready=caps.automatic_transcription_ready;
   $('speech-whisper-ready').textContent=ready?'Installed & ready':'Model not configured';
   $('speech-translation-ready').textContent=caps.argos_installed_directions.length?caps.argos_installed_directions.join(', '):'No Argos language packs';
   $('speech-run-button').disabled=!ready;
   $('speech-submit-note').textContent=ready?'Ready for offline queue. Enable the local worker to process jobs.':'Install faster-whisper and set ALTRON_WHISPER_MODEL_DIR to a valid local model folder first.';
   renderList('speech-jobs-list',response.items,r=>`<div class="record speech-job" data-speech-id="${r.id}">
     <div class="application-record-head"><strong>Transcription #${r.id} • ${escapeHtml(r.video_file)}</strong><span class="review-state">${escapeHtml(r.state.replaceAll('_',' '))}</span></div>
     <p>${escapeHtml(r.created_at)} • Target: ${escapeHtml(r.target_language.toUpperCase())} ${r.detected_language?'• Detected: '+escapeHtml(r.detected_language):''}</p>
     <small>${r.cue_count?`${r.cue_count} subtitle cues • `:''}${escapeHtml(r.engine||'Waiting for offline worker')}</small>
     ${r.error_code?`<p class="review-warning">Processing failed: ${escapeHtml(r.error_code)}. Correct the problem and create a new job.</p>`:''}
     ${['READY_FOR_REVIEW','APPROVED'].includes(r.state)?`<div class="speech-review">
       <p><a href="/api/speech/jobs/${r.id}/subtitles/source" target="_blank" rel="noopener">Inspect original transcript (.srt)</a> <a href="/api/speech/jobs/${r.id}/subtitles/target" target="_blank" rel="noopener">Inspect translated subtitles (.srt)</a></p>
       ${r.state==='READY_FOR_REVIEW'?`<form class="speech-review-form"><label class="check checkline"><input name="transcript_checked" type="checkbox" required> I reviewed and checked the original transcript/timings</label><label class="check checkline"><input name="translation_checked" type="checkbox" required> I reviewed the final subtitles and translation</label><label class="check checkline"><input name="rights_checked" type="checkbox" required> I confirm permission to dub this content</label><button class="primary" type="submit">Approve SRT for dubbing</button></form>`:`<p><b>Approved file:</b> <code>${escapeHtml(r.approved_srt)}</code></p><button class="outline use-speech-dub" type="button" data-file="${escapeHtml(r.approved_srt)}" data-video="${escapeHtml(r.video_file)}" data-lang="${escapeHtml(r.target_language)}">Use in Dubbing Studio</button>`}</div>`:''}
     </div>`);
 }
 if(view==='video'){
   const [releases,drafts]=await Promise.all([api('/api/video-publishing'),api('/api/drafts')]);
   const approved=drafts.items.filter(d=>d.state==='APPROVED'&&['YouTube','Instagram'].includes(d.platform));
   const selector=$('video-draft-select'), previously=selector.value;selector.replaceChildren();
   for(const d of approved){const option=document.createElement('option');option.value=String(d.id);option.textContent=`${d.platform} • #${d.id} • ${d.title}`;selector.appendChild(option);}
   if(approved.some(d=>String(d.id)===previously))selector.value=previously;
   if(!approved.length){const opt=document.createElement('option');opt.value='';opt.textContent='Approve a YouTube or Instagram draft in Content Studio first';selector.appendChild(opt);}
   $('video-capability-note').textContent=`YouTube private upload: ${releases.capabilities.youtube_private_upload_configured?'Credentials configured':'Not configured'}; Instagram Reels: ${releases.capabilities.instagram_reels_configured?'Credentials configured':'Not configured'}. No secrets are displayed.`;
   renderList('video-release-list',releases.items,r=>{
     const canExecute=r.state==='AUTHORIZED';const checkable=['CONTAINER_CREATED','PROCESSING'].includes(r.state);
     return `<div class="record" data-video-id="${r.draft_id}">
       <div class="application-record-head"><strong>${escapeHtml(r.platform)} • Draft #${r.draft_id}</strong><span class="review-state">${escapeHtml(r.state.replaceAll('_',' '))}</span></div>
       <p>Asset: ${escapeHtml(r.asset_reference)}</p>
       ${r.provider_id?`<small>Provider ID: ${escapeHtml(r.provider_id)}</small>`:''}
       ${r.error_code?`<p class="review-warning">${escapeHtml(r.error_code)} — reconcile on platform, do not retry.</p>`:''}
       ${r.state==='UPLOADED_PRIVATE_VERIFIED'?'<p class="muted">YouTube private upload verified. This is NOT a publicly published video.</p>':''}
       <div class="actions">
         ${canExecute?`<button class="primary video-act" data-action="execute" data-id="${r.draft_id}">Start ${r.platform==='YouTube'?'PRIVATE YouTube upload':'Instagram container creation'}</button><button class="outline video-act" data-action="cancel" data-id="${r.draft_id}">Cancel unsent</button>`:''}
         ${checkable?`<button class="outline video-act" data-action="check" data-id="${r.draft_id}">Check Instagram processing</button>`:''}
         ${r.state==='READY_TO_PUBLISH'?`<button class="primary video-act" data-action="publish" data-id="${r.draft_id}">FINAL approval: Publish Reel</button>`:''}
         <button class="outline video-act" data-action="history" data-id="${r.draft_id}">Audit trail</button>
       </div><div class="video-history" aria-live="polite"></div></div>`;
   });
 }
 if(view==='jobs'){const discovery=await api('/api/discovered-jobs');renderList('discovered-jobs-list',discovery.items,j=>`<div class="record"><strong>${escapeHtml(j.title)}</strong><p>${escapeHtml(j.company)} · ${escapeHtml(j.provider)} · ${escapeHtml(j.location)}</p><small>${escapeHtml(j.source_state)} · Not applied</small><p><a href="${safeExternalHref(j.url)}" target="_blank" rel="noopener noreferrer">Open original job</a></p><div class="actions"><button class="outline prepare-application" data-source="ats" data-id="${j.id}">Prepare draft</button></div></div>`);const leads=await api('/api/job-leads');renderList('job-leads-list',leads.items,j=>`<div class="record"><strong>${escapeHtml(j.title)}</strong><p>${escapeHtml(j.company)} · ${escapeHtml(j.platform)} · ${escapeHtml(j.location)}</p><small>${escapeHtml(j.source_state)} · ${j.match_score === null ? 'Match unknown' : `Skills overlap: ${escapeHtml(j.match_score)}%`}</small><p><a href="${safeExternalHref(j.url)}" target="_blank" rel="noopener noreferrer">Open original listing</a></p><div class="actions"><button class="outline prepare-application" data-source="manual" data-id="${j.id}">Prepare draft</button></div></div>`);await refreshProfileAndDrafts();const data=await api('/api/jobs');renderList('jobs-list',data.jobs,j=>`<div class="record"><strong>${escapeHtml(j.title)}</strong><p>${escapeHtml(j.company)} · ${escapeHtml(j.platform)}</p><small>Confirmation: ${escapeHtml(j.confirmation_id)} · ${escapeHtml(j.applied_at)}</small></div>`);}
 if(view==='approvals'){const data=await api('/api/approvals');renderList('approvals-list',data.items,a=>`<div class="record"><strong>${escapeHtml(a.kind)} · ${escapeHtml(a.state)}</strong><p>${escapeHtml(a.description)}</p><small>${escapeHtml(a.created_at)}</small>${a.state==='PENDING'?`<div class="actions"><button class="outline decision" data-id="${a.id}" data-decision="APPROVED">Approve record</button><button class="outline decision" data-id="${a.id}" data-decision="REJECTED">Reject</button></div>`:''}</div>`);}
 if(view==='research'){
   const sources=await api('/api/research/sources');
   const selector=$('research-source-select');
   const chosen=selector.value;
   selector.replaceChildren();
   for(const source of sources.sources){const option=document.createElement('option');option.value=source.key;option.textContent=`${source.publisher} — ${source.category}`;selector.appendChild(option);}
   if(sources.sources.some(x=>x.key===chosen))selector.value=chosen;
   $('research-source-note').textContent=sources.verification_notice;
   const result=await api('/api/research/articles');
   renderList('research-list',result.items,a=>`<div class="record research-article" data-article-id="${a.id}">
      <div class="application-record-head"><strong>${escapeHtml(a.title)}</strong><span class="review-state">${escapeHtml(a.category)}</span></div>
      <p>${escapeHtml(a.summary||'No source summary supplied.')}</p>
      <p class="research-source">${escapeHtml(a.publisher)} · ${escapeHtml(a.published_at)} · Priority ${escapeHtml(a.priority_score)} (heuristic)</p>
      <p><a href="${safeExternalHref(a.url)}" target="_blank" rel="noopener noreferrer">Review original publisher article</a></p>
      <small>${a.editorial_status==='EDITOR_REVIEWED'?'Owner editorial review recorded':'Claims not independently verified · Review required'}</small>
      ${a.editorial_status==='NEEDS_FACT_CHECK' ? `<form class="research-review-form vertical-form">
        <label>Editorial review note (what did you verify?)<textarea name="note" minlength="10" maxlength="1000" required rows="2" placeholder="I read the publisher article and reviewed the claims for drafting…"></textarea></label>
        <label class="checkline"><input name="checked" type="checkbox" required> I have reviewed the original source and its claims.</label>
        <button class="outline" type="submit">Record editorial review</button></form>`:
        `<form class="research-draft-form vertical-form"><label>Prepare a content template for<select name="platform">${['YouTube','Instagram','Facebook','Pinterest','LinkedIn','Quora'].map(p=>`<option>${p}</option>`).join('')}</select></label><button class="primary" type="submit">Create content draft</button></form>`}
      </div>`);
 }
 if(view==='drafts'){
   const [data,plans,pub]=await Promise.all([api('/api/drafts'),api('/api/content-plans'),api('/api/social-publishing')]);
   const publishByDraft=new Map(pub.items.map(item=>[item.draft_id,item]));
   $('social-publishing-note').textContent=pub.capabilities.facebook_page_text_enabled?'Facebook Page text adapter configured. Owner review and final consent still required.':'Facebook Page publishing disabled: set authorized Page ID and access token on the server. No credentials are stored in the UI.';
   renderList('drafts-list',data.items,d=>`<div class="record content-draft" data-draft-id="${d.id}">
      <div class="application-record-head"><strong>${escapeHtml(d.platform)} · ${escapeHtml(d.title)}</strong><span class="review-state">${escapeHtml(d.state)}</span></div>
      <p class="content-body">${escapeHtml(d.body)}</p>
      ${d.source_url?`<p><a href="${safeExternalHref(d.source_url)}" target="_blank" rel="noopener noreferrer">Original source</a></p>`:''}
      <small>${publishByDraft.get(d.id)?.state==='PUBLISHED_VERIFIED'?'Facebook provider read-back verified':'Not provider-verified'} · ${escapeHtml(d.created_at)}</small>
      ${d.state==='DRAFT'?`<form class="social-edit vertical-form"><label>Final title<input name="title" value="${escapeHtml(d.title)}" maxlength="200" required></label><label>Final copy (remove editorial instructions before approval)<textarea name="body" rows="7" maxlength="10000" required>${escapeHtml(d.body)}</textarea></label><button class="outline" type="submit">Save edited copy</button></form>`:''}
      ${d.platform==='Facebook' && d.state==='APPROVED' ? (()=>{const delivery=publishByDraft.get(d.id);const state=delivery?.state||'NOT_AUTHORIZED';return `<div class="social-publish"><span class="review-state">${escapeHtml(state)}</span><p class="muted">Only original source-reviewed text can be sent. No automated retries. Keep a verified source URL in the final post. A post is only counted after provider read-back.</p>
       ${!delivery || delivery.state==='CANCELLED'?`<form class="social-authorize vertical-form"><div class="social-checks"><label><input type="checkbox" name="fact_checked" required> I checked claims against the original source.</label><label><input type="checkbox" name="rights_checked" required> I own or have rights to publish this text.</label><label><input type="checkbox" name="send_consent" required> I authorize external Facebook Page posting of this exact text.</label></div><button class="outline" type="submit">Authorize external publishing</button></form>`:''}
       ${state==='AUTHORIZED'?`<button class="primary social-execute" data-id="${d.id}" ${pub.capabilities.facebook_page_text_enabled?'':'disabled'}>Publish once to Facebook Page</button><button class="outline social-cancel" data-id="${d.id}">Cancel authorization</button>`:''}
       ${state==='OUTCOME_UNKNOWN'||state==='SENDING'?'<p class="review-warning">Outcome unknown. Do not retry; reconcile in Facebook Page management.</p>':''}
       ${state==='PUBLISHED_VERIFIED'?`<small>Verified post ID: ${escapeHtml(delivery.provider_post_id)}</small>`:''}
       <button class="outline social-history-button" data-id="${d.id}">View audit trail</button><div class="social-history" aria-live="polite"></div></div>`})():''}
      ${d.state==='DRAFT'?`<form class="content-approval-form vertical-form"><label class="checkline"><input type="checkbox" name="source_checked" required> Source reviewed</label><label class="checkline"><input type="checkbox" name="text_checked" required> Content edited and checked</label><label class="checkline"><input type="checkbox" name="rights_checked" required> Media and publishing rights checked</label><button class="outline" type="submit">Approve draft for local planning</button></form>`:
      `<form class="content-plan-form vertical-form"><label>Publishing date (IST)<input type="date" name="day" required></label><label>Publishing time (IST)<input type="time" name="local_time" min="18:00" max="18:59" value="18:30" required></label><button class="outline" type="submit">Add local calendar plan</button></form>`}
      </div>`);
   renderList('content-plans-list',plans.items,p=>`<div class="record"><strong>${escapeHtml(p.platform)} · ${escapeHtml(p.title)}</strong><p>${escapeHtml(new Date(p.planned_for_utc).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'}))} IST</p><small>Local plan only · Not published</small></div>`);
 }
 if(view==='tasks'){const data=await api('/api/tasks');renderList('tasks-list',data.items,t=>`<div class="record"><strong>${escapeHtml(t.task_type)} · ${escapeHtml(t.state)}</strong><p>Task ${t.id} · attempts ${t.attempt}/${t.max_attempts}</p><small>${escapeHtml(t.error||t.result||'Awaiting worker')}</small></div>`);}
 if(view==='modules'){const data=await api('/api/modules');renderList('modules-list',data.modules,m=>`<div class="record"><strong>${escapeHtml(m.name)}</strong><p>${escapeHtml(m.status)}</p></div>`);}
 if(view==='security')await refreshSecurityHealth();} 
async function refreshProfileAndDrafts(){
  const [profile, result, reviews, submissions] = await Promise.all([api('/api/applicant-profile'),api('/api/application-drafts'),api('/api/application-reviews'),api('/api/application-submissions')]);
  const reviewById=new Map(reviews.items.map(r=>[r.draft_id,r]));
  const submitById=new Map(submissions.items.map(s=>[s.draft_id,s]));
  const leverEnabled=submissions.capabilities.lever_enabled===true;
  renderList('submission-status-list', submissions.items, s=>`<div class="record"><strong>Draft ${escapeHtml(s.draft_id)} · ${escapeHtml(s.provider)}</strong><p>${escapeHtml(s.state)}</p><small>${s.confirmation_id?'Provider application ID: '+escapeHtml(s.confirmation_id):'No verified receipt yet'}${s.error_code?' · '+escapeHtml(s.error_code):''}</small></div>`);
  const counts={ready:0,approved:0,reported:0,outdated:0,extReady:0,extVerified:0,extUncertain:0};
  for(const record of reviews.items){
    const external=submitById.get(record.draft_id);
    if(external){
      if(external.state==='AUTHORIZED')counts.extReady++;
      if(external.state==='SUBMITTED_VERIFIED')counts.extVerified++;
      if(['OUTCOME_UNKNOWN','SENDING'].includes(external.state))counts.extUncertain++;
      continue;
    }
    if(record.status==='REVIEW_REQUIRED')counts.ready++;
    if(record.status==='APPROVED_FOR_MANUAL')counts.approved++;
    if(record.status==='USER_REPORTED_UNVERIFIED')counts.reported++;
    if(record.status==='REPREPARE_REQUIRED')counts.outdated++;
  }
  $('application-review-summary').textContent=`${counts.ready} need review · ${counts.approved} approved for manual use · ${counts.extReady} authorized external · ${counts.extVerified} provider-confirmed · ${counts.extUncertain} uncertain · ${counts.reported} user-reported (unverified) · ${counts.outdated} outdated`;
  if (!lastProfileLoaded || !document.activeElement.closest?.('#applicant-profile-form')) {
    const form=$('applicant-profile-form');
    for(const name of ['full_name','email','phone','current_city','notice_period','resume_label']) form.elements[name].value=profile[name]||'';
    form.elements.skills.value=(profile.skills||[]).join(', ');
    form.elements.target_roles.value=(profile.target_roles||[]).join(', ');
    form.elements.experience_years.value=profile.experience_years??'';
    lastProfileLoaded=true;
  }
  $('profile-note').textContent=profile.configured?'Profile saved locally. Review all details before using in a draft.':'No applicant profile saved. Fill in only real details.';
  renderList('application-drafts-list',result.items,d=>{
    const review=reviewById.get(d.id)||{status:'REVIEW_REQUIRED'};
    const external=submitById.get(d.id);
    const state=external?.state||review.status;
    const canApprove=state==='REVIEW_REQUIRED';
    const canReport=review.status==='APPROVED_FOR_MANUAL'&&!external;
    const leverDraft=d.job_source==='ats' && d.ats_provider==='Lever';
    const canAuthorize=leverDraft&&review.status==='APPROVED_FOR_MANUAL'&&!external;
    const canExecute=external?.state==='AUTHORIZED'&&leverEnabled&&submissions.capabilities.enabled_site===external.board;
    const badges={REVIEW_REQUIRED:'Review required',REPREPARE_REQUIRED:'Outdated — prepare again',
      APPROVED_FOR_MANUAL:'Approved for manual application',USER_REPORTED_UNVERIFIED:'Owner-reported • unverified',
      AUTHORIZED:'External permission saved • not sent',SENDING:'External attempt in progress',
      SUBMITTED_VERIFIED:'Provider-confirmed submission',OUTCOME_UNKNOWN:'Provider outcome uncertain'};
    return `<div class="record application-record" data-draft-id="${d.id}">
      <div class="application-record-head"><strong>${escapeHtml(d.job_title)}</strong><span class="review-state ${escapeHtml(state.toLowerCase().replaceAll('_','-'))}">${escapeHtml(badges[state]||state)}</span></div>
      <p>${escapeHtml(d.company)} · ${escapeHtml(d.job_source)}</p>
      <small>${d.match_score===null?'Skill overlap unknown':`${escapeHtml(d.match_score)}% skills overlap (not eligibility)`} · NOT PROVIDER VERIFIED</small>
      <details><summary>Review cover letter and eligibility notes</summary>
        <pre class="cover-preview">${escapeHtml(d.cover_letter)}</pre>
        <p>Matched skills: ${escapeHtml(d.matched_skills.join(', ')||'Unknown')}</p>
        <p>Missing skills: ${escapeHtml(d.missing_skills.join(', ')||'Unknown')}</p>
        <ul>${d.review_notes.map(note=>`<li>${escapeHtml(note)}</li>`).join('')}</ul>
      </details>
      ${canApprove?`<fieldset class="review-checks"><legend>Owner verification checklist</legend>
        <label><input type="checkbox" name="job_checked"> I checked the real listing and company details.</label>
        <label><input type="checkbox" name="profile_checked"> My qualifications and profile are accurate.</label>
        <label><input type="checkbox" name="letter_checked"> I reviewed the draft and screening requirements.</label>
        <label><input type="checkbox" name="resume_handled"> I will attach my genuine resume during manual submission.</label>
      </fieldset>`:''}
      ${state==='REPREPARE_REQUIRED'?'<p class="review-warning">Profile or listing changed. Prepare the draft again before approval.</p>':''}
      ${state==='USER_REPORTED_UNVERIFIED'?`<p class="review-warning">Only self-reported. ${review.user_reference?'Reference provided by owner: '+escapeHtml(review.user_reference):'No reference entered.'} Independent platform confirmation is not available.</p>`:''}
      <div class="actions"><button class="outline copy-letter" data-id="${d.id}">Copy cover letter</button>
      ${canApprove?`<button class="primary approve-application" data-id="${d.id}">Approve for manual submission</button>`:''}
      ${canReport?`<button class="primary report-manual" data-id="${d.id}">Record manual submission (unverified)</button>`:''}
      <button class="outline view-application-history" data-id="${d.id}">View audit history</button></div>
      ${canAuthorize?`<fieldset class="review-checks external-checks"><legend>External submission — separate authorization</legend>
        <label><input type="checkbox" name="external_send_consent"> I authorize sending my profile, cover letter and resume to this employer through its official API.</label>
        <label><input type="checkbox" name="application_form_checked"> I checked all required form questions and privacy/consent terms with this employer.</label>
        <label><input type="checkbox" name="resume_confirmed"> My genuine PDF is present in the private resumes directory and reviewed.</label>
        <button class="outline authorize-external" data-id="${d.id}">Authorize one ATS submission attempt</button>
      </fieldset>`:''}
      ${external?`<div class="external-status" role="status"><strong>Provider delivery: ${escapeHtml(external.state)}</strong>
      <p>${external.state==='SUBMITTED_VERIFIED'?'Lever returned confirmation: '+escapeHtml(external.confirmation_id):external.state==='OUTCOME_UNKNOWN'?'Delivery cannot be confirmed. Do not retry or apply again without checking the employer first.':external.state==='SENDING'?'Attempt in progress or interrupted; do not retry.':external.state==='AUTHORIZED'?'Explicit permission saved; no data sent yet.':''}</p>
      ${canExecute?`<button class="primary execute-external" data-id="${d.id}">Submit once through authorized Lever API</button>`:''}
      ${external.state==='AUTHORIZED'?`<button class="outline cancel-external" data-id="${d.id}">Cancel unsent authorization</button>`:''}
      <button class="outline view-external-history" data-id="${d.id}">View delivery audit</button>
      <div class="external-history" role="status"></div>
      ${external.state==='AUTHORIZED'&&!canExecute?'<p class="muted">Employer API credentials are not enabled for this board. Use the official website manually only after resolving this authorization path.</p>':''}</div>`:''}
      ${leverDraft&&!external&&!canAuthorize?'<p class="muted">External ATS option available only after owner review approval.</p>':''}
      ${!leverDraft?'<p class="muted">Manual submission through original platform is required. No authorized automatic connector is connected.</p>':''}
      <div class="application-history" role="status"></div>
      <p><a href="${safeExternalHref(d.application_url)}" target="_blank" rel="noopener noreferrer">Open original job and apply manually</a></p>
    </div>`;
  });
}

// V21: no outbound notifications; only owner-authenticated local status.
let voiceRecognition = null;
let latestVoiceResponse = '';
let notificationTimerStarted = false;
async function updateNotificationBadge(){
  if ($('workspace').hidden) return;
  const result=await api('/api/notifications');
  $('notification-unread').textContent=String(result.summary.unread);
  $('notification-unread').classList.toggle('has-alerts',result.summary.unread>0);
  $('notification-unread').setAttribute('aria-label',`${result.summary.unread} unread notifications`);
}
async function refreshNotifications(){
  // Reconcile local records; this POST never dispatches external actions.
  await api('/api/notifications/sync','POST');
  const data=await api('/api/notifications');
  $('notification-summary').textContent=`${data.summary.unread} unread · ${data.summary.urgent} urgent · ${data.summary.important} important · Local only`;
  renderList('notification-list',data.items,n=>`<div class="record notification-card notification-${escapeHtml(n.severity)}">
    <div class="application-record-head"><strong>${escapeHtml(n.title)}</strong><span class="review-state">${escapeHtml(n.severity)} · ${escapeHtml(n.state)}</span></div>
    <p>${escapeHtml(n.details)}</p><small>Local record · ${escapeHtml(n.created_at)}</small>
    <div class="actions"><button type="button" class="outline notification-open" data-view-target="${escapeHtml(n.view_name)}">Open module</button>
    ${n.state==='UNREAD'?`<button type="button" class="outline notification-read" data-id="${n.id}">Mark read</button>`:''}</div></div>`);
  await updateNotificationBadge();
}
$('refresh-notifications').addEventListener('click',()=>refreshNotifications().catch(e=>notice(e.message)));
$('notification-list').addEventListener('click',async event=>{
  const btn=event.target.closest('button');if(!btn)return;
  if(btn.classList.contains('notification-open')){setView(btn.dataset.viewTarget);return;}
  if(btn.classList.contains('notification-read')){
    try{await api(`/api/notifications/${btn.dataset.id}/acknowledge`,'POST');await refreshNotifications();}
    catch(e){notice(e.message);}
  }
});
$('voice-command-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const form=fromForm(event.target);
  try{
    const result=await api('/api/voice/command','POST',form);
    latestVoiceResponse=result.response;
    $('voice-answer').textContent=result.response;
    $('voice-read-aloud').disabled=false;
    // Only navigate to a read-only view, never invoke an external action.
    if(result.view_name) $('voice-answer').dataset.viewName=result.view_name;
  }catch(e){$('voice-answer').textContent=`Unable to get local status: ${e.message}`;latestVoiceResponse='';$('voice-read-aloud').disabled=true;}
});
document.querySelectorAll('.voice-example').forEach(button=>button.addEventListener('click',()=>{
  $('voice-command-input').value=button.dataset.command;setView('voice');$('voice-command-input').focus();
}));
$('voice-listen').addEventListener('click',()=>{
  const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!Recognition){$('voice-mic-status').textContent='Speech recognition is not supported by this browser. Please type instead.';return;}
  if(voiceRecognition){$('voice-mic-status').textContent='Microphone is already active.';return;}
  const rec=new Recognition();
  voiceRecognition=rec;rec.lang=$('voice-language').value==='en-IN'?'en-IN':'hi-IN';
  rec.continuous=false;rec.interimResults=false;rec.maxAlternatives=1;
  rec.onresult=event=>{
    const transcript=event.results?.[0]?.[0]?.transcript;
    if(typeof transcript==='string' && transcript.length<=240){
      $('voice-command-input').value=transcript;
      $('voice-mic-status').textContent='Dictation ready. Review the text and click Get real status.';
    }
  };
  rec.onerror=event=>{$('voice-mic-status').textContent=`Dictation unavailable (${String(event.error||'error')}). Type your command instead.`;};
  rec.onend=()=>{voiceRecognition=null;$('voice-stop').disabled=true;};
  $('voice-stop').disabled=false;
  $('voice-mic-status').textContent='Listening once…';
  try{rec.start();}catch(e){voiceRecognition=null;$('voice-stop').disabled=true;$('voice-mic-status').textContent='Unable to start microphone. Type your command instead.';}
});
$('voice-stop').addEventListener('click',()=>{if(voiceRecognition) voiceRecognition.stop();$('voice-mic-status').textContent='Microphone stopped.';});
$('voice-read-aloud').addEventListener('click',()=>{
  if(!latestVoiceResponse || !('speechSynthesis' in window)) {notice('Browser speech output is unavailable.');return;}
  window.speechSynthesis.cancel();const utterance=new SpeechSynthesisUtterance(latestVoiceResponse);
  utterance.lang=$('voice-language').value==='hi-IN'?'hi-IN':'en-IN';
  utterance.rate=0.95;window.speechSynthesis.speak(utterance);
});
// Poll only while the owner dashboard is open. No browser push, SMS or email.
function startNotificationPolling(){
  if(notificationTimerStarted)return;
  notificationTimerStarted=true;
  updateNotificationBadge().catch(()=>{});
  window.setInterval(()=>{
    if(!$('workspace').hidden){
      api('/api/notifications/sync','POST').then(updateNotificationBadge).catch(()=>{});
    }
  },60000);
}

async function showWorkspace(){try {const result=await api('/api/me');$('user-email').textContent=result.email;csrf=result.csrf;$('auth').hidden=true;$('workspace').hidden=false;setView('overview');startNotificationPolling();}catch{$('auth').hidden=false;$('workspace').hidden=true;}}
async function bootstrap(){const status=await api('/api/setup-status');if(status.needs_setup){$('setup-token-wrap').hidden=false;$('auth-submit').textContent='Create private admin';$('auth-message').textContent='First-run setup: enter your one-time token and choose strong credentials.';$('auth-form').dataset.setup='yes';}await showWorkspace();}
$('auth-form').addEventListener('submit',async ev=>{ev.preventDefault();$('auth-error').textContent='';const form=fromForm(ev.currentTarget);try{if(ev.currentTarget.dataset.setup==='yes'){await api('/api/setup','POST',form);ev.currentTarget.dataset.setup='no';$('setup-token-wrap').hidden=true;$('auth-submit').textContent='Secure sign in';$('auth-message').textContent='Admin created. Sign in with your credentials.';}else{const result=await api('/api/login','POST',form);csrf=result.csrf;await showWorkspace();}}catch(e){$('auth-error').textContent=e.message;}});
$('sidebar-nav').addEventListener('click',e=>{const button=e.target.closest('[data-view]');if(button && !button.hidden){setView(button.dataset.view);if(window.innerWidth<=760)$('main-content').focus();}});
document.querySelectorAll('.quick-nav').forEach(b=>b.addEventListener('click',()=>setView(b.dataset.go)));
$('nav-open').addEventListener('click',openNav);
$('nav-close').addEventListener('click',()=>closeNav(true));
$('nav-backdrop').addEventListener('click',()=>closeNav(true));
$('nav-search').addEventListener('input',e=>filterNavigation(e.target.value));
$('nav-search').addEventListener('keydown',event=>{
  if(event.key==='Enter'){
    const first=$('sidebar-nav').querySelector('.nav-btn:not([hidden])');
    if(first){event.preventDefault();setView(first.dataset.view);$('main-content').focus();}
  }
});
document.addEventListener('keydown',event=>{
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k' && !$('workspace').hidden){
    event.preventDefault();
    if(!window.matchMedia('(min-width: 761px)').matches)openNav();
    $('nav-search').focus();$('nav-search').select();
  }
  if(event.key==='Escape' && document.body.classList.contains('mobile-nav-open')){event.preventDefault();closeNav(true);}
  if(event.key==='Tab' && document.body.classList.contains('mobile-nav-open')){
    const tabbables=Array.from($('app-sidebar').querySelectorAll('button:not([disabled]):not([hidden]),input:not([disabled])')).filter(el=>!el.closest('[hidden]') && el.getClientRects().length);
    if(tabbables.length){const first=tabbables[0],last=tabbables[tabbables.length-1];
      if(event.shiftKey&&document.activeElement===first){event.preventDefault();last.focus();}
      else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first.focus();}
    }
  }
});
window.addEventListener('resize',()=>{if(window.innerWidth>760 && document.body.classList.contains('mobile-nav-open'))closeNav();});
$('logout').addEventListener('click',async()=>{try{await api('/api/logout','POST');csrf='';location.reload();}catch(e){notice(e.message);}});
$('approval-form').addEventListener('submit',async e=>{e.preventDefault();try{await api('/api/approvals','POST',fromForm(e.target));e.target.reset();notice('Approval request recorded. No external action performed.');await refresh('approvals');}catch(err){notice(err.message);}});
$('approvals-list').addEventListener('click',async e=>{const btn=e.target.closest('.decision');if(!btn)return;try{await api(`/api/approvals/${btn.dataset.id}/decision`,'POST',{decision:btn.dataset.decision});notice('Decision saved. External action NOT sent.');await refresh('approvals');}catch(err){notice(err.message);}});
$('draft-form').addEventListener('submit',async e=>{e.preventDefault();try{await api('/api/drafts','POST',fromForm(e.target));e.target.reset();notice('Draft saved locally; not published.');await refresh('drafts');}catch(err){notice(err.message);}});
for(const [id,path] of [['password-form','/api/change-password'],['email-form','/api/change-email']]){$(id).addEventListener('submit',async e=>{e.preventDefault();try{await api(path,'POST',fromForm(e.target));csrf='';location.reload();}catch(err){notice(err.message);}});}
bootstrap().catch(e=>{$('auth-error').textContent=e.message;});

$('task-form').addEventListener('submit',async e=>{e.preventDefault();try{const url=fromForm(e.target).url;await api('/api/tasks','POST',{task_type:'source_triage',payload:{url}});e.target.reset();notice('Local triage task queued. No external network request made.');await refresh('tasks');}catch(err){notice(err.message);}});

$('job-lead-form').addEventListener('submit',async e=>{e.preventDefault();const raw=fromForm(e.target);try{const skills=raw.skills.split(',').map(s=>s.trim()).filter(Boolean);await api('/api/job-leads','POST',{platform:raw.platform,url:raw.url,title:raw.title,company:raw.company,location:raw.location,required_skills:skills});e.target.reset();notice('Job URL saved for review. Not verified or submitted.');await refresh('jobs');}catch(err){notice(err.message);}});

$('job-feed-form').addEventListener('submit',async e=>{e.preventDefault();try{const data=fromForm(e.target);const result=await api('/api/discovered-jobs/sync','POST',data);notice(`Imported ${result.new} new public job links; none applied. Feed listings require review.`);await refresh('jobs');}catch(err){notice(err.message);}});


$('applicant-profile-form').addEventListener('submit',async e=>{
  e.preventDefault();
  try{
    const raw=fromForm(e.target);
    const fields=['skills','target_roles'];
    for(const name of fields) raw[name]=raw[name].split(',').map(s=>s.trim()).filter(Boolean);
    raw.experience_years=raw.experience_years===''?null:Number(raw.experience_years);
    await api('/api/applicant-profile','PUT',raw);
    notice('Private applicant profile saved. No application submitted.');
    await refreshProfileAndDrafts();
  }catch(err){notice(err.message);}
});
$('jobs').addEventListener('click',async e=>{
  const btn=e.target.closest('.prepare-application');
  if(!btn)return;
  btn.disabled=true;
  try{
    const result=await api('/api/application-drafts/prepare','POST',{
      job_source:btn.dataset.source,job_id:Number(btn.dataset.id)});
    notice(`Application draft ${result.id} ready for manual review. Nothing sent.`);
    await refreshProfileAndDrafts();
  }catch(err){notice(err.message);}finally{btn.disabled=false;}
});

$('application-drafts-list').addEventListener('click',async e=>{
  const button=e.target.closest('.copy-letter');
  if(!button)return;
  try{
    const drafts=(await api('/api/application-drafts')).items;
    const record=drafts.find(d=>String(d.id)===button.dataset.id);
    if(!record)throw new Error('Draft no longer exists');
    if(!navigator.clipboard?.writeText)throw new Error('Clipboard unavailable; select the letter text manually');
    await navigator.clipboard.writeText(record.cover_letter);
    notice('Cover letter copied. Review it before using it manually.');
  }catch(err){notice(err.message);}
});


// V7 — Review-only workflow. These controls never submit to job platforms.
$('application-drafts-list').addEventListener('click', async event => {
  const button=event.target.closest('.approve-application, .report-manual, .view-application-history');
  if(!button)return;
  const draftId=Number(button.dataset.id);
  const record=button.closest('.application-record');
  button.disabled=true;
  try{
    if(button.classList.contains('approve-application')){
      const confirmations={};
      for(const name of ['job_checked','profile_checked','letter_checked','resume_handled']){
        confirmations[name]=record.querySelector(`[name="${name}"]`)?.checked===true;
      }
      const response=await api(`/api/application-reviews/${draftId}/approve`,'POST',confirmations);
      notice(`Draft ${draftId} approved for YOUR manual submission. No application was sent.`);
      await refreshProfileAndDrafts();
    }else if(button.classList.contains('report-manual')){
      if(!confirm('Only continue if YOU actually submitted this application on the employer website. This report will NOT count as a verified provider submission.'))return;
      const reference=prompt('Optional application reference from the employer website (leave blank if none):');
      if(reference===null)return;
      const response=await api(`/api/application-reviews/${draftId}/manual-report`,'POST',
        {owner_attests:true,reference,notes:''});
      notice(`Manual application recorded as USER-REPORTED / UNVERIFIED. Provider confirmation still pending.`);
      await refreshProfileAndDrafts();
    }else{
      const response=await api(`/api/application-reviews/${draftId}/history`);
      const target=record.querySelector('.application-history');
      target.replaceChildren();
      for(const entry of response.events){
        const item=document.createElement('p');
        item.textContent=`${entry.created_at} — ${entry.event} (draft revision ${entry.revision})`;
        target.appendChild(item);
      }
      if(response.events.length===0)target.textContent='No review events yet.';
    }
  }catch(error){notice(error.message);}finally{button.disabled=false;}
});


// V8 — Explicit, independently authorized external submission.
// The backend enforces provider access, identity validation, and idempotent one-shot delivery.
$('application-drafts-list').addEventListener('click', async event=>{
  const button=event.target.closest('.authorize-external, .execute-external, .cancel-external, .view-external-history');
  if(!button)return;
  const draftId=Number(button.dataset.id);
  button.disabled=true;
  try{
    if(button.classList.contains('view-external-history')){
      const result=await api(`/api/application-submissions/${draftId}/history`);
      const target=button.closest('.application-record').querySelector('.external-history');
      target.replaceChildren();
      for(const item of result.events){
        const para=document.createElement('p');
        para.textContent=`${item.at} — ${item.event} (revision ${item.revision})`;
        target.appendChild(para);
      }
      if(result.events.length===0)target.textContent='No delivery events.';
      return;
    }
    if(button.classList.contains('authorize-external')){
      const record=button.closest('.application-record');
      const payload={};
      for(const name of ['external_send_consent','application_form_checked','resume_confirmed']){
        payload[name]=record.querySelector(`[name="${name}"]`)?.checked===true;
      }
      if(!Object.values(payload).every(Boolean))throw new Error('Complete all three external submission checkboxes first.');
      await api(`/api/application-submissions/${draftId}/authorize`,'POST',payload);
      notice('Separate authorization recorded. No applicant data has been sent.');
    } else if(button.classList.contains('cancel-external')){
      if(!confirm('Cancel unsent provider authorization? This does not withdraw an application already sent.'))return;
      await api(`/api/application-submissions/${draftId}/cancel`,'POST',{});
      notice('Unsent external authorization canceled. You may continue with the manual path.');
    } else {
      if(!confirm('FINAL CONFIRMATION: Submit your real name, email, genuine PDF resume, and cover letter to this employer through its authorized Lever API? The attempt cannot be automatically retried.'))return;
      const result=await api(`/api/application-submissions/${draftId}/execute`,'POST',{});
      notice(result.provider_verified?'Provider confirmed receipt of your application.':
        'Submission status is uncertain. Do NOT retry automatically. Check your employer account.');
    }
    await refresh('jobs');
  }catch(error){notice(error.message);}finally{button.disabled=false;}
});


// V9 — Allowlisted publisher sync, editorial review, draft approval, local scheduling.
$('research-feed-form').addEventListener('submit', async e=>{
  e.preventDefault();
  const button=e.target.querySelector('button[type="submit"]');button.disabled=true;
  try{const result=await api('/api/research/sync','POST',fromForm(e.target));
    notice(`Fetched ${result.found} publisher articles; imported ${result.imported}, deduplicated ${result.deduplicated}. Claims still require fact checking.`);
    await refresh('research');
  }catch(err){notice(err.message);}finally{button.disabled=false;}
});
$('research-list').addEventListener('submit',async e=>{
  const form=e.target.closest('.research-review-form, .research-draft-form');if(!form)return;
  e.preventDefault();const articleId=Number(form.closest('[data-article-id]').dataset.articleId);
  const button=form.querySelector('button[type="submit"]');button.disabled=true;
  try{
    if(form.classList.contains('research-review-form')){
      await api(`/api/research/articles/${articleId}/review`,'POST',{checked:form.elements.checked.checked,note:form.elements.note.value});
      notice('Editorial review recorded. This is not an independent claim verification.');
    }else{
      await api(`/api/research/articles/${articleId}/draft`,'POST',{platform:form.elements.platform.value});
      notice('Source-based content template created. Nothing published.');
    }
    await refresh('research');
  }catch(err){notice(err.message);}finally{button.disabled=false;}
});
$('drafts-list').addEventListener('submit',async e=>{
  const form=e.target.closest('.content-approval-form, .content-plan-form');if(!form)return;
  e.preventDefault();const draftId=Number(form.closest('[data-draft-id]').dataset.draftId);
  const button=form.querySelector('button[type="submit"]');button.disabled=true;
  try{
    if(form.classList.contains('content-approval-form')){
      await api(`/api/content-drafts/${draftId}/approve`,'POST',{source_checked:form.elements.source_checked.checked,text_checked:form.elements.text_checked.checked,rights_checked:form.elements.rights_checked.checked});
      notice('Draft approved locally after owner checklist; not published.');
    }else{
      await api(`/api/content-drafts/${draftId}/plan`,'POST',fromForm(form));
      notice('Content added to LOCAL calendar. No publishing API called.');
    }
    await refresh('drafts');
  }catch(err){notice(err.message);}finally{button.disabled=false;}
});

// V10 — Editor and one-shot, explicitly authorized Facebook Page publishing.
$('drafts-list').addEventListener('submit', async e=>{
  const form=e.target.closest('.social-edit,.social-authorize');if(!form)return;
  e.preventDefault();const draftId=Number(form.closest('[data-draft-id]').dataset.draftId);
  const button=form.querySelector('button[type="submit"]');button.disabled=true;
  try{
    if(form.classList.contains('social-edit')){
      await api(`/api/drafts/${draftId}`,'PUT',{title:form.elements.title.value,body:form.elements.body.value});
      notice('Final copy saved locally. Owner review is still required.');
    }else{
      const payload={};for(const k of ['fact_checked','rights_checked','send_consent'])payload[k]=form.elements[k].checked===true;
      await api(`/api/social-publishing/${draftId}/authorize`,'POST',payload);
      notice('Publishing authorization recorded. No external post has been sent.');
    }
    await refresh('drafts');
  }catch(err){notice(err.message);}finally{button.disabled=false;}
});
$('drafts-list').addEventListener('click', async e=>{
  const button=e.target.closest('.social-execute,.social-cancel,.social-history-button');if(!button)return;
  const id=Number(button.dataset.id);button.disabled=true;
  try{
    if(button.classList.contains('social-history-button')){
      const results=await api(`/api/social-publishing/${id}/history`);
      const target=button.closest('.social-publish').querySelector('.social-history');
      target.replaceChildren();for(const event of results.events){const p=document.createElement('p');p.textContent=`${event.at} — ${event.event}`;target.appendChild(p);}
      if(!results.events.length)target.textContent='No publishing history.';
      return;
    }
    if(button.classList.contains('social-cancel')){
      if(!confirm('Cancel this unsent authorization?'))return;
      await api(`/api/social-publishing/${id}/cancel`,'POST',{});
      notice('Unsent authorization canceled. Nothing published.');
    }else{
      if(!confirm('FINAL APPROVAL: Publish this exact reviewed Facebook Page text now? Network outcome may be uncertain and will NOT be automatically retried.'))return;
      const result=await api(`/api/social-publishing/${id}/execute`,'POST',{});
      notice(result.provider_verified?'Provider GET confirmed the published post.':'Outcome not verified; do not retry without checking your Facebook Page.');
    }
    await refresh('drafts');
  }catch(err){notice(err.message);}finally{button.disabled=false;}
});

// V11 — Video release authorization and staged provider actions.
$('video-release-form').addEventListener('submit',async e=>{
  e.preventDefault();const form=e.target,button=form.querySelector('button[type="submit"]');button.disabled=true;
  try{
    const d=fromForm(form);const id=Number(d.draft_id);
    if(!id)throw new Error('Choose an approved YouTube or Instagram draft first.');
    await api(`/api/video-publishing/${id}/authorize`,'POST',{
      asset_reference:d.asset_reference,
      facts_checked:form.elements.facts_checked.checked,
      rights_checked:form.elements.rights_checked.checked,
      external_consent:form.elements.external_consent.checked});
    notice('Media release authorized locally. No external upload or post yet.');
    form.reset();await refresh('video');
  }catch(err){notice(err.message);}finally{button.disabled=false;}
});
$('video-release-list').addEventListener('click',async e=>{
  const button=e.target.closest('.video-act');if(!button)return;
  const id=Number(button.dataset.id),action=button.dataset.action;button.disabled=true;
  try{
    if(action==='history'){
      const result=await api(`/api/video-publishing/${id}/history`);
      const target=button.closest('[data-video-id]').querySelector('.video-history');target.replaceChildren();
      for(const event of result.events){const p=document.createElement('p');p.textContent=`${event.at} — ${event.event}`;target.appendChild(p);}
      if(!result.events.length)target.textContent='No recorded events.';
      return;
    }
    if(action==='execute'&&!confirm('FINAL APPROVAL: Send this video to the selected external provider now? YouTube will be PRIVATE. Instagram will only create a container, not publish yet. Never automatically retry an unknown result.'))return;
    if(action==='publish'&&!confirm('FINAL APPROVAL: PUBLISH this Instagram Reel publicly now? The action cannot be undone here and cannot be automatically retried.'))return;
    if(action==='cancel'&&!confirm('Cancel this unsent authorization?'))return;
    const result=await api(`/api/video-publishing/${id}/${action}`,'POST',{});
    notice(`Video release #${id}: ${result.state}. ${result.is_public?'Provider read-back verified public Reel.':'No verified public publishing claimed.'}`);
    await refresh('video');
  }catch(err){notice(err.message);}finally{button.disabled=false;}
});

// V12 — Local-only rendering; no automatic publishing or external downloads.
$('media-operation').addEventListener('change',()=>{
 const trim=$('media-operation').value==='trim';
 document.querySelector('.editor-trim-row').hidden=!trim;
});
$('media-edit-form').addEventListener('submit',async event=>{
 event.preventDefault();const form=event.currentTarget,button=form.querySelector('[type="submit"]');button.disabled=true;
 try{
   const raw=fromForm(form);
   const files=raw.files.split(',').map(s=>s.trim()).filter(Boolean);
   const data={operation:raw.operation,files,aspect:raw.aspect,mute:form.elements.mute.checked,
      volume:Number(raw.volume),subtitle:raw.subtitle.trim(),rights_checked:form.elements.rights_checked.checked};
   if(raw.operation==='trim'){
     if(!raw.end)throw new Error('Trim end time is required');
     data.start=Number(raw.start);data.end=Number(raw.end);
   }
   const response=await api('/api/media-edits','POST',data);
   notice(`Local edit #${response.id} queued. Run the enabled ALTRON worker to render.`);
   await refresh('editor');
 }catch(err){notice(err.message);}finally{button.disabled=false;}
});
$('refresh-media-edits').addEventListener('click',()=>refresh('editor').catch(e=>notice(e.message)));

$('inspect-media-btn').addEventListener('click',async()=>{
 const form=$('media-edit-form'),raw=fromForm(form),file=raw.files.split(',')[0].trim();
 try{
   if(!file)throw new Error('Enter an MP4 filename first.');
   const data=await api(`/api/media-edits/inspect?filename=${encodeURIComponent(file)}`);
   $('media-inspect-note').textContent=`${data.filename}: ${data.duration_seconds.toFixed(2)} sec • ${data.width}×${data.height} • video ${data.video_codec} • audio ${data.audio_present?'yes':'no'}`;
 }catch(err){$('media-inspect-note').textContent=`Cannot inspect: ${err.message}`;}
});

// V15: Voice selections must come from the server's validated local model list.
function updateDubbingVoicePicker(){
 const form=$('dubbing-job-form');
 const voiceList=$('dubbing-voice-id');
 const current=voiceList.value;
 const language=form.elements.language.value;
 const relevant=dubbingVoices.filter(voice=>voice.language===language);
 voiceList.replaceChildren();
 for(const voice of relevant){
   const option=document.createElement('option');option.value=voice.id;option.textContent=voice.id;
   voiceList.appendChild(option);
 }
 if(relevant.some(v=>v.id===current))voiceList.value=current;
 const neural=$('dubbing-voice-engine').value==='piper';
 voiceList.disabled=!neural;
 voiceList.required=neural;
 $('dubbing-voice-help').textContent=neural
   ? (relevant.length ? `Select one of ${relevant.length} installed ${language.toUpperCase()} voice models.` : `No ${language.toUpperCase()} model found; install a licensed voice or choose eSpeak.`)
   : 'eSpeak is the built-in basic offline voice. No neural model is required.';
}
$('dubbing-voice-engine').addEventListener('change',updateDubbingVoicePicker);
$('dubbing-job-form').elements.language.addEventListener('change',updateDubbingVoicePicker);

// V13–V15 — Offline, owner-authorized subtitle-to-voice dubbing.
$('dubbing-job-form').addEventListener('submit',async event=>{
 event.preventDefault();const form=event.currentTarget,button=form.querySelector('[type="submit"]');button.disabled=true;
 try{
  const values=fromForm(form);
  const request={video_file:values.video_file.trim(),subtitles_file:values.subtitles_file.trim(),
    language:values.language,original_audio_gain:Number(values.original_audio_gain),
    speech_rate:Number(values.speech_rate),voice_engine:values.voice_engine,
    voice_id:values.voice_engine==='piper'?values.voice_id:'',sync_mode:values.sync_mode,
    narration_gain:Number(values.narration_gain),rights_checked:form.elements.rights_checked.checked};
  const job=await api('/api/dubbing/jobs','POST',request);
  $('dubbing-note').textContent=`Dub #${job.id} queued with ${job.cue_count} cues. Run the enabled local worker to render.`;
  await refresh('dubbing');
 }catch(error){$('dubbing-note').textContent=error.message;notice(error.message);}finally{button.disabled=false;}
});
$('refresh-dubbing').addEventListener('click',()=>refresh('dubbing').catch(e=>notice(e.message)));


// V14 local speech transcription/translation: owner review is mandatory.
$('speech-job-form').addEventListener('submit',async event=>{
 event.preventDefault();const form=event.currentTarget,button=form.querySelector('[type="submit"]');button.disabled=true;
 try{
  const data=fromForm(form);
  const response=await api('/api/speech/jobs','POST',{video_file:data.video_file.trim(),
    source_language:data.source_language,target_language:data.target_language,
    rights_checked:form.elements.rights_checked.checked});
  notice(`Transcription #${response.id} queued. Run the private local worker and review generated captions.`);
  await refresh('speech');
 }catch(error){notice(error.message);}finally{button.disabled=false;}
});
$('refresh-speech').addEventListener('click',()=>refresh('speech').catch(e=>notice(e.message)));
$('speech-jobs-list').addEventListener('submit',async event=>{
 const form=event.target.closest('.speech-review-form');if(!form)return;
 event.preventDefault();const parent=form.closest('[data-speech-id]'),button=form.querySelector('button');button.disabled=true;
 try{
  const checked=name=>form.elements[name].checked;
  const result=await api(`/api/speech/jobs/${parent.dataset.speechId}/approve`,'POST',{
    transcript_checked:checked('transcript_checked'),translation_checked:checked('translation_checked'),
    rights_checked:checked('rights_checked')});
  notice(`Reviewed subtitles saved as ${result.approved_srt}. You can now use them in Dubbing Studio.`);
  await refresh('speech');
 }catch(error){notice(error.message);}finally{button.disabled=false;}
});
$('speech-jobs-list').addEventListener('click',event=>{
 const button=event.target.closest('.use-speech-dub');if(!button)return;
 const form=$('dubbing-job-form');form.elements.video_file.value=button.dataset.video;
 form.elements.subtitles_file.value=button.dataset.file;
 form.elements.language.value=button.dataset.lang;
 setView('dubbing');notice('Reviewed subtitle and video filenames copied to Dubbing Studio. Confirm permission before creating a dub.');
});


// V18 owner-declared licensed visuals. No external image requests or AI art generation.
function refreshAssetPicker(items){
  const picker=$('design-asset-id');
  const chosen=picker.value;
  picker.replaceChildren(new Option('No uploaded asset',''));
  for(const asset of items){
    const option=new Option(`#${asset.id} — ${asset.title} (${asset.license_type})`,String(asset.id));
    picker.add(option);
  }
  if([...picker.options].some(x=>x.value===chosen))picker.value=chosen;
  renderList('design-assets-grid',items,asset=>`<div class="asset-card"><img loading="lazy" alt="Uploaded visual ${escapeHtml(asset.title)}" src="/api/design/assets/${Number(asset.id)}/preview"><div><strong>${escapeHtml(asset.title)}</strong><small>${escapeHtml(asset.license_type.toUpperCase())} • ${Number(asset.width)}×${Number(asset.height)}</small><small>${escapeHtml(asset.attribution||'No attribution supplied')}</small><button type="button" class="outline" data-use-visual="${Number(asset.id)}">Use in design</button></div></div>`);
}
$('design-assets-grid').addEventListener('click',event=>{
  const button=event.target.closest('button[data-use-visual]');
  if(!button)return;
  $('design-kind').value='thumbnail';syncDesignFields();
  $('design-asset-id').value=button.dataset.useVisual;
  $('design-layout').value='split';
  $('design-note').textContent='Licensed asset selected. Edit the title and queue a private render.';
  $('design-form').scrollIntoView({behavior:'smooth',block:'start'});
});
$('design-asset-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const form=event.currentTarget, file=$('design-asset-file').files[0],note=$('design-asset-note');
  if(!file || file.size>3*1024*1024 || !['image/png','image/jpeg','image/webp'].includes(file.type)){
    note.textContent='Select a PNG, JPEG or WebP image smaller than 3 MiB.';return;
  }
  const button=$('design-asset-upload');button.disabled=true;
  try{
    const bytes=new Uint8Array(await file.arrayBuffer());
    let encoded='';
    for(let i=0;i<bytes.length;i+=16384)encoded+=String.fromCharCode(...bytes.subarray(i,i+16384));
    const data=fromForm(form);
    const response=await api('/api/design/assets','POST',{
      image_base64:btoa(encoded),title:data.title,license_type:data.license_type,
      license_ref:data.license_ref||'',attribution:data.attribution||'',rights_checked:data.rights_checked==='on'
    });
    note.textContent=`Asset #${response.id} ${response.duplicate?'already exists':'saved privately'}. Rights metadata is owner-declared, not independently checked.`;
    form.reset();
    await refresh('design');
    $('design-asset-id').value=String(response.id);
    $('design-layout').value='editorial';
  }catch(error){note.textContent=error.message;}
  finally{button.disabled=false;}
});

// V16 design studio. Render previews only from private, authenticated endpoints.
function syncDesignFields(){
  const kind=$('design-kind').value;
  $('design-bullets-wrap').hidden=kind!=='infographic';
  $('design-slides-wrap').hidden=kind!=='animated_explainer';
  $('design-asset-options').hidden=kind==='animated_explainer';
  updateDesignStoryboard();
}
function updateDesignStoryboard(){
  const form=$('design-form'), raw=fromForm(form), wrap=$('design-storyboard');
  if(!wrap)return;
  wrap.replaceChildren();
  const slides=(raw.slides||'').split(/\r?\n/).map(s=>s.trim()).filter(Boolean).slice(0,6);
  const seconds=Math.max(1,Math.min(15,Number(raw.seconds_per_slide)||3));
  $('design-duration-estimate').textContent=`${(slides.length*seconds).toFixed(1)} sec • ${slides.length} scenes`;
  if(!slides.length){const msg=document.createElement('p');msg.className='muted';msg.textContent='Add scenes to preview the sequence.';wrap.appendChild(msg);return;}
  for(const [i,line] of slides.entries()){
    const [title,...parts]=line.split('|');
    const card=document.createElement('div');card.className=`motion-scene-card motion-scene-${raw.template||'cinematic'}`;
    const number=document.createElement('span');number.className='motion-scene-index';number.textContent=`SCENE ${String(i+1).padStart(2,'0')}`;
    const heading=document.createElement('strong');heading.textContent=title.trim().slice(0,110)||'Untitled';
    const caption=document.createElement('small');caption.textContent=parts.join('|').trim().slice(0,120);
    card.append(number,heading,caption);wrap.appendChild(card);
  }
}
$('design-kind').addEventListener('change',syncDesignFields);
$('design-form').addEventListener('input',updateDesignStoryboard);
$('design-form').addEventListener('change',updateDesignStoryboard);
syncDesignFields();
$('design-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const form=event.currentTarget, raw=fromForm(form);
  const payload={kind:raw.kind,title:raw.title,subtitle:raw.subtitle||'',brand:raw.brand,
    aspect:raw.aspect,palette:raw.palette,rights_checked:raw.rights_checked==='on',
    bullets:raw.kind==='infographic'?raw.bullets.split(/\r?\n/).map(x=>x.trim()).filter(Boolean):[],
    slides:raw.kind==='animated_explainer'?raw.slides.split(/\r?\n/).map(x=>x.trim()).filter(Boolean).map(line=>{
      const [title,...rest]=line.split('|');return {title:title.trim(),subtitle:rest.join('|').trim()};
    }):[],seconds_per_slide:Number(raw.seconds_per_slide)};
  if(raw.kind!=='animated_explainer'){
    Object.assign(payload,{layout:raw.layout,asset_id:raw.asset_id?Number(raw.asset_id):null,
      asset_fit:raw.asset_fit,overlay_opacity:Number(raw.overlay_opacity)});
  }
  if(raw.kind==='animated_explainer'){
    Object.assign(payload,{template:raw.template,text_effect:raw.text_effect,camera_motion:raw.camera_motion,
      transition:raw.transition,transition_duration:Number(raw.transition_duration)});
  }
  try{
    const result=await api('/api/design/jobs','POST',payload);
    $('design-note').textContent=result.duplicate?'Existing identical design job #'+result.id+' reused.':'Queued design #'+result.id+'. Enable the local worker to render it.';
    await refresh('design');
  }catch(error){$('design-note').textContent=error.message;}
});
$('refresh-design').addEventListener('click',()=>refresh('design').catch(e=>notice(e.message)));



// V19: authenticated local communication triage, no external send endpoint.
async function refreshCommunications(){
  const [summary,messages,contacts]=await Promise.all([
    api('/api/communications/summary'),api('/api/communications/messages'),api('/api/communications/contacts')]);
  $('comm-inbox-count').textContent=summary.inbox;
  $('comm-review-count').textContent=summary.review;
  $('comm-approved-count').textContent=summary.approved_unsent;
  renderList('comm-contacts-list',contacts.items,c=>`<div class="record"><strong>${escapeHtml(c.display_name||c.sender)}</strong><small>${escapeHtml(c.channel)} • ${escapeHtml(c.sender)} • ${escapeHtml(c.category)}</small></div>`);
  renderList('comm-message-list',messages.items,m=>{
    const forbidden=['NOTIFY_ONLY','NO_REPLY'].includes(m.decision);
    const editable=!forbidden && !['ATTEMPTED_UNVERIFIED','OUTCOME_UNKNOWN'].includes(m.draft_state);
    return `<div class="record comm-message" data-message-id="${Number(m.id)}">
      <div class="application-record-head"><strong>${escapeHtml(m.channel.toUpperCase())} • ${escapeHtml(m.sender)}</strong><span class="review-state">${escapeHtml(m.decision.replaceAll('_',' '))}</span></div>
      <p><b>${escapeHtml(m.subject||'Message')}</b></p><p class="comm-body">${escapeHtml(m.body)}</p>
      <small>Category: ${escapeHtml(m.category)} · Received: ${escapeHtml(m.created_at)}</small>
      ${forbidden?'<p class="review-warning">Protected contact / spam: notification only. Reply drafting disabled.</p>':`<form class="comm-reply-form vertical-form"><label>Private reply draft<textarea rows="3" maxlength="4000" required name="body" ${editable?'':'disabled'}>${escapeHtml(m.reply_body||'')}</textarea></label>
      <button type="submit" class="outline" ${editable?'':'disabled'}>Save local reply draft</button></form>
      ${m.draft_state?`<p class="hint">Outbox: <b>${escapeHtml(m.draft_state)}</b> — no message sent.</p>`:''}
      ${m.draft_state==='DRAFT'?`<div class="comm-approval"><label class="check"><input type="checkbox" class="comm-confirm-recipient"> I verified the recipient</label><label class="check"><input type="checkbox" class="comm-confirm-text"> I reviewed the entire reply</label><button class="primary comm-approve" type="button">Approve locally (do not send)</button></div>`:''}
      ${m.draft_state&&m.draft_state!=='CANCELLED'?'<button class="outline comm-cancel" type="button">Cancel unsent approval</button>':''}`}
      <button class="outline comm-history" type="button">View local audit history</button><div class="comm-history-output" role="status"></div>
    </div>`;
  });
}
$('comm-contact-form').addEventListener('submit',async e=>{
  e.preventDefault();try{
    const result=await api('/api/communications/contacts','POST',fromForm(e.target));
    $('comm-contact-note').textContent=`${result.sender}: ${result.category} rule saved.`;
    e.target.reset();await refreshCommunications();
  }catch(error){$('comm-contact-note').textContent=error.message;}
});
$('comm-import-form').addEventListener('submit',async e=>{
  e.preventDefault();try{
    const result=await api('/api/communications/messages/import','POST',fromForm(e.target));
    $('comm-import-note').textContent=result.duplicate?'Message already imported; no duplicate created.':
      `Message #${result.id}: ${result.decision}. No reply sent.`;
    e.target.reset();await refreshCommunications();
  }catch(error){$('comm-import-note').textContent=error.message;}
});
$('comm-message-list').addEventListener('submit',async e=>{
  const form=e.target.closest('.comm-reply-form');if(!form)return;
  e.preventDefault();const id=Number(form.closest('[data-message-id]').dataset.messageId);
  try{await api(`/api/communications/messages/${id}/draft`,'POST',{body:form.elements.body.value});
    notice('Private draft saved — no email or WhatsApp message sent.');await refreshCommunications();
  }catch(error){notice(error.message);}
});
$('comm-message-list').addEventListener('click',async e=>{
  const btn=e.target.closest('.comm-approve,.comm-cancel,.comm-history');if(!btn)return;
  const card=btn.closest('[data-message-id]'),id=Number(card.dataset.messageId);
  btn.disabled=true;
  try{
    if(btn.classList.contains('comm-approve')){
      await api(`/api/communications/messages/${id}/authorize`,'POST',{
        owner_approved:true,recipient_checked:card.querySelector('.comm-confirm-recipient').checked,
        text_checked:card.querySelector('.comm-confirm-text').checked});
      notice('Owner approval stored locally. External sending remains disabled.');
      await refreshCommunications();
    }else if(btn.classList.contains('comm-cancel')){
      await api(`/api/communications/messages/${id}/cancel`,'POST');
      notice('Unsent local authorization cancelled.');await refreshCommunications();
    }else{
      const events=(await api(`/api/communications/messages/${id}/history`)).items;
      const out=card.querySelector('.comm-history-output');
      out.replaceChildren();for(const event of events){const node=document.createElement('p');
        node.textContent=`${event.created_at}: ${event.event} — ${event.note}`;out.appendChild(node);}
    }
  }catch(error){notice(error.message);}finally{btn.disabled=false;}
});
$('refresh-communications').addEventListener('click',()=>refreshCommunications().catch(e=>notice(e.message)));

// V20 — private interview calendar proposals, with local-only availability preview.
function istInput(iso) {
  return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(iso)).replace(' ','T');
}

function indianDateTime(value) {
  // Input is explicitly IST, irrespective of the browser's configured timezone.
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) throw new Error('Enter a valid IST date and time');
  return `${value}:00+05:30`;
}
async function refreshInterviews() {
  const [data,caps,reminders]=await Promise.all([
    api('/api/interviews'),api('/api/interviews/capabilities'),api('/api/interviews/reminders')]);
  $('interview-proposed-count').textContent=data.items.filter(x=>x.state==='DRAFT').length;
  $('interview-approved-count').textContent=data.items.filter(x=>x.state==='APPROVED').length;
  $('interview-confirmed-count').textContent=data.items.filter(x=>x.state==='GOOGLE_CONFIRMED').length;
  $('interview-google-readiness').textContent=caps.google_connected
    ? 'Google OAuth token configured. A separate consent and remote Free/Busy check are still required.'
    : 'Google Calendar not connected. Only local proposals, approvals and dashboard reminders are available.';
  renderList('interview-reminder-list',reminders.items,r=>`<div class="record" data-reminder-id="${Number(r.id)}">
    <strong>${escapeHtml(r.company)} — ${escapeHtml(r.title)}</strong><p>${escapeHtml(r.state)} · Due ${escapeHtml(r.due_at)} · ${Number(r.offset_minutes)} minutes before</p>
    ${r.state==='DUE'?'<button class="outline interview-reminder-ack" type="button">Mark seen</button>':''}</div>`);
  renderList('interview-requests-list',data.items,r=>`<div class="record" data-interview-id="${Number(r.id)}">
    <div class="application-record-head"><strong>#${Number(r.id)} · ${escapeHtml(r.company)}</strong><span class="review-state">${escapeHtml(r.state.replaceAll('_',' '))}</span></div>
    <p><strong>${escapeHtml(r.title)}</strong> · ${escapeHtml(r.contact)}</p>
    <p>Start: ${escapeHtml(new Date(r.start_at).toLocaleString('en-IN',{timeZone:r.time_zone,timeZoneName:'short'}))} · Ends: ${escapeHtml(new Date(r.end_at).toLocaleString('en-IN',{timeZone:r.time_zone,timeZoneName:'short'}))}</p>
    ${r.source_message_id?`<small>Source message #${Number(r.source_message_id)}</small>`:''}
    ${r.meeting_url?`<p><a href="${safeExternalHref(r.meeting_url)}" rel="noopener noreferrer" target="_blank">Meeting link</a></p>`:''}
    ${r.notes?`<p>${escapeHtml(r.notes)}</p>`:''}
    ${r.calendar_event_id?`<small>Google provider ID: ${escapeHtml(r.calendar_event_id)}</small>`:''}
    ${r.state==='DRAFT'?`<div class="interview-actions"><label class="check checkline"><input type="checkbox" class="interview-check-date"> Date/time checked</label><label class="check checkline"><input type="checkbox" class="interview-check-contact"> Contact checked</label><button class="primary interview-approve" type="button">Approve locally</button></div>`:''}
    ${r.state==='APPROVED'?`<div class="interview-actions"><label class="check checkline"><input type="checkbox" class="interview-consent"> I separately approve creating this Google Calendar event</label><button class="outline interview-sync" type="button" ${caps.google_connected?'':'disabled title="Connect Google OAuth first"'}>Verify availability & sync Google</button></div>`:''}
    ${['DRAFT','APPROVED'].includes(r.state)?`<details class="interview-reschedule-details"><summary>Change interview time (new approval required)</summary><div class="interview-actions"><label>New start (IST)<input type="datetime-local" class="interview-new-start" value="${escapeHtml(istInput(r.start_at))}"></label><label>New end (IST)<input type="datetime-local" class="interview-new-end" value="${escapeHtml(istInput(r.end_at))}"></label><button class="outline interview-reschedule" type="button">Save new time</button></div></details>`:''}
    ${['DRAFT','APPROVED'].includes(r.state)?'<button class="outline interview-cancel" type="button">Cancel local request</button>':''}
    ${r.state==='OUTCOME_UNKNOWN'?'<p class="review-warning">Google result uncertain. Do not retry. Check Google Calendar manually for this event.</p>':''}
    <div class="interview-actions"><button class="outline interview-availability" type="button">Local conflict check</button><button class="outline interview-history" type="button">Audit history</button></div><div class="interview-history-output" aria-live="polite"></div></div>`);
}
$('interview-proposal-form').addEventListener('submit',async e=>{
  e.preventDefault();const form=e.target,data=fromForm(form);data.start_at=indianDateTime(data.start_at);data.end_at=indianDateTime(data.end_at);
  data.time_zone='Asia/Kolkata';data.source_message_id=data.source_message_id?Number(data.source_message_id):null;
  try{const result=await api('/api/interviews','POST',data);form.reset();
    $('interview-form-note').textContent=`Proposal #${result.id} saved locally. No calendar event created.`;
    await refreshInterviews();}catch(error){$('interview-form-note').textContent=error.message;}
});
$('interview-requests-list').addEventListener('click',async e=>{
  const btn=e.target.closest('.interview-approve,.interview-sync,.interview-reschedule,.interview-cancel,.interview-history,.interview-availability');
  if(!btn)return;const card=btn.closest('[data-interview-id]'),id=Number(card.dataset.interviewId);btn.disabled=true;
  try{
    if(btn.classList.contains('interview-approve')){
      await api(`/api/interviews/${id}/approve`,'POST',{owner_approved:true,
        date_checked:card.querySelector('.interview-check-date').checked,
        contact_checked:card.querySelector('.interview-check-contact').checked});
      notice('Interview approved locally. Google Calendar has NOT been modified.');await refreshInterviews();
    }else if(btn.classList.contains('interview-sync')){
      await api(`/api/interviews/${id}/sync-google`,'POST',{owner_consent:card.querySelector('.interview-consent').checked});
      notice('Google Calendar request processed. Check its verified/unknown status.');await refreshInterviews();
    }else if(btn.classList.contains('interview-reschedule')){
      await api(`/api/interviews/${id}/reschedule`,'POST',{
        start_at:indianDateTime(card.querySelector('.interview-new-start').value),
        end_at:indianDateTime(card.querySelector('.interview-new-end').value),time_zone:'Asia/Kolkata'});
      notice('Interview time updated. Previous approval revoked; review again.');await refreshInterviews();
    }else if(btn.classList.contains('interview-cancel')){
      await api(`/api/interviews/${id}/cancel`,'POST');notice('Local request cancelled.');await refreshInterviews();
    }else if(btn.classList.contains('interview-availability')){
      const status=await api(`/api/interviews/${id}/availability`);
      card.querySelector('.interview-history-output').textContent=status.local_busy?
        `Local conflict: ${status.conflicts.map(c=>c.company).join(', ')}. Google availability not checked.`:
        'No conflicting approved LOCAL request. Google availability not checked.';
    }else{
      const hist=(await api(`/api/interviews/${id}/history`)).items;
      card.querySelector('.interview-history-output').textContent=hist.map(r=>`${r.created_at} · ${r.event}: ${r.note}`).join('\n');
    }
  }catch(error){notice(error.message);}finally{btn.disabled=false;}
});
$('interview-reminder-list').addEventListener('click',async e=>{
  const btn=e.target.closest('.interview-reminder-ack');if(!btn)return;
  btn.disabled=true;
  try{const id=Number(btn.closest('[data-reminder-id]').dataset.reminderId);
    await api(`/api/interviews/reminders/${id}/acknowledge`,'POST');await refreshInterviews();
  }catch(error){notice(error.message);}finally{btn.disabled=false;}
});
$('refresh-interviews').addEventListener('click',()=>refreshInterviews().catch(e=>notice(e.message)));

$('interview-check-reminders').addEventListener('click',async()=>{try{const r=await api('/api/interviews/reminders/check','POST');notice(`${r.newly_due} new local dashboard reminders. No external notifications sent.`);await refreshInterviews();}catch(e){notice(e.message);}});

// V23: read-only local health; session revocation requires the existing CSRF token.
async function refreshSecurityHealth(){
  const r=await api('/api/security/health');
  $('security-health-status').textContent=`SQLite integrity: ${r.database_integrity} · Active admin sessions: ${r.active_sessions} · Persistent login throttling: ${r.persistent_rate_limit?'enabled':'not enabled'} · Secure cookie configuration: ${r.secure_cookie_configured?'enabled':'localhost-only mode'} · Backups: manual operator action (not scheduled).`;
  const ops=await api('/api/ops/status');
  const worker=ops.worker.online?`Online (${ops.worker.active_workers} worker)`:'Offline / no recent heartbeat';
  const problems=ops.production_preflight.problems;
  $('ops-health-status').textContent=`Worker: ${worker} · Pending tasks: ${ops.queued_tasks.PENDING} · Failed tasks: ${ops.queued_tasks.FAILED} · Database: ${ops.database_healthy?'OK':'unhealthy'} · Production preflight: ${problems.length?problems.length+' issues':'passed (configuration only)'}. No live providers verified.`;
  const qa=await api('/api/qa/readiness');
  $('qa-readiness-summary').textContent=`UI static checks: ${qa.ui.checks_passed}/${qa.ui.checks_total} · Modules: ${qa.ui.module_count} · Provider live verifications: ${qa.live_integrations_verified} · Browser visual QA: pending`;
  renderList('qa-readiness-details',Object.entries(qa.runtime_capabilities),(item)=>{
    const [name,available]=item;
    return `<div class="record"><strong>${escapeHtml(name.replaceAll('_',' '))}</strong><p>${available?'Available locally':'Not installed locally'}</p></div>`;
  });
  const integrations=await api('/api/integrations/readiness');
  renderList('integration-readiness-list',Object.entries(integrations.providers),(item)=>{
    const [provider,info]=item;
    const missing=(info.missing_configuration||[]).join(', ');
    return `<div class="record"><strong>${escapeHtml(provider.replaceAll('_',' '))}</strong><p>${escapeHtml(info.status)}</p>${missing?`<small>Missing: ${escapeHtml(missing)}</small>`:''}</div>`;
  });
}
$('refresh-security-health').addEventListener('click',()=>refreshSecurityHealth().catch(e=>notice(e.message)));
$('revoke-other-sessions').addEventListener('click',async()=>{
  if(!confirm('Sign out all OTHER ALTRON sessions? Your current session will remain active.'))return;
  try{const r=await api('/api/security/revoke-other-sessions','POST');
    notice(`${r.revoked} other sessions revoked. Your current login stays active.`);
    await refreshSecurityHealth();
  }catch(e){notice(e.message);}
});
