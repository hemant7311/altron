const path = require('path');
const fs = require('fs');
const { randomUUID } = require('node:crypto');
const { uploadDir, ensureDirectory, findFfmpeg } = require('./runtimePaths');
const ffmpeg = require('fluent-ffmpeg');
const ffmpegPath = findFfmpeg();
const { EdgeTTS } = require('node-edge-tts');

ffmpeg.setFfmpegPath(ffmpegPath);

const DUBS_DIR = path.join(uploadDir, 'dubs');

/**
 * Generates a free Hindi AI voiceover MP3 using Microsoft Edge-TTS.
 * @param {string} text - Hindi text to synthesize
 * @param {string} voice - 'hi-IN-MadhurNeural' (Male) or 'hi-IN-SwaraNeural' (Female)
 */
async function generateHindiVoice(text, voice = 'hi-IN-MadhurNeural') {
  if (!text || !text.trim()) {
    throw new Error('Hindi script text is required to generate voice.');
  }

  const allowedVoices = ['hi-IN-MadhurNeural', 'hi-IN-SwaraNeural'];
  const selectedVoice = allowedVoices.includes(voice) ? voice : 'hi-IN-MadhurNeural';
  const outName = `dub_${randomUUID()}.mp3`;
  const outPath = path.join(ensureDirectory(DUBS_DIR), outName);

  const tts = new EdgeTTS({
    voice: selectedVoice,
    lang: 'hi-IN',
    outputFormat: 'audio-24khz-48kbitrate-mono-mp3',
    timeout: 90000
  });

  let lastErr;
  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      await tts.ttsPromise(text.trim(), outPath);
      lastErr = null;
      break;
    } catch (err) {
      lastErr = err;
      if (attempt < 3) await new Promise(r => setTimeout(r, 1500 * attempt));
    }
  }
  if (lastErr) throw lastErr;

  return {
    fileName: outName,
    filePath: outPath,
    publicUrl: `/uploads/dubs/${outName}`,
    voice: selectedVoice
  };
}

/**
 * Extracts audio from a video file into a lightweight MP3 for transcription/translation.
 */
function extractAudioToMp3(videoPath) {
  return new Promise((resolve, reject) => {
    const outPath = path.join(ensureDirectory(DUBS_DIR), `src_${randomUUID()}.mp3`);
    ffmpeg(videoPath)
      .noVideo()
      .audioChannels(1)
      .audioFrequency(16000)
      .audioBitrate('48k')
      .format('mp3')
      .on('end', () => resolve(outPath))
      .on('error', (err) => reject(new Error(`Audio extraction failed (video may have no audio track): ${err.message}`)))
      .save(outPath);
  });
}

/**
 * Uses Gemini API to listen to the video's audio (e.g. English) and convert it into a natural Hindi voiceover script.
 */
async function translateVideoAudioToHindiScript(videoPath) {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey || !apiKey.trim()) {
    throw new Error('GEMINI_API_KEY .env में सेट नहीं है। ऑटो English→Hindi ट्रांसलेशन के लिए .env में GEMINI_API_KEY डालें, या नीचे सीधे Hindi Script बॉक्स में टेक्स्ट लिखें (100% फ्री)।');
  }

  const audioMp3Path = await extractAudioToMp3(videoPath);
  try {
    const audioBase64 = fs.readFileSync(audioMp3Path).toString('base64');
    const url = `https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent?key=${encodeURIComponent(apiKey.trim())}`;

    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        contents: [
          {
            parts: [
              {
                text: 'Listen carefully to this audio (which may be in English or another language). Translate and summarize what is being said into a natural, engaging, punchy Hindi voiceover script in Devanagari script (max 150 words) suitable for a short-form video (YouTube Shorts / Reels). Return ONLY the Hindi spoken text with no markdown, no labels, and no extra commentary.'
              },
              {
                inlineData: {
                  mimeType: 'audio/mp3',
                  data: audioBase64
                }
              }
            ]
          }
        ]
      })
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error?.message || `Gemini API HTTP ${res.status}`);
    }

    const hindiScript = data.candidates?.[0]?.content?.parts?.[0]?.text?.trim();
    if (!hindiScript) {
      throw new Error('Gemini could not extract/translate speech from this video.');
    }
    return hindiScript;
  } finally {
    try { fs.unlinkSync(audioMp3Path); } catch (_) {}
  }
}

module.exports = {
  generateHindiVoice,
  translateVideoAudioToHindiScript
};
