const path = require('path');
const fs = require('fs');
const ffmpeg = require('fluent-ffmpeg');
const ffmpegPath = require('ffmpeg-static');
const { EdgeTTS } = require('node-edge-tts');
const { GoogleGenAI } = require('@google/genai');
const { env } = require('./src/config/env');

ffmpeg.setFfmpegPath(ffmpegPath);

const DUBS_DIR = path.join(env.uploadDir, 'dubs');
if (!fs.existsSync(DUBS_DIR)) {
  fs.mkdirSync(DUBS_DIR, { recursive: true });
}

/**
 * Generates a Hindi/English AI voiceover MP3 using Microsoft Edge-TTS.
 * @param {string} text - Text to synthesize
 * @param {string} voice - 'hi-IN-MadhurNeural', 'hi-IN-SwaraNeural', 'en-IN-NeerjaNeural', 'en-IN-PrabhatNeural'
 */
async function generateHindiVoice(text, voice = 'hi-IN-MadhurNeural') {
  if (!text || !text.trim()) {
    throw new Error('Voiceover text is required.');
  }

  const allowedVoices = [
    'hi-IN-MadhurNeural',
    'hi-IN-SwaraNeural',
    'en-IN-NeerjaNeural',
    'en-IN-PrabhatNeural'
  ];
  const selectedVoice = allowedVoices.includes(voice) ? voice : 'hi-IN-MadhurNeural';
  const lang = selectedVoice.startsWith('en-IN') ? 'en-IN' : 'hi-IN';
  const outName = `dub_${Date.now()}.mp3`;
  const outPath = path.join(DUBS_DIR, outName);

  const tts = new EdgeTTS({
    voice: selectedVoice,
    lang,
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

function extractAudioToMp3(videoPath) {
  return new Promise((resolve, reject) => {
    const outPath = path.join(DUBS_DIR, `src_${Date.now()}.mp3`);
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
 * Uses official @google/genai SDK to transcribe/translate video audio into a natural Hindi voiceover script.
 */
async function translateVideoAudioToHindiScript(videoPath) {
  const apiKey = env.geminiApiKey;
  if (!apiKey) {
    throw new Error('GEMINI_API_KEY is not configured in .env for auto English-to-Hindi dubbing.');
  }

  const audioMp3Path = await extractAudioToMp3(videoPath);
  try {
    const audioBase64 = fs.readFileSync(audioMp3Path).toString('base64');
    const ai = new GoogleGenAI({ vertexai: false, apiKey });
    const response = await ai.models.generateContent({
      model: env.geminiModel,
      contents: [
        {
          role: 'user',
          parts: [
            {
              text: 'Listen carefully to this audio. Translate and adapt what is being said into a natural, engaging, punchy Hindi voiceover script in Devanagari script (max 150 words) suitable for a short-form video (YouTube Shorts / Reels). Return ONLY the Hindi spoken text with no markdown or extra commentary.'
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
    });

    const hindiScript = (response.text || '').trim();
    if (!hindiScript) {
      throw new Error('Gemini could not extract/translate speech from this video.');
    }
    return hindiScript;
  } finally {
    try { fs.unlinkSync(audioMp3Path); } catch {}
  }
}

module.exports = {
  generateHindiVoice,
  translateVideoAudioToHindiScript
};
