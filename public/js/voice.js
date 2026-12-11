window.AltronVoice = (() => {
  const { apiFetch, showToast } = window.AltronAPI;

  const WAKE_PATTERNS = [
    /\bhello\s*altron\b/i,
    /\bhey\s*altron\b/i,
    /\bhello\s*ultron\b/i,
    /\bhey\s*ultron\b/i,
    /\baltron\b/i,
    /\bultron\b/i,
    /हेलो\s*अल्ट्रॉन/,
    /अल्ट्रॉन/
  ];

  let recognition = null;
  let isListening = false;
  let handsFreeMode = false;
  let awaitingCommandAfterWake = false;
  let activeAudio = null;
  let voiceMuted = false;
  let onTranscriptCallback = null;

  function isSupported() {
    return 'webkitSpeechRecognition' in window || 'SpeechRecognition' in window;
  }

  function updateMicUi() {
    const micBtn = document.getElementById('micBtn');
    const wakeBtn = document.getElementById('wakeToggleBtn');
    const statusPill = document.getElementById('voiceStatePill');

    if (micBtn) micBtn.classList.toggle('listening', isListening);
    if (wakeBtn) {
      wakeBtn.textContent = handsFreeMode ? 'Hands-Free Wake: ON ("Hello Altron")' : 'Hands-Free Wake: OFF';
      wakeBtn.className = handsFreeMode ? 'btn btn-green' : 'btn btn-ghost';
    }
    if (statusPill) {
      if (awaitingCommandAfterWake) {
        statusPill.textContent = 'Listening for Command...';
        statusPill.className = 'pill pill-green';
      } else if (handsFreeMode && isListening) {
        statusPill.textContent = 'Wake Standby ("Hello Altron")';
        statusPill.className = 'pill pill-cyan';
      } else if (isListening) {
        statusPill.textContent = 'Mic Active';
        statusPill.className = 'pill pill-red';
      } else {
        statusPill.textContent = 'Voice Ready';
        statusPill.className = 'pill';
      }
    }
  }

  function playWakeChime() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = 880;
      gain.gain.value = 0.08;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      setTimeout(() => {
        osc.stop();
        ctx.close().catch(() => {});
      }, 130);
    } catch {}
  }

  function extractCommandAfterWake(transcript) {
    for (const pat of WAKE_PATTERNS) {
      const match = transcript.match(pat);
      if (match) {
        const after = transcript.slice(match.index + match[0].length).replace(/^[,.\s:-]+/, '').trim();
        return { woke: true, command: after };
      }
    }
    return { woke: false, command: '' };
  }

  function initRecognition() {
    if (recognition || !isSupported()) return;
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    recognition = new SpeechRec();
    recognition.lang = 'hi-IN';
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => {
      isListening = true;
      updateMicUi();
    };

    recognition.onresult = (event) => {
      const last = event.results[event.results.length - 1];
      if (!last || !last[0]) return;
      const transcript = String(last[0].transcript || '').trim();
      if (!transcript) return;

      if (handsFreeMode) {
        if (awaitingCommandAfterWake) {
          awaitingCommandAfterWake = false;
          updateMicUi();
          if (onTranscriptCallback) onTranscriptCallback(transcript);
          return;
        }
        const { woke, command } = extractCommandAfterWake(transcript);
        if (!woke) return;
        playWakeChime();
        if (command) {
          if (onTranscriptCallback) onTranscriptCallback(command);
        } else {
          awaitingCommandAfterWake = true;
          updateMicUi();
          speakText('हाँ, बताइए क्या काम करना है?');
        }
      } else {
        if (onTranscriptCallback) onTranscriptCallback(transcript);
      }
    };

    recognition.onerror = (e) => {
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
        handsFreeMode = false;
        showToast('Microphone permission denied by browser.', 'error');
      }
      isListening = false;
      updateMicUi();
    };

    recognition.onend = () => {
      isListening = false;
      updateMicUi();
      if (handsFreeMode) {
        setTimeout(() => {
          if (handsFreeMode && !isListening) {
            try {
              recognition.continuous = true;
              recognition.start();
            } catch {}
          }
        }, 350);
      }
    };
  }

  function startManualMic() {
    if (!isSupported()) {
      showToast('Web Speech Recognition requires Chrome or Edge.', 'warning');
      return;
    }
    initRecognition();
    if (isListening) {
      handsFreeMode = false;
      awaitingCommandAfterWake = false;
      recognition.stop();
      return;
    }
    recognition.continuous = false;
    try {
      recognition.start();
    } catch {}
  }

  function toggleHandsFreeWake() {
    if (!isSupported()) {
      showToast('Web Speech Recognition requires Chrome or Edge.', 'warning');
      return;
    }
    initRecognition();
    handsFreeMode = !handsFreeMode;
    awaitingCommandAfterWake = false;
    if (handsFreeMode) {
      recognition.continuous = true;
      try {
        if (!isListening) recognition.start();
      } catch {}
      showToast('Hands-free mode ON: Say "Hello Altron" followed by your question.', 'success');
    } else {
      recognition.stop();
      showToast('Hands-free wake mode turned OFF.', 'info');
    }
    updateMicUi();
  }

  function stopPlayback() {
    if (activeAudio) {
      try { activeAudio.pause(); activeAudio = null; } catch {}
    }
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
  }

  function setMuted(muted) {
    voiceMuted = Boolean(muted);
    if (voiceMuted) stopPlayback();
  }

  async function speakText(text) {
    if (voiceMuted || !text) return;
    stopPlayback();
    try {
      const res = await fetch('/api/voice/speak', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          ...(window.AltronAPI.getCsrfToken() ? { 'X-CSRF-Token': window.AltronAPI.getCsrfToken() } : {})
        },
        body: JSON.stringify({ text })
      });
      if (res.ok) {
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        activeAudio = new Audio(url);
        activeAudio.onended = () => URL.revokeObjectURL(url);
        await activeAudio.play().catch(() => {});
        return;
      }
    } catch {}

    if ('speechSynthesis' in window) {
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = /[\u0900-\u097F]/.test(text) ? 'hi-IN' : 'en-IN';
      window.speechSynthesis.speak(utterance);
    }
  }

  function setTranscriptHandler(fn) {
    onTranscriptCallback = fn;
  }

  return {
    setTranscriptHandler,
    startManualMic,
    toggleHandsFreeWake,
    speakText,
    stopPlayback,
    setMuted,
    updateMicUi
  };
})();
