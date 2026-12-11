const { GoogleGenAI } = require('@google/genai');
const { env } = require('../config/env');
const { GeneratedContent } = require('../db/models');
const logger = require('../utils/logger');

async function generateContent({
  platform = 'multi',
  language = 'hinglish',
  category = 'AI & Digital Marketing',
  audience = 'Creators & Entrepreneurs',
  tone = 'high-energy',
  topic = ''
}) {
  const cleanTopic = String(topic || '').trim() || `Latest ${category} Trends & Growth Playbook`;

  // Check recent identical cached AI generation within last 3 hours
  const threeHoursAgo = new Date(Date.now() - 3 * 60 * 60 * 1000);
  const cached = await GeneratedContent.findOne({
    platform,
    language,
    category,
    topic: cleanTopic,
    sourceType: 'ai_generated',
    createdAt: { $gte: threeHoursAgo }
  }).sort({ createdAt: -1 });

  if (cached) {
    const cloned = await GeneratedContent.create({
      platform,
      language,
      category,
      audience,
      tone,
      topic: cleanTopic,
      sourceType: 'cached',
      payload: cached.payload,
      approvalStatus: 'draft'
    });
    return { record: cloned, sourceType: 'cached' };
  }

  if (!env.geminiApiKey) {
    throw new Error('GEMINI_API_KEY is not configured. Cannot generate live AI content.');
  }

  const ai = new GoogleGenAI({ vertexai: false, apiKey: env.geminiApiKey });
  const prompt = `
Generate a structured social media content package in JSON.
Topic: "${cleanTopic}"
Platform Focus: "${platform}"
Language: "${language}" (Write in natural Hindi Devanagari if hindi, clean English if english, or natural Roman Hindi+English if hinglish)
Category: "${category}"
Target Audience: "${audience}"
Tone: "${tone}"

Return strictly valid JSON matching this schema:
{
  "topic": "${cleanTopic}",
  "hook_3_sec": "Attention-grabbing 3-second opening hook",
  "short_script": "45-60s short-form script with [Visual] and [Voice] cues",
  "youtube_title": "SEO optimized YouTube title (max 95 chars)",
  "youtube_description": "Detailed SEO description with CTA and hashtags",
  "youtube_long_outline": ["Intro hook", "Point 1", "Point 2", "Point 3", "CTA"],
  "instagram_caption": "Engaging IG caption with line breaks and CTA",
  "facebook_post": "Discussion-focused Facebook Page post",
  "hashtags": ["#Tag1", "#Tag2", "#Tag3", "#Tag4", "#Tag5"],
  "thumbnail_concept": "Visual concept for thumbnail"
}`;

  try {
    const response = await ai.models.generateContent({
      model: env.geminiModel,
      contents: prompt,
      config: {
        responseMimeType: 'application/json',
        temperature: 0.7
      }
    });

    const rawText = (response.text || '').trim();
    if (!rawText) {
      throw new Error('Gemini returned an empty response.');
    }
    const parsed = JSON.parse(rawText);
    if (!parsed.hook_3_sec && !parsed.short_script && !parsed.youtube_title) {
      throw new Error('Gemini JSON output failed schema validation.');
    }

    const record = await GeneratedContent.create({
      platform,
      language,
      category,
      audience,
      tone,
      topic: cleanTopic,
      sourceType: 'ai_generated',
      payload: parsed,
      approvalStatus: 'draft'
    });

    logger.info('AI', 'Generated real Gemini content draft', { id: record._id.toString(), platform, language });
    return { record, sourceType: 'ai_generated' };
  } catch (err) {
    logger.error('AI', 'Gemini content generation failed', { error: err });
    throw new Error(`Gemini AI generation failed: ${err.message}`);
  }
}

module.exports = {
  generateContent
};
