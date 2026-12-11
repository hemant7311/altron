const { GoogleGenAI, Type } = require('@google/genai');
const { env } = require('../config/env');
const youtubeService = require('../../youtubeService');
const facebookService = require('../../facebookService');
const contentService = require('./contentService');
const jobService = require('./jobService');
const calendarGmailService = require('./calendarGmailService');
const {
  VideoJob,
  PublishingHistory,
  JobApplication,
  InterviewRecord,
  WhatsAppMessage,
  AutomationSetting,
  VoiceConversation
} = require('../db/models');
const logger = require('../utils/logger');

const TOOL_DECLARATIONS = [
  {
    name: 'get_youtube_live_metrics',
    description: 'Fetches real-time YouTube channel subscribers, total views, video count, and recent videos from YouTube Data API.',
    parameters: { type: Type.OBJECT, properties: {} }
  },
  {
    name: 'get_meta_live_metrics',
    description: 'Fetches live Facebook Page followers/fans and Instagram Business followers/media count if connected.',
    parameters: { type: Type.OBJECT, properties: {} }
  },
  {
    name: 'get_video_studio_status',
    description: 'Lists recent and active FFmpeg video editing jobs and edited output files.',
    parameters: { type: Type.OBJECT, properties: {} }
  },
  {
    name: 'get_jobs_and_interviews',
    description: 'Fetches real discovered/applied jobs (excluding legacy simulated counts or separating them) and scheduled interviews.',
    parameters: { type: Type.OBJECT, properties: {} }
  },
  {
    name: 'get_communications_status',
    description: 'Fetches recent WhatsApp messages and recent Gmail inbox emails if authorized.',
    parameters: { type: Type.OBJECT, properties: {} }
  },
  {
    name: 'get_publishing_and_automation_status',
    description: 'Fetches recent publishing history and current automation module statuses.',
    parameters: { type: Type.OBJECT, properties: {} }
  },
  {
    name: 'generate_content_draft',
    description: 'Generates a real Gemini AI social media script/caption draft saved for user review (does not auto-publish).',
    parameters: {
      type: Type.OBJECT,
      properties: {
        topic: { type: Type.STRING, description: 'Content topic' },
        platform: { type: Type.STRING, description: 'youtube_short, youtube_long, instagram, facebook, or multi' },
        language: { type: Type.STRING, description: 'hindi, english, or hinglish' }
      },
      required: ['topic']
    }
  },
  {
    name: 'discover_real_jobs',
    description: 'Searches real permitted job feeds for matching roles based on user query and applicant profile.',
    parameters: {
      type: Type.OBJECT,
      properties: {
        query: { type: Type.STRING, description: 'Job search keywords, e.g. Full Stack Developer or Digital Marketing' }
      }
    }
  },
  {
    name: 'request_sensitive_action_confirmation',
    description: 'Use whenever the user asks to upload/publish publicly, send a WhatsApp reply, book a calendar interview, or start/stop background automation. Never executes without explicit user confirmation.',
    parameters: {
      type: Type.OBJECT,
      properties: {
        actionType: { type: Type.STRING, description: 'publish_video, send_whatsapp, book_interview, start_automation, stop_automation' },
        summary: { type: Type.STRING, description: 'Human-readable summary of what will happen if confirmed' }
      },
      required: ['actionType', 'summary']
    }
  }
];

async function executeToolCall(name, args = {}) {
  switch (name) {
    case 'get_youtube_live_metrics': {
      try {
        const ch = await youtubeService.getChannelStats();
        return {
          connected: true,
          title: ch.title,
          customUrl: ch.customUrl,
          subscribers: ch.subscribers,
          totalViews: ch.views,
          videoCount: ch.videoCount,
          recentVideos: (ch.recentVideos || []).slice(0, 5).map(v => ({
            title: v.title,
            views: v.views,
            likes: v.likes,
            publishedAt: v.publishedAt
          }))
        };
      } catch (err) {
        return { connected: false, error: err.message };
      }
    }
    case 'get_meta_live_metrics': {
      const [fb, ig] = await Promise.all([
        facebookService.getPageStatus().catch(e => ({ connected: false, error: e.message })),
        facebookService.getInstagramStatus().catch(e => ({ connected: false, error: e.message }))
      ]);
      return { facebook: fb, instagram: ig };
    }
    case 'get_video_studio_status': {
      const jobs = await VideoJob.find().sort({ createdAt: -1 }).limit(8).lean();
      return {
        totalRecent: jobs.length,
        jobs: jobs.map(j => ({
          jobId: j.jobId,
          status: j.status,
          percent: j.percent,
          message: j.message,
          outputFile: j.output?.fileName || '',
          publicUrl: j.output?.publicUrl || '',
          createdAt: j.createdAt
        }))
      };
    }
    case 'get_jobs_and_interviews': {
      const [realJobs, legacyJobCount, realInterviews, legacyInterviewCount] = await Promise.all([
        JobApplication.find({ legacySimulated: { $ne: true } }).sort({ createdAt: -1 }).limit(8).lean(),
        JobApplication.countDocuments({ legacySimulated: true }),
        InterviewRecord.find({ legacySimulated: { $ne: true } }).sort({ createdAt: -1 }).limit(6).lean(),
        InterviewRecord.countDocuments({ legacySimulated: true })
      ]);
      return {
        realJobsCount: realJobs.length,
        realJobs: realJobs.map(j => ({
          title: j.title,
          company: j.company,
          location: j.location,
          matchScore: j.matchScore,
          status: j.status,
          applyUrl: j.applyUrl
        })),
        legacySimulatedJobRecords: legacyJobCount,
        realInterviews,
        legacySimulatedInterviewRecords: legacyInterviewCount
      };
    }
    case 'get_communications_status': {
      const [waMsgs, gmail] = await Promise.all([
        WhatsAppMessage.find().sort({ createdAt: -1 }).limit(8).lean(),
        calendarGmailService.listRecentEmails(5).catch(e => ({ connected: false, error: e.message, emails: [] }))
      ]);
      return {
        whatsappRecentCount: waMsgs.length,
        whatsappMessages: waMsgs.map(m => ({
          sender: m.senderName || m.senderNumber,
          direction: m.direction,
          body: m.body,
          approvalStatus: m.approvalStatus,
          createdAt: m.createdAt
        })),
        gmail
      };
    }
    case 'get_publishing_and_automation_status': {
      const [pubHistory, automations] = await Promise.all([
        PublishingHistory.find().sort({ createdAt: -1 }).limit(8).lean(),
        AutomationSetting.find().lean()
      ]);
      return {
        publishingHistory: pubHistory.map(p => ({
          platform: p.platform,
          title: p.title,
          status: p.status,
          externalUrl: p.externalUrl,
          error: p.error
        })),
        automations: automations.map(a => ({
          moduleKey: a.moduleKey,
          enabled: a.enabled,
          paused: a.paused,
          emergencyStop: a.emergencyStop,
          lastStatus: a.lastStatus,
          lastRunAt: a.lastRunAt
        }))
      };
    }
    case 'generate_content_draft': {
      const res = await contentService.generateContent({
        topic: args.topic || 'AI & Digital Marketing',
        platform: args.platform || 'multi',
        language: args.language || 'hinglish'
      });
      return {
        created: true,
        id: res.record._id.toString(),
        sourceType: res.sourceType,
        approvalStatus: res.record.approvalStatus,
        payload: res.record.payload
      };
    }
    case 'discover_real_jobs': {
      const res = await jobService.discoverJobs({ query: args.query || '' });
      return {
        query: res.query,
        discoveredCount: res.count,
        topMatches: res.jobs.slice(0, 5).map(j => ({
          id: j._id.toString(),
          title: j.title,
          company: j.company,
          matchScore: j.matchScore,
          applyUrl: j.applyUrl
        })),
        sourceErrors: res.sourceErrors
      };
    }
    case 'request_sensitive_action_confirmation': {
      return {
        confirmationRequired: true,
        actionType: args.actionType,
        summary: args.summary
      };
    }
    default:
      return { error: `Unknown tool: ${name}` };
  }
}

async function handleConversation({ message, sessionId = 'default' }) {
  const cleanMsg = String(message || '').trim();
  if (!cleanMsg) {
    throw new Error('Message is required.');
  }

  await VoiceConversation.create({ sessionId, role: 'user', text: cleanMsg });

  if (!env.geminiApiKey) {
    throw new Error('GEMINI_API_KEY is missing in .env. Configure it so Altron Voice & Chat Brain can answer live queries.');
  }

  const history = await VoiceConversation.find({ sessionId }).sort({ createdAt: -1 }).limit(10).lean();
  const orderedHistory = history.reverse().slice(0, -1).map(h => ({
    role: h.role === 'assistant' ? 'model' : 'user',
    parts: [{ text: h.text }]
  }));

  const ai = new GoogleGenAI({ vertexai: false, apiKey: env.geminiApiKey });
  const systemInstruction = `You are ALTRON, an intelligent personal AI executive assistant for ${env.ownerName}.
Rules:
1. Always answer in the user's language (Hindi/Hinglish if they write or speak Hindi/Hinglish, English if English).
2. NEVER fabricate metrics, follower counts, job submissions, or email replies. ALWAYS call the provided tools to fetch real live data.
3. If an integration (e.g. Facebook, Instagram, Gmail, WhatsApp) is disconnected or lacks OAuth scope, state that clearly and tell the user which section/button connects it.
4. Distinguish clearly between real records and legacy simulated records.
5. For sensitive actions (publishing publicly, sending WhatsApp replies, booking calendar events, starting/stopping automation), call request_sensitive_action_confirmation and ask the user to confirm in the UI.
6. Keep spoken/chat replies concise, factual, and direct.`;

  const contents = [
    ...orderedHistory,
    { role: 'user', parts: [{ text: cleanMsg }] }
  ];

  const toolsUsed = [];
  let pendingConfirmation = null;
  let finalReply = '';

  for (let step = 0; step < 5; step++) {
    const response = await ai.models.generateContent({
      model: env.geminiModel,
      contents,
      config: {
        systemInstruction,
        tools: [{ functionDeclarations: TOOL_DECLARATIONS }],
        temperature: 0.3
      }
    });

    const calls = response.functionCalls;
    if (!calls || calls.length === 0) {
      finalReply = (response.text || '').trim();
      break;
    }

    const modelContent = response.candidates?.[0]?.content;
    if (modelContent) contents.push(modelContent);

    const responseParts = [];
    for (const call of calls) {
      toolsUsed.push(call.name);
      const result = await executeToolCall(call.name, call.args || {});
      if (result && result.confirmationRequired) {
        pendingConfirmation = result;
      }
      responseParts.push({
        functionResponse: {
          name: call.name,
          response: result
        }
      });
    }
    contents.push({ role: 'user', parts: responseParts });
  }

  if (!finalReply) {
    finalReply = 'मैंने लाइव डेटा चेक कर लिया है, लेकिन स्पष्ट उत्तर जनरेट करने में समस्या आई। कृपया सवाल दोबारा पूछें।';
  }

  await VoiceConversation.create({
    sessionId,
    role: 'assistant',
    text: finalReply,
    toolsUsed,
    actionTaken: pendingConfirmation ? `CONFIRM:${pendingConfirmation.actionType}` : (toolsUsed[0] || 'CHAT')
  });

  logger.info('AI', 'Voice/Chat assistant responded', { toolsUsed, sessionId });

  return {
    reply: finalReply,
    toolsUsed,
    pendingConfirmation
  };
}

module.exports = {
  handleConversation,
  executeToolCall,
  TOOL_DECLARATIONS
};
