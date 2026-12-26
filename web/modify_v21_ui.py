from pathlib import Path
folder=Path(__file__).parent/'altron_web/static'
p=folder/'index.html'
s=p.read_text()
s=s.replace('<button data-view="interviews" class="nav-btn">▦ <span>Interviews</span></button>', '<button data-view="interviews" class="nav-btn">▦ <span>Interviews</span></button><button data-view="notifications" class="nav-btn">♢ <span>Notifications</span> <small class="notif-badge" id="notification-unread" aria-label="Unread notifications">0</small></button><button data-view="voice" class="nav-btn">◉ <span>Voice Assistant</span></button>',1)
content='''<section id="notifications" class="view" hidden>
  <div class="research-banner"><div><span class="eyebrow">V21 • PRIVATE NOTIFICATIONS</span>
    <h2>Important alerts, without automatic messages.</h2>
    <p>Pending approvals, saved-contact messages, recruiter messages, failed local tasks and due interview reminders. All alerts come from your <strong>local records</strong>; no WhatsApp, email, or SMS is sent.</p></div><span class="pill amber">Local inbox only</span></div>
  <div class="panel"><div class="panel-top"><div><h2>Notification center</h2><p id="notification-summary" class="muted" role="status">Loading local alerts…</p></div><button type="button" id="refresh-notifications" class="outline">Check now</button></div>
    <div id="notification-list" class="stack" aria-live="polite"></div></div>
</section>
<section id="voice" class="view" hidden>
  <div class="research-banner"><div><span class="eyebrow">V21 • READ-ONLY VOICE ASSISTANT</span><h2>Ask ALTRON about real progress.</h2>
    <p>Hindi, Hinglish or English commands explain local status. This interface never sends an email, places a call, submits a job application, publishes a post or changes a calendar event.</p></div><span class="pill">Private task summaries</span></div>
  <div class="panels">
    <article class="panel"><h2>Command Console</h2>
      <form id="voice-command-form" class="vertical-form">
        <label>Language preference<select id="voice-language" name="language"><option value="auto">Auto detect</option><option value="hi-IN">Hindi (India)</option><option value="en-IN">English (India)</option></select></label>
        <label>Type a safe status command<input name="command" id="voice-command-input" required maxlength="240" placeholder="आज के इंटरव्यू बताओ / jobs status"></label>
        <div class="actions"><button type="submit" class="primary">Get real status</button><button type="button" id="voice-listen" class="outline">🎙 Dictate once</button><button type="button" id="voice-stop" class="outline" disabled>Stop mic</button></div>
      </form>
      <p class="muted">Microphone is off by default. Voice capture uses your browser's speech recognition if available and may use your browser vendor's cloud service. Dictation only fills the input; inspect it before submitting. You can always type.</p>
      <p id="voice-mic-status" role="status" class="hint">Microphone inactive.</p>
    </article>
    <article class="panel"><div class="panel-top"><h2>ALTRON briefing</h2><span class="pill">Local database</span></div>
      <div class="voice-answer" id="voice-answer" role="status" aria-live="polite">Try “ALTRON status” or “मेरे मैसेज बताओ”.</div>
      <button id="voice-read-aloud" class="outline" type="button" disabled>▶ Read aloud</button>
      <p class="muted">Spoken playback uses the browser speech synthesis if supported; no speaker runs automatically.</p>
    </article>
  </div>
  <article class="panel"><h2>Suggested read-only commands</h2><div class="voice-examples"><button class="outline voice-example" type="button" data-command="ALTRON status">Overall status</button><button class="outline voice-example" type="button" data-command="आज के इंटरव्यू बताओ">इंटरव्यू स्टेटस</button><button class="outline voice-example" type="button" data-command="मेरे मैसेज बताओ">मैसेज</button><button class="outline voice-example" type="button" data-command="jobs status">Job Hunter</button><button class="outline voice-example" type="button" data-command="tasks status">Task queue</button><button class="outline voice-example" type="button" data-command="AI news research">Research</button></div></article>
</section>
'''
s=s.replace('<section id="tasks" class="view" hidden>',content+'<section id="tasks" class="view" hidden>',1)
p.write_text(s)
p=folder/'ui.js'
s=p.read_text()
s=s.replace("interviews:'Interview Manager'};", "interviews:'Interview Manager',notifications:'Notifications',voice:'Voice Assistant'};",1)
s=s.replace("if(view==='interviews'){await refreshInterviews();}","if(view==='interviews'){await refreshInterviews();}\nif(view==='notifications'){await refreshNotifications();}",1)
add='''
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
'''
s=s.replace('async function showWorkspace(){',add+'\nasync function showWorkspace(){',1)
s=s.replace("$('workspace').hidden=false;setView('overview');", "$('workspace').hidden=false;setView('overview');startNotificationPolling();",1)
p.write_text(s)
p=folder/'ui.css';s=p.read_text()+'''
/* V21 local notifications and opt-in voice command console */
.notif-badge{display:inline-flex;justify-content:center;align-items:center;min-width:24px;height:24px;margin-left:auto;padding:0 6px;border-radius:20px;background:#263751;color:#a6b6d8;font-size:11px}
.notif-badge.has-alerts{background:#6a3b2d;color:#ffdbb0;border:1px solid #aa704e}
.notification-card{border-left:3px solid #637998}
.notification-important{border-left-color:#f0ac57}.notification-urgent{border-left-color:#f08282}
.voice-answer{min-height:110px;border:1px solid #384a6e;background:#0c192d;border-radius:12px;padding:20px;color:#e3edff;white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.65;margin:16px 0}
.voice-examples{display:flex;gap:10px;flex-wrap:wrap}
#voice-command-form .actions{display:flex;gap:10px;flex-wrap:wrap}
#voice-command-form input{font-size:15px}
@media(max-width:670px){.voice-examples button{flex:1 1 125px}.notif-badge{margin-left:6px}}
''';p.write_text(s)
