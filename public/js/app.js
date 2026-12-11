(() => {
  const { apiFetch, setCsrfToken, setUnauthorizedHandler, el, clearNode, showToast } = window.AltronAPI;
  const Voice = window.AltronVoice;

  const NAV_ITEMS = [
    { id: 'overview', label: 'Overview Dashboard', icon: '📊' },
    { id: 'ai-content', label: 'AI Content Studio', icon: '✨' },
    { id: 'video-studio', label: 'Video AI Studio', icon: '🎬' },
    { id: 'youtube', label: 'YouTube Studio', icon: '📺' },
    { id: 'facebook', label: 'Facebook Manager', icon: '📘' },
    { id: 'instagram', label: 'Instagram Manager', icon: '📸' },
    { id: 'social-manager', label: 'Social Media Manager', icon: '🚀' },
    { id: 'auto-apply', label: 'Auto Apply Assistant', icon: '💼' },
    { id: 'whatsapp', label: 'WhatsApp Assistant', icon: '💬' },
    { id: 'calendar', label: 'Calendar & Interviews', icon: '📅' },
    { id: 'voice', label: 'Voice Assistant', icon: '🎙️' },
    { id: 'automation', label: 'Automation Center', icon: '⚙️' },
    { id: 'analytics', label: 'Analytics', icon: '📈' },
    { id: 'logs', label: 'Activity Logs', icon: '📜' },
    { id: 'notifications', label: 'Notifications', icon: '🔔' },
    { id: 'integrations', label: 'Integrations', icon: '🔌' },
    { id: 'settings', label: 'Settings', icon: '🛠️' }
  ];

  let currentView = 'overview';
  let currentUser = null;
  let sysStatus = null;
  let unreadCount = 0;
  let activeVideoPollTimer = null;

  const loginView = document.getElementById('loginView');
  const appShell = document.getElementById('appShell');
  const viewContent = document.getElementById('viewContent');
  const viewHeading = document.getElementById('viewHeading');
  const navList = document.getElementById('navList');
  const sidebar = document.getElementById('sidebar');
  const sidebarBackdrop = document.getElementById('sidebarBackdrop');

  function showLogin() {
    if (activeVideoPollTimer) {
      clearInterval(activeVideoPollTimer);
      activeVideoPollTimer = null;
    }
    appShell.classList.add('hidden');
    loginView.classList.remove('hidden');
  }

  function showApp() {
    loginView.classList.add('hidden');
    appShell.classList.remove('hidden');
  }

  setUnauthorizedHandler(() => {
    currentUser = null;
    showLogin();
  });

  function renderNav() {
    clearNode(navList);
    NAV_ITEMS.forEach((item) => {
      const btn = el('button', {
        type: 'button',
        className: `nav-item${currentView === item.id ? ' active' : ''}`,
        'data-view': item.id,
        onClick: () => navigate(item.id)
      }, [
        el('span', { className: 'nav-item-left' }, [
          el('span', {}, item.icon),
          el('span', {}, item.label)
        ]),
        item.id === 'notifications' && unreadCount > 0
          ? el('span', { className: 'nav-badge' }, String(unreadCount))
          : null
      ]);
      navList.appendChild(btn);
    });
  }

  function closeMobileMenu() {
    sidebar.classList.remove('open');
    sidebarBackdrop.classList.remove('open');
  }

  async function navigate(viewId) {
    currentView = viewId;
    const item = NAV_ITEMS.find(n => n.id === viewId) || NAV_ITEMS[0];
    viewHeading.textContent = item.label;
    renderNav();
    closeMobileMenu();
    await renderCurrentView();
  }

  function card(title, badgeText, badgeClass, bodyNodes) {
    return el('div', { className: 'card' }, [
      el('div', { className: 'card-header' }, [
        el('div', { className: 'card-title' }, title),
        badgeText ? el('span', { className: `pill ${badgeClass || ''}` }, badgeText) : null
      ]),
      ...(Array.isArray(bodyNodes) ? bodyNodes : [bodyNodes])
    ]);
  }

  let fieldSeq = 0;
  function fieldBox(labelText, inputNode) {
    fieldSeq += 1;
    const id = inputNode.id || `altron_fld_${fieldSeq}`;
    inputNode.id = id;
    if (!inputNode.name) inputNode.name = id;
    return el('div', { className: 'field' }, [
      el('label', { for: id }, labelText),
      inputNode
    ]);
  }

  async function refreshTopStatus() {
    try {
      const [status, analytics] = await Promise.all([
        apiFetch('/api/status'),
        apiFetch('/api/analytics').catch(() => null)
      ]);
      sysStatus = status;
      const dbPill = document.getElementById('dbStatusPill');
      if (dbPill) {
        dbPill.textContent = status.database === 'connected' ? 'MongoDB: Online' : 'MongoDB: Offline';
        dbPill.className = status.database === 'connected' ? 'pill pill-green' : 'pill pill-red';
      }
      const ownerSub = document.getElementById('ownerSubtext');
      if (ownerSub) {
        ownerSub.textContent = `${status.owner} • ${status.timezone} • ${status.agent}`;
      }
      if (analytics && analytics.metrics) {
        unreadCount = analytics.metrics.unreadNotifications || 0;
        renderNav();
      }
    } catch {}
  }

  // --- Global Quick Voice / AI Command Bar ---
  async function runQuickCommand(text) {
    const cmd = String(text || '').trim();
    if (!cmd) return;
    if (currentView !== 'voice') {
      await navigate('voice');
    }
    const chatBox = document.getElementById('voiceChatLog');
    if (chatBox) {
      chatBox.appendChild(el('div', { className: 'chat-bubble chat-user' }, cmd));
      chatBox.scrollTop = chatBox.scrollHeight;
    }
    try {
      const res = await apiFetch('/api/chat', {
        method: 'POST',
        body: JSON.stringify({ message: cmd })
      });
      if (chatBox) {
        const bubble = el('div', { className: 'chat-bubble chat-ai' }, [
          el('div', {}, res.reply),
          res.toolsUsed && res.toolsUsed.length
            ? el('div', { style: 'font-size:11px;color:#94a3b8;margin-top:6px;' }, `Live tools: ${res.toolsUsed.join(', ')}`)
            : null
        ]);
        if (res.pendingConfirmation) {
          const confirmRow = el('div', { className: 'form-row', style: 'margin-top:8px;' }, [
            el('button', {
              type: 'button',
              className: 'btn btn-green',
              onClick: () => {
                const map = {
                  publish_video: 'social-manager',
                  send_whatsapp: 'whatsapp',
                  book_interview: 'calendar',
                  start_automation: 'automation',
                  stop_automation: 'automation'
                };
                navigate(map[res.pendingConfirmation.actionType] || 'automation');
              }
            }, `Review & Confirm (${res.pendingConfirmation.actionType})`)
          ]);
          bubble.appendChild(confirmRow);
        }
        chatBox.appendChild(bubble);
        chatBox.scrollTop = chatBox.scrollHeight;
      }
      Voice.speakText(res.reply);
    } catch (err) {
      if (chatBox) {
        chatBox.appendChild(el('div', { className: 'chat-bubble chat-ai', style: 'border-color:#ef4444;' }, `Error: ${err.message}`));
        chatBox.scrollTop = chatBox.scrollHeight;
      }
      showToast(err.message, 'error');
    }
  }

  // --- 17 Views Renderer ---
  async function renderCurrentView() {
    if (activeVideoPollTimer && currentView !== 'video-studio') {
      clearInterval(activeVideoPollTimer);
      activeVideoPollTimer = null;
    }
    clearNode(viewContent);
    viewContent.appendChild(el('div', { className: 'pill' }, 'Loading...'));

    try {
      switch (currentView) {
        case 'overview': return await renderOverview();
        case 'ai-content': return await renderAiContent();
        case 'video-studio': return await renderVideoStudio();
        case 'youtube': return await renderYouTube();
        case 'facebook': return await renderFacebook();
        case 'instagram': return await renderInstagram();
        case 'social-manager': return await renderSocialManager();
        case 'auto-apply': return await renderAutoApply();
        case 'whatsapp': return await renderWhatsApp();
        case 'calendar': return await renderCalendar();
        case 'voice': return await renderVoice();
        case 'automation': return await renderAutomation();
        case 'analytics': return await renderAnalytics();
        case 'logs': return await renderLogs();
        case 'notifications': return await renderNotifications();
        case 'integrations': return await renderIntegrations();
        case 'settings': return await renderSettings();
        default: return await renderOverview();
      }
    } catch (err) {
      clearNode(viewContent);
      viewContent.appendChild(card('Load Error', 'Error', 'pill-red', el('div', { className: 'output-box' }, err.message)));
    }
  }

  async function renderOverview() {
    const [analytics, status] = await Promise.all([
      apiFetch('/api/analytics'),
      apiFetch('/api/status')
    ]);
    const m = analytics.metrics;
    clearNode(viewContent);

    const kpiGrid = el('div', { className: 'grid-4' }, [
      card('YouTube Subscribers', m.youtube ? 'Live' : 'Disconnected', m.youtube ? 'pill-green' : 'pill-orange', [
        el('div', { className: 'kpi-value' }, m.youtube ? String(m.youtube.subscribers) : '—'),
        el('div', { className: 'kpi-label' }, m.youtube ? `${m.youtube.views} total views` : 'Connect Google OAuth')
      ]),
      card('Content Drafts', 'MongoDB', 'pill-cyan', [
        el('div', { className: 'kpi-value' }, String(m.contentTotal)),
        el('div', { className: 'kpi-label' }, 'AI & Legacy scripts stored')
      ]),
      card('Real Jobs Matched', 'Verified Feeds', 'pill-green', [
        el('div', { className: 'kpi-value' }, String(m.realJobsDiscovered)),
        el('div', { className: 'kpi-label' }, `${m.legacySimulatedJobs} legacy simulated tagged`)
      ]),
      card('Real Interviews', 'Google Calendar', 'pill-purple', [
        el('div', { className: 'kpi-value' }, String(m.realInterviews)),
        el('div', { className: 'kpi-label' }, `${m.unreadNotifications} unread notifications`)
      ])
    ]);

    const quickCard = card('Quick Controls', 'Ready', 'pill-cyan', [
      el('div', { className: 'form-row' }, [
        el('button', { type: 'button', className: 'btn btn-cyan', onClick: () => navigate('ai-content') }, 'Open AI Content Studio'),
        el('button', { type: 'button', className: 'btn btn-orange', onClick: () => navigate('video-studio') }, 'Open Video AI Studio'),
        el('button', { type: 'button', className: 'btn btn-green', onClick: () => navigate('auto-apply') }, 'Discover Real Jobs'),
        el('button', { type: 'button', className: 'btn btn-purple', onClick: () => navigate('voice') }, 'Open Voice Assistant')
      ])
    ]);

    const healthCard = card('Integration Health', status.status, 'pill-green', [
      el('div', { className: 'output-box' }, JSON.stringify({
        database: status.database,
        youtube_authorized: status.youtube_authorized,
        facebook_connected: status.facebook_connected,
        instagram_connected: status.instagram_connected,
        calendar_authorized: status.calendar_authorized,
        gmail_authorized: status.gmail_authorized,
        warnings: status.warnings
      }, null, 2))
    ]);

    viewContent.append(kpiGrid, quickCard, healthCard);
  }

  async function renderAiContent() {
    const data = await apiFetch('/api/content');
    clearNode(viewContent);

    const topicInput = el('input', { className: 'input', placeholder: 'e.g. Top 3 AI Tools for Digital Marketing in Hindi' });
    const platformSel = el('select', { className: 'input' }, [
      el('option', { value: 'multi' }, 'All Platforms (YT + IG + FB)'),
      el('option', { value: 'youtube_short' }, 'YouTube Shorts'),
      el('option', { value: 'youtube_long' }, 'YouTube Long-form'),
      el('option', { value: 'instagram' }, 'Instagram Reels'),
      el('option', { value: 'facebook' }, 'Facebook Page')
    ]);
    const langSel = el('select', { className: 'input' }, [
      el('option', { value: 'hinglish' }, 'Hinglish'),
      el('option', { value: 'hindi' }, 'Hindi (Devanagari)'),
      el('option', { value: 'english' }, 'English')
    ]);
    const catInput = el('input', { className: 'input', value: 'AI & Digital Marketing' });
    const audInput = el('input', { className: 'input', value: 'Creators & Marketers' });
    const toneSel = el('select', { className: 'input' }, [
      el('option', { value: 'high-energy' }, 'High-Energy'),
      el('option', { value: 'educational' }, 'Educational'),
      el('option', { value: 'professional' }, 'Professional')
    ]);
    const genStatus = el('div', { className: 'output-box' }, 'Select options above and generate a real Gemini AI draft.');

    const genBtn = el('button', {
      type: 'button',
      className: 'btn btn-cyan',
      onClick: async () => {
        genBtn.disabled = true;
        genStatus.textContent = 'Generating with Gemini AI...';
        try {
          const res = await apiFetch('/api/content/generate', {
            method: 'POST',
            body: JSON.stringify({
              topic: topicInput.value,
              platform: platformSel.value,
              language: langSel.value,
              category: catInput.value,
              audience: audInput.value,
              tone: toneSel.value
            })
          });
          showToast(`Content generated (${res.sourceType})!`, 'success');
          await renderAiContent();
        } catch (err) {
          genStatus.textContent = `Error: ${err.message}`;
          showToast(err.message, 'error');
        } finally {
          genBtn.disabled = false;
        }
      }
    }, 'Generate AI Content Draft');

    const formCard = card('AI Content Generator (Gemini)', 'Review Required', 'pill-cyan', [
      el('div', { className: 'form-row' }, [
        fieldBox('Topic', topicInput),
        fieldBox('Platform', platformSel),
        fieldBox('Language', langSel)
      ]),
      el('div', { className: 'form-row' }, [
        fieldBox('Category', catInput),
        fieldBox('Audience', audInput),
        fieldBox('Tone', toneSel)
      ]),
      genBtn,
      genStatus
    ]);

    const listBox = el('div', { className: 'cards-box' });
    if (!data.items.length) {
      listBox.appendChild(el('div', { className: 'kpi-label' }, 'No content drafts yet.'));
    } else {
      data.items.forEach((item) => {
        const badgeClass = item.approvalStatus === 'approved' ? 'pill-green' : (item.approvalStatus === 'rejected' ? 'pill-red' : 'pill-orange');
        const scriptArea = el('textarea', { className: 'input' });
        scriptArea.value = item.payload?.short_script || item.payload?.youtube_shorts_reel?.script_hinglish || JSON.stringify(item.payload, null, 2);

        listBox.appendChild(el('div', { className: 'list-item' }, [
          el('div', { className: 'list-item-row' }, [
            el('strong', {}, `${item.topic} (${item.platform} • ${item.language})`),
            el('div', { style: 'display:flex;gap:6px;flex-wrap:wrap;' }, [
              el('span', { className: 'pill' }, `Source: ${item.sourceType}`),
              el('span', { className: `pill ${badgeClass}` }, item.approvalStatus)
            ])
          ]),
          scriptArea,
          el('div', { className: 'form-row' }, [
            el('button', {
              type: 'button',
              className: 'btn btn-ghost',
              onClick: async () => {
                await apiFetch(`/api/content/${item._id}`, {
                  method: 'PATCH',
                  body: JSON.stringify({ payload: { short_script: scriptArea.value } })
                });
                showToast('Draft edits saved.', 'success');
              }
            }, 'Save Edits'),
            el('button', {
              type: 'button',
              className: 'btn btn-green',
              onClick: async () => {
                await apiFetch(`/api/content/${item._id}/approve`, { method: 'POST' });
                showToast('Content approved.', 'success');
                renderAiContent();
              }
            }, 'Approve'),
            el('button', {
              type: 'button',
              className: 'btn btn-red',
              onClick: async () => {
                await apiFetch(`/api/content/${item._id}/reject`, { method: 'POST' });
                showToast('Content rejected.', 'info');
                renderAiContent();
              }
            }, 'Reject')
          ])
        ]));
      });
    }

    viewContent.append(formCard, card('Content History & Approval Queue', `${data.items.length} items`, 'pill-purple', listBox));
  }

  async function renderVideoStudio() {
    const jobsRes = await apiFetch('/api/video/jobs');
    clearNode(viewContent);

    const videoFile = el('input', { type: 'file', className: 'input', accept: 'video/*' });
    const audioFile = el('input', { type: 'file', className: 'input', accept: 'audio/*' });
    const videoUrl = el('input', { type: 'text', className: 'input', placeholder: 'https://... (direct .mp4 or YouTube/IG/FB URL)' });
    const overlayText = el('input', { type: 'text', className: 'input', placeholder: 'Optional hook/watermark text' });
    const subtitleText = el('input', { type: 'text', className: 'input', placeholder: 'Optional caption / SRT subtitle line' });
    const startTime = el('input', { type: 'number', className: 'input', min: '0', value: '0' });
    const duration = el('input', { type: 'number', className: 'input', min: '0', value: '0' });
    const speed = el('select', { className: 'input' }, [
      el('option', { value: '1.0' }, '1.0x Normal'),
      el('option', { value: '1.15' }, '1.15x Fast'),
      el('option', { value: '1.25' }, '1.25x Reels Pace')
    ]);
    const hindiScript = el('input', { type: 'text', className: 'input', placeholder: 'Optional Hindi voiceover script (Edge-TTS)' });
    const hindiVoice = el('select', { className: 'input' }, [
      el('option', { value: 'hi-IN-MadhurNeural' }, 'Hindi Male (Madhur)'),
      el('option', { value: 'hi-IN-SwaraNeural' }, 'Hindi Female (Swara)'),
      el('option', { value: 'en-IN-PrabhatNeural' }, 'English India Male (Prabhat)'),
      el('option', { value: 'en-IN-NeerjaNeural' }, 'English India Female (Neerja)')
    ]);
    const chkVertical = el('input', { type: 'checkbox', checked: true });
    const chkSquare = el('input', { type: 'checkbox' });
    const chkMute = el('input', { type: 'checkbox' });
    const chkAutoDub = el('input', { type: 'checkbox' });

    const jobStatusArea = el('div', { className: 'cards-box' }, el('div', { className: 'kpi-label' }, 'Submit a video above or monitor persistent background jobs below.'));
    const searchTopicInput = el('input', { type: 'text', className: 'input', placeholder: 'Search topic (e.g. AI digital marketing)' });
    const searchResultsBox = el('div', { className: 'cards-box' });

    async function pollJob(jobId) {
      if (activeVideoPollTimer) clearInterval(activeVideoPollTimer);
      const tick = async () => {
        try {
          const job = await apiFetch(`/api/video/job/${encodeURIComponent(jobId)}`);
          clearNode(jobStatusArea);
          jobStatusArea.appendChild(el('div', { className: 'list-item' }, [
            el('div', { className: 'list-item-row' }, [
              el('strong', {}, `${job.jobId} — ${job.status.toUpperCase()}`),
              el('span', { className: 'pill pill-orange' }, `${job.percent || 0}%`)
            ]),
            el('div', {}, job.message || ''),
            el('div', { className: 'progress-track' }, el('div', { className: 'progress-fill', style: `width:${job.percent || 0}%` })),
            job.status === 'processing' || job.status === 'queued'
              ? el('button', {
                  type: 'button',
                  className: 'btn btn-red',
                  onClick: async () => {
                    await apiFetch(`/api/video/job/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' });
                    showToast('Cancellation requested.', 'warning');
                  }
                }, 'Cancel Job')
              : null,
            job.status === 'completed' && job.output?.publicUrl
              ? el('div', {}, [
                  el('a', { href: job.output.publicUrl, download: job.output.fileName, className: 'btn btn-cyan' }, `Download ${job.output.fileName}`),
                  el('video', { src: job.output.publicUrl, controls: true, style: 'width:100%;max-height:240px;margin-top:10px;border-radius:10px;background:#000;' })
                ])
              : null,
            job.error ? el('div', { className: 'pill pill-red' }, job.error) : null
          ]));

          if (['completed', 'failed', 'cancelled'].includes(job.status)) {
            clearInterval(activeVideoPollTimer);
            activeVideoPollTimer = null;
            renderVideoStudio();
          }
        } catch {
          clearInterval(activeVideoPollTimer);
          activeVideoPollTimer = null;
        }
      };
      await tick();
      activeVideoPollTimer = setInterval(tick, 1800);
    }

    const startBtn = el('button', {
      type: 'button',
      className: 'btn btn-orange',
      onClick: async () => {
        if ((!videoFile.files || !videoFile.files.length) && !videoUrl.value.trim()) {
          showToast('Select a video file or enter a public video URL.', 'warning');
          return;
        }
        startBtn.disabled = true;
        try {
          const fd = new FormData();
          if (videoFile.files.length) fd.append('video', videoFile.files[0]);
          else fd.append('videoUrl', videoUrl.value.trim());
          if (audioFile.files.length) fd.append('audio', audioFile.files[0]);
          fd.append('overlayText', overlayText.value.trim());
          fd.append('subtitleText', subtitleText.value.trim());
          fd.append('startTime', startTime.value);
          fd.append('duration', duration.value);
          fd.append('speed', speed.value);
          fd.append('convertToVertical', chkVertical.checked);
          fd.append('cropSquare', chkSquare.checked);
          fd.append('muteAudio', chkMute.checked);
          fd.append('autoTranslateHindi', chkAutoDub.checked);
          fd.append('hindiScriptText', hindiScript.value.trim());
          fd.append('hindiVoice', hindiVoice.value);

          const res = await apiFetch('/api/video/edit', { method: 'POST', body: fd });
          showToast(`Job ${res.jobId} queued!`, 'success');
          pollJob(res.jobId);
        } catch (err) {
          showToast(err.message, 'error');
        } finally {
          startBtn.disabled = false;
        }
      }
    }, 'Queue & Edit Video');

    const ccBtn = el('button', {
      type: 'button',
      className: 'btn btn-cyan',
      onClick: async () => {
        const q = searchTopicInput.value.trim() || 'AI tools digital marketing';
        const data = await apiFetch(`/api/youtube/research?q=${encodeURIComponent(q)}&cc=true`);
        clearNode(searchResultsBox);
        if (!data.results.length) {
          searchResultsBox.appendChild(el('div', {}, 'No Creative Commons videos found.'));
          return;
        }
        data.results.forEach(v => {
          searchResultsBox.appendChild(el('div', { className: 'list-item' }, [
            el('div', { className: 'list-item-row' }, [
              el('div', {}, [el('strong', {}, v.title), el('div', { className: 'kpi-label' }, `${v.channel} • ${v.views} views`)]),
              el('button', { type: 'button', className: 'btn btn-green', onClick: () => { videoUrl.value = v.url; showToast('URL loaded into editor.', 'info'); } }, 'Use URL')
            ])
          ]));
        });
      }
    }, 'Search YouTube CC');

    const stockBtn = el('button', {
      type: 'button',
      className: 'btn btn-green',
      onClick: async () => {
        const q = searchTopicInput.value.trim() || 'technology ai marketing';
        const data = await apiFetch(`/api/stock/videos?q=${encodeURIComponent(q)}`);
        clearNode(searchResultsBox);
        (data.notes || []).forEach(n => searchResultsBox.appendChild(el('div', { className: 'pill pill-orange' }, n)));
        (data.results || []).forEach(v => {
          searchResultsBox.appendChild(el('div', { className: 'list-item' }, [
            el('div', { className: 'list-item-row' }, [
              el('div', {}, [
                el('strong', {}, v.title),
                el('div', { className: 'kpi-label' }, `${v.source} • ${v.license} • ${v.duration || 0}s`)
              ]),
              el('button', { type: 'button', className: 'btn btn-cyan', onClick: () => { videoUrl.value = v.mp4Url; showToast('Stock URL loaded.', 'info'); } }, 'Use Stock Clip')
            ])
          ]));
        });
      }
    }, 'Search Stock Videos');

    const editorCard = card('Video AI Studio (Persistent FFmpeg Worker)', 'FFmpeg Ready', 'pill-orange', [
      el('div', { className: 'form-row' }, [
        fieldBox('Source Video File', videoFile),
        el('div', { className: 'field' }, [el('label', {}, 'Custom Audio File (Optional)'), audioFile])
      ]),
      el('div', { className: 'field' }, [el('label', {}, 'Or Public Video URL (SSRF-Validated)'), videoUrl]),
      el('div', { className: 'form-row' }, [
        el('div', { className: 'field' }, [el('label', {}, 'Start Time (seconds)'), startTime]),
        el('div', { className: 'field' }, [el('label', {}, 'Duration (0 = full)'), duration]),
        fieldBox('Playback Speed', speed)
      ]),
      el('div', { className: 'form-row' }, [
        fieldBox('Overlay Hook Text', overlayText),
        fieldBox('Subtitle / SRT Text', subtitleText)
      ]),
      el('div', { className: 'form-row' }, [
        fieldBox('AI Voiceover Script', hindiScript),
        fieldBox('Voice', hindiVoice)
      ]),
      el('div', { className: 'checkbox-row' }, [
        el('label', {}, [chkVertical, '9:16 Vertical (1080x1920)']),
        el('label', {}, [chkSquare, '1:1 Square Crop (when non-vertical)']),
        el('label', {}, [chkMute, 'Mute Original Audio']),
        el('label', {}, [chkAutoDub, 'Auto English → Hindi Dub (Gemini + Edge-TTS)'])
      ]),
      startBtn,
      jobStatusArea
    ]);

    const researchCard = card('Stock & Creative Commons Finder', 'Inline Search', 'pill-cyan', [
      el('div', { className: 'form-row' }, [
        fieldBox('Search Topic', searchTopicInput),
        ccBtn,
        stockBtn
      ]),
      searchResultsBox
    ]);

    const historyBox = el('div', { className: 'cards-box' });
    (jobsRes.jobs || []).forEach(j => {
      historyBox.appendChild(el('div', { className: 'list-item' }, [
        el('div', { className: 'list-item-row' }, [
          el('strong', {}, `${j.jobId} (${j.status})`),
          el('div', { style: 'display:flex;gap:6px;' }, [
            j.output?.publicUrl ? el('a', { href: j.output.publicUrl, target: '_blank', className: 'btn btn-cyan' }, 'Preview') : null,
            ['failed', 'cancelled'].includes(j.status)
              ? el('button', { type: 'button', className: 'btn btn-orange', onClick: async () => { await apiFetch(`/api/video/job/${j.jobId}/retry`, { method: 'POST' }); renderVideoStudio(); } }, 'Retry')
              : null
          ])
        ]),
        el('div', { className: 'kpi-label' }, j.error || j.message || '')
      ]));
    });

    viewContent.append(editorCard, researchCard, card('Persistent Video Job History', `${(jobsRes.jobs || []).length} jobs`, 'pill-purple', historyBox));
  }

  async function renderYouTube() {
    clearNode(viewContent);
    let chRes = null;
    try { chRes = await apiFetch('/api/youtube/channel'); } catch (e) { chRes = { success: false, error: e.message }; }

    const fileInput = el('input', { type: 'file', className: 'input', accept: 'video/*' });
    const titleInput = el('input', { type: 'text', className: 'input', placeholder: 'Video / Short Title' });
    const descInput = el('input', { type: 'text', className: 'input', placeholder: 'Description & tags' });
    const privacySel = el('select', { className: 'input' }, [
      el('option', { value: 'private' }, 'Private'),
      el('option', { value: 'unlisted' }, 'Unlisted'),
      el('option', { value: 'public' }, 'Public')
    ]);
    const uploadOut = el('div', { className: 'output-box' }, chRes.success ? `Connected: ${chRes.channel.title} | Subs: ${chRes.channel.subscribers} | Views: ${chRes.channel.views}` : `YouTube status: ${chRes.error}`);

    const uploadBtn = el('button', {
      type: 'button',
      className: 'btn btn-red',
      onClick: async () => {
        if (!fileInput.files.length) return showToast('Select a video file first.', 'warning');
        if (privacySel.value === 'public' && !confirm('Publish this video publicly on YouTube?')) return;
        uploadBtn.disabled = true;
        uploadOut.textContent = 'Uploading to YouTube Data API v3...';
        try {
          const fd = new FormData();
          fd.append('video', fileInput.files[0]);
          fd.append('title', titleInput.value.trim() || fileInput.files[0].name);
          fd.append('description', descInput.value.trim());
          fd.append('privacyStatus', privacySel.value);
          const res = await apiFetch('/api/youtube/upload', { method: 'POST', body: fd });
          uploadOut.textContent = JSON.stringify(res, null, 2);
          showToast('Uploaded to YouTube!', 'success');
        } catch (err) {
          uploadOut.textContent = err.message;
          showToast(err.message, 'error');
        } finally {
          uploadBtn.disabled = false;
        }
      }
    }, 'Upload to YouTube');

    const gallery = el('div', { className: 'yt-gallery' });
    if (chRes.success && chRes.channel?.recentVideos) {
      chRes.channel.recentVideos.forEach(v => {
        gallery.appendChild(el('a', { className: 'yt-card', href: `https://youtube.com/watch?v=${v.videoId}`, target: '_blank' }, [
          el('div', { className: 'yt-thumb-wrap' }, [
            v.thumbnail ? el('img', { src: v.thumbnail, alt: v.title, loading: 'lazy', decoding: 'async' }) : null
          ]),
          el('div', { style: 'padding:8px;' }, [
            el('div', { style: 'font-weight:700;font-size:12px;' }, v.title),
            el('div', { className: 'kpi-label' }, `${v.views} views`)
          ])
        ]));
      });
    }

    viewContent.append(
      card('YouTube Studio', chRes.success ? 'Connected' : 'Auth Needed', chRes.success ? 'pill-green' : 'pill-red', [
        el('div', { className: 'form-row' }, [
          el('a', { href: '/api/youtube/auth', className: 'btn btn-red' }, 'Connect / Re-Authorize Google OAuth'),
          el('button', { type: 'button', className: 'btn btn-cyan', onClick: renderYouTube }, 'Refresh Live Channel Stats')
        ]),
        uploadOut,
        gallery
      ]),
      card('Direct YouTube Upload', 'YouTube Data API v3', 'pill-cyan', [
        el('div', { className: 'form-row' }, [
          fieldBox('Video File', fileInput),
          fieldBox('Title', titleInput),
          fieldBox('Privacy', privacySel)
        ]),
        fieldBox('Description', descInput),
        uploadBtn
      ])
    );
  }

  async function renderFacebook() {
    const status = await apiFetch('/api/facebook/status');
    clearNode(viewContent);

    const tokenInput = el('input', { type: 'password', className: 'input', placeholder: 'Paste Meta User Access Token' });
    const postMsg = el('textarea', { className: 'input', placeholder: 'Write Facebook Page post message...' });
    const fbVideo = el('input', { type: 'file', className: 'input', accept: 'video/*' });
    const fbTitle = el('input', { type: 'text', className: 'input', placeholder: 'Video title' });
    const out = el('div', { className: 'output-box' }, JSON.stringify(status, null, 2));

    viewContent.append(
      card('Facebook Page Manager', status.connected ? `Connected: ${status.page?.name}` : 'Disconnected', status.connected ? 'pill-green' : 'pill-orange', [
        el('form', {
          className: 'form-row',
          onSubmit: async (e) => {
            e.preventDefault();
            const res = await apiFetch('/api/facebook/connect-token', {
              method: 'POST',
              body: JSON.stringify({ token: tokenInput.value })
            });
            out.textContent = JSON.stringify(res, null, 2);
            showToast('Facebook Page connected!', 'success');
            renderFacebook();
          }
        }, [
          fieldBox('Meta Access Token', tokenInput),
          el('button', { type: 'submit', className: 'btn btn-blue' }, 'Connect Page')
        ]),
        out
      ]),
      card('Publish to Facebook Page', 'Meta Graph v21.0', 'pill-blue', [
        fieldBox('Text Post', postMsg),
        el('button', {
          type: 'button',
          className: 'btn btn-blue',
          onClick: async () => {
            if (!confirm('Publish this post to your Facebook Page?')) return;
            const res = await apiFetch('/api/facebook/post', { method: 'POST', body: JSON.stringify({ message: postMsg.value }) });
            out.textContent = JSON.stringify(res, null, 2);
            showToast('Published to Facebook!', 'success');
          }
        }, 'Publish Text Post'),
        el('div', { className: 'form-row', style: 'margin-top:10px;' }, [
          el('div', { className: 'field' }, [el('label', {}, 'Video File (.mp4)'), fbVideo]),
          fieldBox('Video Title', fbTitle)
        ]),
        el('button', {
          type: 'button',
          className: 'btn btn-cyan',
          onClick: async () => {
            if (!fbVideo.files.length) return showToast('Select a video file.', 'warning');
            if (!confirm('Upload this video to your Facebook Page?')) return;
            const fd = new FormData();
            fd.append('video', fbVideo.files[0]);
            fd.append('title', fbTitle.value);
            const res = await apiFetch('/api/facebook/upload', { method: 'POST', body: fd });
            out.textContent = JSON.stringify(res, null, 2);
            showToast('Video uploaded to Facebook!', 'success');
          }
        }, 'Upload Video to Page')
      ])
    );
  }

  async function renderInstagram() {
    const status = await apiFetch('/api/instagram/status');
    clearNode(viewContent);

    const urlInput = el('input', { type: 'url', className: 'input', placeholder: 'https://public-domain.com/reel.mp4 (Public HTTPS required by Meta)' });
    const capInput = el('textarea', { className: 'input', placeholder: 'Instagram Reel caption & hashtags...' });
    const out = el('div', { className: 'output-box' }, JSON.stringify(status, null, 2));

    viewContent.append(
      card('Instagram Professional Manager', status.connected ? `@${status.account?.username || status.account?.id}` : 'Not Linked', status.connected ? 'pill-green' : 'pill-orange', [
        fieldBox('Public HTTPS Reel Video URL', urlInput),
        fieldBox('Caption', capInput),
        el('button', {
          type: 'button',
          className: 'btn btn-purple',
          onClick: async () => {
            if (!confirm('Publish Reel to Instagram Business account?')) return;
            out.textContent = 'Creating container, polling processing status, and publishing...';
            try {
              const res = await apiFetch('/api/instagram/upload', {
                method: 'POST',
                body: JSON.stringify({ videoUrl: urlInput.value, caption: capInput.value })
              });
              out.textContent = JSON.stringify(res, null, 2);
              showToast('Instagram Reel published!', 'success');
            } catch (err) {
              out.textContent = err.message;
              showToast(err.message, 'error');
            }
          }
        }, 'Publish Reel (With Container Polling)'),
        out
      ])
    );
  }

  async function renderSocialManager() {
    const data = await apiFetch('/api/social/overview');
    clearNode(viewContent);

    const mediaFile = el('input', { type: 'file', className: 'input', accept: 'video/*,image/*' });
    const titleIn = el('input', { type: 'text', className: 'input', placeholder: 'Post title' });
    const capIn = el('input', { type: 'text', className: 'input', placeholder: 'Caption & hashtags' });
    const chkYt = el('input', { type: 'checkbox', checked: true });
    const chkFb = el('input', { type: 'checkbox' });
    const chkIg = el('input', { type: 'checkbox' });
    const chkAuto = el('input', { type: 'checkbox' });

    const queueCard = card('Queue Media for Multi-Platform Review & Publishing', 'Approval Gate', 'pill-cyan', [
      el('div', { className: 'form-row' }, [
        fieldBox('Media File', mediaFile),
        fieldBox('Title', titleIn)
      ]),
      fieldBox('Caption', capIn),
      el('div', { className: 'checkbox-row' }, [
        el('label', {}, [chkYt, 'YouTube']),
        el('label', {}, [chkFb, 'Facebook']),
        el('label', {}, [chkIg, 'Instagram']),
        el('label', { style: 'color:var(--accent-orange);' }, [chkAuto, 'Queue for Immediate Worker Dispatch (Unchecked = Review First)'])
      ]),
      el('button', {
        type: 'button',
        className: 'btn btn-cyan',
        onClick: async () => {
          const plats = [];
          if (chkYt.checked) plats.push('youtube');
          if (chkFb.checked) plats.push('facebook');
          if (chkIg.checked) plats.push('instagram');
          const fd = new FormData();
          fd.append('title', titleIn.value);
          fd.append('caption', capIn.value);
          fd.append('platforms', JSON.stringify(plats));
          fd.append('autoPublish', chkAuto.checked);
          if (mediaFile.files.length) fd.append('media', mediaFile.files[0]);
          await apiFetch('/api/media/upload', { method: 'POST', body: fd });
          showToast('Saved to publishing queue.', 'success');
          renderSocialManager();
        }
      }, 'Save to Publishing Queue')
    ]);

    const histBox = el('div', { className: 'cards-box' });
    (data.history || []).forEach(h => {
      histBox.appendChild(el('div', { className: 'list-item' }, [
        el('div', { className: 'list-item-row' }, [
          el('strong', {}, `[${h.platform.toUpperCase()}] ${h.title || 'Untitled'}`),
          el('span', { className: `pill ${h.status === 'published' ? 'pill-green' : (h.status === 'failed' ? 'pill-red' : 'pill-orange')}` }, h.status)
        ]),
        h.externalUrl ? el('a', { href: h.externalUrl, target: '_blank', className: 'kpi-label' }, h.externalUrl) : null,
        h.error ? el('div', { className: 'pill pill-red' }, h.error) : null,
        el('div', { className: 'form-row' }, [
          h.status === 'pending_review'
            ? el('button', { type: 'button', className: 'btn btn-green', onClick: async () => { if (confirm('Approve and dispatch real upload?')) { await apiFetch(`/api/publishing/${h._id}/approve`, { method: 'POST' }); renderSocialManager(); } } }, 'Approve & Publish')
            : null,
          h.status === 'failed'
            ? el('button', { type: 'button', className: 'btn btn-orange', onClick: async () => { await apiFetch(`/api/publishing/${h._id}/retry`, { method: 'POST' }); renderSocialManager(); } }, 'Retry')
            : null
        ])
      ]));
    });

    viewContent.append(queueCard, card('Publishing Queue & History', `${(data.history || []).length} records`, 'pill-purple', histBox));
  }

  async function renderAutoApply() {
    const queryIn = el('input', { type: 'text', className: 'input', placeholder: 'e.g. Full Stack Developer, Digital Marketing, React' });
    const locIn = el('input', { type: 'text', className: 'input', placeholder: 'Location filter (optional, e.g. India or Remote)' });
    const realData = await apiFetch('/api/jobs?realOnly=true');
    clearNode(viewContent);

    const searchBtn = el('button', {
      type: 'button',
      className: 'btn btn-green',
      onClick: async () => {
        searchBtn.disabled = true;
        try {
          const res = await apiFetch('/api/jobs/discover', {
            method: 'POST',
            body: JSON.stringify({ query: queryIn.value, location: locIn.value })
          });
          showToast(`Discovered ${res.count} real jobs!`, 'success');
          renderAutoApply();
        } catch (err) {
          showToast(err.message, 'error');
        } finally {
          searchBtn.disabled = false;
        }
      }
    }, 'Discover Real Jobs');

    const jobsBox = el('div', { className: 'cards-box' });
    if (!realData.jobs.length) {
      jobsBox.appendChild(el('div', { className: 'kpi-label' }, 'No real discovered jobs yet. Click "Discover Real Jobs" above.'));
    } else {
      realData.jobs.forEach(j => {
        jobsBox.appendChild(el('div', { className: 'list-item' }, [
          el('div', { className: 'list-item-row' }, [
            el('div', {}, [
              el('strong', {}, `${j.title} — ${j.company}`),
              el('div', { className: 'kpi-label' }, `${j.source} • ${j.location}${j.salary ? ` • ${j.salary}` : ''} • Match: ${j.matchScore}%`)
            ]),
            el('span', { className: `pill ${j.status === 'submitted_confirmed' ? 'pill-green' : 'pill-cyan'}` }, j.status)
          ]),
          j.matchedSkills?.length ? el('div', { className: 'kpi-label' }, `Matched Skills: ${j.matchedSkills.join(', ')}`) : null,
          j.coverLetter ? el('div', { className: 'output-box' }, j.coverLetter) : null,
          el('div', { className: 'form-row' }, [
            el('a', { href: j.applyUrl, target: '_blank', className: 'btn btn-cyan' }, 'Open Official Apply Link'),
            el('button', { type: 'button', className: 'btn btn-purple', onClick: async () => { await apiFetch(`/api/jobs/${j._id}/cover-letter`, { method: 'POST' }); showToast('Tailored cover letter ready.', 'success'); renderAutoApply(); } }, 'Generate Cover Letter'),
            j.status !== 'submitted_confirmed'
              ? el('button', { type: 'button', className: 'btn btn-green', onClick: async () => { if (confirm('Confirm you actually submitted this application?')) { await apiFetch(`/api/jobs/${j._id}/mark-submitted`, { method: 'POST', body: JSON.stringify({ confirmedByUser: true }) }); renderAutoApply(); } } }, 'Mark Submitted')
              : null
          ])
        ]));
      });
    }

    viewContent.append(
      card('Real Job Discovery & Resume Matcher', 'No Fake Submissions', 'pill-green', [
        el('div', { className: 'form-row' }, [
          fieldBox('Role / Keywords', queryIn),
          fieldBox('Location', locIn),
          searchBtn
        ])
      ]),
      card('Matched Jobs & Cover Letters', `${realData.jobs.length} real jobs`, 'pill-cyan', jobsBox)
    );
  }

  async function renderWhatsApp() {
    const data = await apiFetch('/api/whatsapp/messages');
    clearNode(viewContent);

    const senderIn = el('input', { type: 'text', className: 'input', placeholder: 'Sender Name' });
    const msgIn = el('input', { type: 'text', className: 'input', placeholder: 'Incoming recruiter message to draft AI reply for...' });

    const listBox = el('div', { className: 'cards-box' });
    (data.messages || []).forEach(m => {
      const replyBox = el('textarea', { className: 'input' });
      replyBox.value = m.aiSuggestedReply || '';
      listBox.appendChild(el('div', { className: 'list-item' }, [
        el('div', { className: 'list-item-row' }, [
          el('strong', {}, `${m.senderName} (${m.direction})`),
          el('span', { className: 'pill pill-orange' }, m.approvalStatus)
        ]),
        el('div', {}, m.body),
        m.direction === 'inbound' && !m.consentOptOut ? replyBox : null,
        m.direction === 'inbound' && m.approvalStatus === 'pending_review'
          ? el('button', {
              type: 'button',
              className: 'btn btn-green',
              onClick: async () => {
                if (!confirm('Send real WhatsApp message via Cloud API?')) return;
                try {
                  await apiFetch(`/api/whatsapp/messages/${m._id}/approve-send`, {
                    method: 'POST',
                    body: JSON.stringify({ replyText: replyBox.value })
                  });
                  showToast('WhatsApp message sent!', 'success');
                  renderWhatsApp();
                } catch (err) {
                  showToast(err.message, 'error');
                }
              }
            }, 'Approve & Send via Cloud API')
          : null
      ]));
    });

    viewContent.append(
      card('WhatsApp Cloud API Assistant', data.configured ? 'Cloud API Configured' : 'Credentials Needed (Draft Mode)', data.configured ? 'pill-green' : 'pill-orange', [
        el('div', { className: 'form-row' }, [
          fieldBox('Sender', senderIn),
          fieldBox('Message', msgIn),
          el('button', {
            type: 'button',
            className: 'btn btn-purple',
            onClick: async () => {
              await apiFetch('/api/whatsapp/message', { method: 'POST', body: JSON.stringify({ sender: senderIn.value, text: msgIn.value }) });
              showToast('Draft AI reply created.', 'success');
              renderWhatsApp();
            }
          }, 'Draft AI Reply')
        ])
      ]),
      card('Conversations & Approval Queue', `${(data.messages || []).length} messages`, 'pill-cyan', listBox)
    );
  }

  async function renderCalendar() {
    const [calRes, gmailRes] = await Promise.all([
      apiFetch('/api/calendar/events?realOnly=true'),
      apiFetch('/api/gmail/recent').catch(() => ({ connected: false, emails: [] }))
    ]);
    clearNode(viewContent);

    const titleIn = el('input', { type: 'text', className: 'input', placeholder: 'Interview title' });
    const startIn = el('input', { type: 'datetime-local', className: 'input' });
    const recIn = el('input', { type: 'text', className: 'input', placeholder: 'Recruiter name / email' });

    const eventsBox = el('div', { className: 'cards-box' });
    (calRes.googleCalendar?.events || []).forEach(ev => {
      eventsBox.appendChild(el('div', { className: 'list-item' }, [
        el('strong', {}, ev.title),
        el('div', { className: 'kpi-label' }, `${ev.start} → ${ev.end}`),
        ev.htmlLink ? el('a', { href: ev.htmlLink, target: '_blank', className: 'btn btn-ghost' }, 'Open in Google Calendar') : null
      ]));
    });

    const gmailBox = el('div', { className: 'cards-box' });
    if (!gmailRes.connected) {
      gmailBox.appendChild(el('div', { className: 'pill pill-orange' }, gmailRes.message || 'Gmail scope requires Google OAuth reconnect.'));
    } else {
      (gmailRes.emails || []).forEach(em => {
        gmailBox.appendChild(el('div', { className: 'list-item' }, [
          el('strong', {}, em.subject || '(No Subject)'),
          el('div', { className: 'kpi-label' }, `${em.from} • ${em.date}`),
          el('div', { style: 'font-size:12px;' }, em.snippet)
        ]));
      });
    }

    viewContent.append(
      card('Google Calendar Interview Scheduler', calRes.googleCalendar?.connected ? 'Connected' : 'Reconnect OAuth for Calendar Scope', calRes.googleCalendar?.connected ? 'pill-green' : 'pill-orange', [
        el('div', { className: 'form-row' }, [
          fieldBox('Event Title', titleIn),
          fieldBox('Date & Time', startIn),
          fieldBox('Recruiter / Attendee Email', recIn)
        ]),
        el('div', { className: 'form-row' }, [
          el('button', {
            type: 'button',
            className: 'btn btn-purple',
            onClick: async () => {
              if (!titleIn.value || !startIn.value) return showToast('Enter title and date/time.', 'warning');
              await apiFetch('/api/calendar/events', {
                method: 'POST',
                body: JSON.stringify({
                  title: titleIn.value,
                  startIso: new Date(startIn.value).toISOString(),
                  attendeeEmail: recIn.value.includes('@') ? recIn.value : '',
                  recruiterName: recIn.value
                })
              });
              showToast('Confirmed in Google Calendar!', 'success');
              renderCalendar();
            }
          }, 'Book Confirmed Google Calendar Event'),
          el('a', { href: '/api/youtube/auth', className: 'btn btn-ghost' }, 'Authorize Calendar + Gmail Scopes')
        ])
      ]),
      card('Upcoming Google Calendar Events', `${(calRes.googleCalendar?.events || []).length} events`, 'pill-cyan', eventsBox),
      card('Recent Gmail Inbox (Read-Only)', gmailRes.connected ? 'Connected' : 'Auth Needed', gmailRes.connected ? 'pill-green' : 'pill-orange', gmailBox)
    );
  }

  async function renderVoice() {
    const hist = await apiFetch('/api/chat/history');
    clearNode(viewContent);

    const chatLog = el('div', { id: 'voiceChatLog', className: 'cards-box', style: 'min-height:280px;' });
    (hist.items || []).forEach(msg => {
      chatLog.appendChild(el('div', { className: `chat-bubble ${msg.role === 'user' ? 'chat-user' : 'chat-ai'}` }, msg.text));
    });
    chatLog.scrollTop = chatLog.scrollHeight;

    const muteChk = el('input', { type: 'checkbox', onChange: (e) => Voice.setMuted(e.target.checked) });

    viewContent.append(
      card('ALTRON Live Voice Assistant ("Hello Altron")', 'Gemini Function Calling', 'pill-cyan', [
        el('div', {}, 'Enable "Hands-Free Wake" in the top bar and say "Hello Altron" followed by any Hindi or English question (e.g. YouTube subscribers/views, edited videos, real jobs, emails, or content generation).'),
        el('div', { className: 'form-row' }, [
          el('button', { type: 'button', className: 'btn btn-green', onClick: () => Voice.toggleHandsFreeWake() }, 'Toggle "Hello Altron" Wake Mode'),
          el('button', { type: 'button', className: 'btn btn-cyan', onClick: () => Voice.startManualMic() }, 'Speak Once (Mic)'),
          el('button', { type: 'button', className: 'btn btn-ghost', onClick: () => Voice.stopPlayback() }, 'Stop Audio Playback'),
          el('button', { type: 'button', className: 'btn btn-red', onClick: async () => { await apiFetch('/api/chat/history', { method: 'DELETE' }); renderVoice(); } }, 'Clear History'),
          el('label', { style: 'display:inline-flex;align-items:center;gap:6px;' }, [muteChk, 'Mute TTS'])
        ]),
        chatLog
      ])
    );
  }

  async function renderAutomation() {
    const data = await apiFetch('/api/automation');
    clearNode(viewContent);

    const listBox = el('div', { className: 'cards-box' });
    (data.modules || []).forEach(mod => {
      const intervalIn = el('input', { type: 'number', className: 'input', min: '5', value: String(mod.intervalMinutes), style: 'max-width:110px;' });
      listBox.appendChild(el('div', { className: 'list-item' }, [
        el('div', { className: 'list-item-row' }, [
          el('div', {}, [
            el('strong', {}, `${mod.label} (${mod.moduleKey})`),
            el('div', { className: 'kpi-label' }, `Status: ${mod.lastStatus} • Last Run: ${mod.lastRunAt ? new Date(mod.lastRunAt).toLocaleString() : 'Never'}`)
          ]),
          el('span', { className: `pill ${mod.emergencyStop ? 'pill-red' : (mod.enabled ? 'pill-green' : 'pill-orange')}` }, mod.emergencyStop ? 'EMERGENCY STOP' : (mod.enabled ? 'Enabled' : 'Disabled'))
        ]),
        mod.lastError ? el('div', { className: 'pill pill-red' }, mod.lastError) : null,
        el('div', { className: 'form-row' }, [
          intervalIn,
          el('button', { type: 'button', className: 'btn btn-cyan', onClick: async () => { await apiFetch(`/api/automation/${mod.moduleKey}`, { method: 'PATCH', body: JSON.stringify({ enabled: !mod.enabled, paused: false, intervalMinutes: Number(intervalIn.value) }) }); renderAutomation(); } }, mod.enabled ? 'Disable' : 'Enable'),
          el('button', { type: 'button', className: 'btn btn-orange', onClick: async () => { await apiFetch(`/api/automation/${mod.moduleKey}`, { method: 'PATCH', body: JSON.stringify({ paused: !mod.paused }) }); renderAutomation(); } }, mod.paused ? 'Resume' : 'Pause'),
          el('button', { type: 'button', className: 'btn btn-green', onClick: async () => { try { const r = await apiFetch(`/api/automation/${mod.moduleKey}/run`, { method: 'POST' }); showToast(r.result.summary, 'success'); renderAutomation(); } catch (e) { showToast(e.message, 'error'); } } }, 'Run Now')
        ])
      ]));
    });

    viewContent.append(
      card('Central Automation Controls', 'Approval Gates Enforced', 'pill-orange', [
        el('div', { className: 'form-row' }, [
          el('button', { type: 'button', className: 'btn btn-red', onClick: async () => { await apiFetch('/api/automation/emergency-stop', { method: 'POST' }); showToast('Emergency Stop Activated!', 'warning'); renderAutomation(); } }, 'Activate Emergency Stop'),
          el('button', { type: 'button', className: 'btn btn-ghost', onClick: async () => { await apiFetch('/api/automation/emergency-clear', { method: 'POST' }); showToast('Emergency Stop Cleared.', 'info'); renderAutomation(); } }, 'Clear Emergency Stop')
        ]),
        listBox
      ])
    );
  }

  async function renderAnalytics() {
    const data = await apiFetch('/api/analytics');
    clearNode(viewContent);
    viewContent.appendChild(card('Platform Analytics (Real MongoDB & Live APIs)', 'Verified Data', 'pill-cyan', [
      el('div', { className: 'output-box' }, JSON.stringify(data.metrics, null, 2))
    ]));
  }

  async function renderLogs() {
    const [act, errs] = await Promise.all([
      apiFetch('/api/logs?type=activity'),
      apiFetch('/api/logs?type=error')
    ]);
    clearNode(viewContent);

    const actBox = el('div', { className: 'output-box' }, (act.logs || []).map(l => `[${new Date(l.createdAt).toLocaleString()}] [${l.category}] ${l.message}`).join('\n') || 'No activity logs yet.');
    const errBox = el('div', { className: 'output-box' }, (errs.logs || []).map(l => `[${new Date(l.createdAt).toLocaleString()}] [${l.category}] ${l.message}`).join('\n') || 'No error logs recorded.');
    viewContent.append(
      card('Activity Logs (Redacted)', `${(act.logs || []).length} entries`, 'pill-cyan', actBox),
      card('Error Logs (Redacted)', `${(errs.logs || []).length} entries`, 'pill-red', errBox)
    );
  }

  async function renderNotifications() {
    const data = await apiFetch('/api/notifications');
    clearNode(viewContent);
    const box = el('div', { className: 'cards-box' });
    (data.items || []).forEach(n => {
      box.appendChild(el('div', { className: 'list-item' }, [
        el('div', { className: 'list-item-row' }, [
          el('strong', {}, n.title),
          el('span', { className: `pill ${n.read ? '' : 'pill-cyan'}` }, n.read ? 'Read' : 'Unread')
        ]),
        el('div', {}, n.message)
      ]));
    });
    viewContent.append(card('Notifications', `${(data.items || []).length} total`, 'pill-cyan', [
      el('button', { type: 'button', className: 'btn btn-ghost', onClick: async () => { await apiFetch('/api/notifications/read-all', { method: 'POST' }); refreshTopStatus(); renderNotifications(); } }, 'Mark All Read'),
      box
    ]));
  }

  async function renderIntegrations() {
    const status = await apiFetch('/api/status');
    clearNode(viewContent);
    viewContent.append(card('Connected Integrations & Feature Flags', 'Live Status', 'pill-cyan', [
      el('div', { className: 'form-row' }, [
        el('a', { href: '/api/youtube/auth', className: 'btn btn-red' }, 'Connect Google (YouTube + Calendar + Gmail)'),
        el('button', { type: 'button', className: 'btn btn-blue', onClick: () => navigate('facebook') }, 'Configure Facebook / Instagram')
      ]),
      el('div', { className: 'output-box' }, JSON.stringify({
        features: status.features,
        youtube_authorized: status.youtube_authorized,
        facebook_connected: status.facebook_connected,
        instagram_connected: status.instagram_connected,
        calendar_authorized: status.calendar_authorized,
        gmail_authorized: status.gmail_authorized,
        warnings: status.warnings
      }, null, 2))
    ]));
  }

  async function renderSettings() {
    const profile = await apiFetch('/api/profile');
    clearNode(viewContent);

    const curPass = el('input', { type: 'password', className: 'input', placeholder: 'Current password' });
    const newPass = el('input', { type: 'password', className: 'input', placeholder: 'New password (min 8 chars)' });

    viewContent.append(
      card('Applicant & Owner Profile (Authenticated)', 'Protected', 'pill-green', el('div', { className: 'output-box' }, JSON.stringify(profile, null, 2))),
      card('Administrator Security Settings', currentUser?.username || 'admin', 'pill-cyan', [
        el('form', {
          onSubmit: async (e) => {
            e.preventDefault();
            await apiFetch('/api/auth/change-password', {
              method: 'POST',
              body: JSON.stringify({ currentPassword: curPass.value, newPassword: newPass.value })
            });
            curPass.value = '';
            newPass.value = '';
            showToast('Password updated!', 'success');
          }
        }, [
          el('div', { className: 'form-row' }, [
            fieldBox('Current Password', curPass),
            fieldBox('New Password', newPass)
          ]),
          el('div', { className: 'form-row', style: 'margin-top:10px;' }, [
            el('button', { type: 'submit', className: 'btn btn-cyan' }, 'Update Admin Password'),
            el('button', {
              type: 'button',
              className: 'btn btn-orange',
              onClick: async () => {
                const res = await apiFetch('/api/video/cleanup', { method: 'POST' });
                showToast(`Cleaned ${res.removedCount} temporary files.`, 'success');
              }
            }, 'Run Temp Media Cleanup')
          ])
        ])
      ])
    );
  }

  // --- Wire Shell Events & Boot ---
  document.getElementById('loginForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const errBox = document.getElementById('loginError');
    errBox.classList.add('hidden');
    try {
      const res = await apiFetch('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({
          username: document.getElementById('loginUsername').value,
          password: document.getElementById('loginPassword').value
        })
      });
      setCsrfToken(res.csrfToken);
      currentUser = res.user;
      showApp();
      await refreshTopStatus();
      await navigate('overview');
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove('hidden');
    }
  });

  document.getElementById('logoutBtn').addEventListener('click', async () => {
    await apiFetch('/api/auth/logout', { method: 'POST' }).catch(() => {});
    currentUser = null;
    showLogin();
  });

  document.getElementById('mobileMenuBtn').addEventListener('click', () => {
    sidebar.classList.toggle('open');
    sidebarBackdrop.classList.toggle('open');
  });
  sidebarBackdrop.addEventListener('click', closeMobileMenu);

  document.getElementById('micBtn').addEventListener('click', () => Voice.startManualMic());
  document.getElementById('wakeToggleBtn').addEventListener('click', () => Voice.toggleHandsFreeWake());
  document.getElementById('stopVoiceBtn').addEventListener('click', () => Voice.stopPlayback());
  document.getElementById('emergencyTopBtn').addEventListener('click', async () => {
    await apiFetch('/api/automation/emergency-stop', { method: 'POST' });
    showToast('Emergency Stop Activated!', 'warning');
    if (currentView === 'automation') renderAutomation();
  });

  const quickInput = document.getElementById('quickCmdInput');
  document.getElementById('quickCmdBtn').addEventListener('click', () => {
    const val = quickInput.value;
    quickInput.value = '';
    runQuickCommand(val);
  });
  quickInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      const val = quickInput.value;
      quickInput.value = '';
      runQuickCommand(val);
    }
  });

  Voice.setTranscriptHandler((transcript) => {
    quickInput.value = transcript;
    runQuickCommand(transcript);
    quickInput.value = '';
  });

  async function boot() {
    const params = new URLSearchParams(window.location.search);
    if (params.get('yt') === 'connected') {
      showToast('Google OAuth connected!', 'success');
      window.history.replaceState({}, '', '/');
    } else if (params.get('yt_error')) {
      showToast(`Google OAuth error: ${params.get('yt_error')}`, 'error');
      window.history.replaceState({}, '', '/');
    }
    try {
      const auth = await apiFetch('/api/auth/me');
      setCsrfToken(auth.csrfToken);
      if (auth.authenticated) {
        currentUser = auth.user;
        showApp();
        await refreshTopStatus();
        await navigate('overview');
      } else {
        showLogin();
      }
    } catch {
      showLogin();
    }
  }

  boot();
})();
