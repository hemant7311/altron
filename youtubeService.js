const fs = require('fs');
const path = require('path');
const { google } = require('googleapis');
const { env } = require('./src/config/env');
const { ConnectedAccount } = require('./src/db/models');
const { isDatabaseConnected } = require('./src/db/connection');
const { encryptJson, decryptJson } = require('./src/utils/crypto');

const CLIENT_SECRET_PATH = path.resolve(env.rootDir, env.youtubeClientSecretFile);
const TOKENS_PATH = path.join(env.rootDir, 'youtube_tokens.json');
const DEFAULT_CHANNEL_ID = env.youtubeChannelId || '';

const SCOPES = [
  'https://www.googleapis.com/auth/youtube.upload',
  'https://www.googleapis.com/auth/youtube.readonly',
  'https://www.googleapis.com/auth/youtube.force-ssl',
  'https://www.googleapis.com/auth/calendar.events',
  'https://www.googleapis.com/auth/calendar.readonly',
  'https://www.googleapis.com/auth/gmail.readonly'
];

async function readStoredTokens() {
  if (isDatabaseConnected()) {
    const acc = await ConnectedAccount.findOne({ provider: 'youtube' });
    if (acc && acc.encryptedTokens) {
      const dec = decryptJson(acc.encryptedTokens);
      if (dec) return dec;
    }
  }
  if (fs.existsSync(TOKENS_PATH)) {
    try {
      return JSON.parse(fs.readFileSync(TOKENS_PATH, 'utf-8'));
    } catch {
      return null;
    }
  }
  return null;
}

async function persistTokens(newTokens, meta = {}) {
  const existing = (await readStoredTokens()) || {};
  const merged = { ...existing, ...newTokens };

  if (isDatabaseConnected()) {
    await ConnectedAccount.updateOne(
      { provider: 'youtube' },
      {
        $set: {
          accountId: meta.channelId || DEFAULT_CHANNEL_ID,
          accountName: meta.channelTitle || '',
          encryptedTokens: encryptJson(merged),
          status: 'connected',
          expiresAt: merged.expiry_date ? new Date(merged.expiry_date) : null,
          metadata: {
            scopes: typeof merged.scope === 'string' ? merged.scope.split(' ') : SCOPES
          }
        }
      },
      { upsert: true }
    );
  }
  try {
    fs.writeFileSync(TOKENS_PATH, JSON.stringify(merged, null, 2), { mode: 0o600 });
  } catch {}
  return merged;
}

function createBaseOAuth2Client(redirectUri = env.googleRedirectUri) {
  if (!fs.existsSync(CLIENT_SECRET_PATH)) {
    throw new Error('client_secret.json not found in Altron directory.');
  }
  const raw = JSON.parse(fs.readFileSync(CLIENT_SECRET_PATH, 'utf-8'));
  const creds = raw.web || raw.installed;
  if (!creds) {
    throw new Error('Invalid client_secret.json format.');
  }
  return new google.auth.OAuth2(creds.client_id, creds.client_secret, redirectUri);
}

async function getOAuth2Client(redirectUri = env.googleRedirectUri) {
  const oauth2Client = createBaseOAuth2Client(redirectUri);
  const tokens = await readStoredTokens();
  if (tokens) {
    oauth2Client.setCredentials(tokens);
  }
  oauth2Client.on('tokens', (newTokens) => {
    persistTokens(newTokens).catch(() => {});
  });
  return oauth2Client;
}

function isAuthenticatedSync() {
  return fs.existsSync(TOKENS_PATH);
}

async function isAuthenticated() {
  const tokens = await readStoredTokens();
  return Boolean(tokens && (tokens.access_token || tokens.refresh_token));
}

async function getGrantedScopes() {
  const tokens = await readStoredTokens();
  if (!tokens || !tokens.scope) return [];
  return String(tokens.scope).split(/\s+/).filter(Boolean);
}

function getAuthUrl(redirectUri = env.googleRedirectUri) {
  const oauth2Client = createBaseOAuth2Client(redirectUri);
  return oauth2Client.generateAuthUrl({
    access_type: 'offline',
    prompt: 'consent',
    scope: SCOPES
  });
}

async function handleOAuthCallback(code, redirectUri = env.googleRedirectUri) {
  const oauth2Client = createBaseOAuth2Client(redirectUri);
  const { tokens } = await oauth2Client.getToken(code);
  oauth2Client.setCredentials(tokens);
  await persistTokens(tokens);
  return tokens;
}

async function getYouTubeClient() {
  if (await isAuthenticated()) {
    const auth = await getOAuth2Client();
    return google.youtube({ version: 'v3', auth });
  }
  if (env.youtubeApiKey) {
    return google.youtube({ version: 'v3', auth: env.youtubeApiKey });
  }
  throw new Error('YouTube not connected. Authorize Google OAuth in Integrations first.');
}

async function getChannelStats() {
  const authed = await isAuthenticated();
  const youtube = await getYouTubeClient();
  const params = authed
    ? { part: ['snippet', 'statistics', 'contentDetails'], mine: true }
    : { part: ['snippet', 'statistics', 'contentDetails'], id: [DEFAULT_CHANNEL_ID] };

  const res = await youtube.channels.list(params);
  const channel = res.data.items && res.data.items[0];
  if (!channel) {
    throw new Error('Channel not found.');
  }

  const uploadsPlaylistId = channel.contentDetails?.relatedPlaylists?.uploads;
  let recentVideos = [];
  if (uploadsPlaylistId) {
    const videosRes = await youtube.playlistItems.list({
      part: ['snippet', 'contentDetails'],
      playlistId: uploadsPlaylistId,
      maxResults: 10
    });
    const rawItems = videosRes.data.items || [];
    const videoIds = rawItems.map(i => i.contentDetails.videoId).filter(Boolean);
    let statsMap = {};
    if (videoIds.length > 0) {
      const statsRes = await youtube.videos.list({
        part: ['statistics'],
        id: videoIds
      });
      (statsRes.data.items || []).forEach(v => {
        statsMap[v.id] = {
          views: v.statistics?.viewCount || '0',
          likes: v.statistics?.likeCount || '0',
          comments: v.statistics?.commentCount || '0'
        };
      });
    }

    recentVideos = rawItems.map((item) => {
      const vid = item.contentDetails.videoId;
      return {
        videoId: vid,
        title: item.snippet.title,
        publishedAt: item.snippet.publishedAt,
        views: statsMap[vid]?.views || '0',
        likes: statsMap[vid]?.likes || '0',
        comments: statsMap[vid]?.comments || '0',
        thumbnail: item.snippet.thumbnails?.high?.url || item.snippet.thumbnails?.medium?.url || item.snippet.thumbnails?.default?.url
      };
    });
  }

  return {
    id: channel.id,
    title: channel.snippet.title,
    customUrl: channel.snippet.customUrl,
    subscribers: channel.statistics.subscriberCount,
    views: channel.statistics.viewCount,
    videoCount: channel.statistics.videoCount,
    recentVideos
  };
}

async function uploadVideo({ filePath, title, description, tags = [], privacyStatus = 'private', isShort = true }) {
  if (!(await isAuthenticated())) {
    throw new Error('OAuth authorization required to upload videos. Connect YouTube first.');
  }
  if (!filePath || !fs.existsSync(filePath)) {
    throw new Error(`Video file not found: ${filePath}`);
  }

  const youtube = await getYouTubeClient();
  const finalTitle = isShort && !String(title || '').toLowerCase().includes('#shorts')
    ? `${title} #Shorts`
    : title;

  const res = await youtube.videos.insert({
    part: ['snippet', 'status'],
    requestBody: {
      snippet: {
        title: String(finalTitle || 'Altron Upload').slice(0, 100),
        description: description || 'Uploaded via Altron Automation Platform',
        tags,
        categoryId: '28'
      },
      status: {
        privacyStatus: ['private', 'unlisted', 'public'].includes(privacyStatus) ? privacyStatus : 'private'
      }
    },
    media: {
      body: fs.createReadStream(filePath)
    }
  });

  if (!res.data || !res.data.id) {
    throw new Error('YouTube API did not confirm uploaded video ID.');
  }

  return {
    videoId: res.data.id,
    url: `https://youtube.com/watch?v=${res.data.id}`,
    title: res.data.snippet?.title,
    privacyStatus: res.data.status?.privacyStatus
  };
}

async function getLatestComments(videoId) {
  const youtube = await getYouTubeClient();
  const res = await youtube.commentThreads.list({
    part: ['snippet'],
    videoId,
    maxResults: 10,
    order: 'time'
  });

  return (res.data.items || []).map((item) => {
    const top = item.snippet.topLevelComment;
    return {
      commentId: top.id,
      author: top.snippet.authorDisplayName,
      text: top.snippet.textDisplay,
      publishedAt: top.snippet.publishedAt
    };
  });
}

async function replyToComment(parentId, replyText) {
  if (!(await isAuthenticated())) {
    throw new Error('OAuth authorization required to reply to comments.');
  }
  const youtube = await getYouTubeClient();
  const res = await youtube.comments.insert({
    part: ['snippet'],
    requestBody: {
      snippet: {
        parentId,
        textOriginal: replyText
      }
    }
  });
  return res.data;
}

async function researchTopics(query = 'digital marketing AI updates', creativeCommonsOnly = false) {
  const youtube = await getYouTubeClient();
  const searchParams = {
    part: ['snippet'],
    q: query,
    type: ['video'],
    order: 'viewCount',
    maxResults: 6
  };
  if (creativeCommonsOnly) {
    searchParams.videoLicense = 'creativeCommon';
  }
  const searchRes = await youtube.search.list(searchParams);

  const videoIds = (searchRes.data.items || []).map(i => i.id.videoId).filter(Boolean);
  if (videoIds.length === 0) return [];

  const detailsRes = await youtube.videos.list({
    part: ['snippet', 'statistics'],
    id: videoIds
  });

  return (detailsRes.data.items || []).map(v => ({
    videoId: v.id,
    title: v.snippet.title,
    channel: v.snippet.channelTitle,
    views: v.statistics.viewCount,
    likes: v.statistics.likeCount,
    tags: (v.snippet.tags || []).slice(0, 8),
    url: `https://youtube.com/watch?v=${v.id}`
  }));
}

module.exports = {
  SCOPES,
  isAuthenticated: isAuthenticatedSync,
  isAuthenticatedAsync: isAuthenticated,
  getGrantedScopes,
  getOAuth2Client,
  getAuthUrl,
  handleOAuthCallback,
  getChannelStats,
  uploadVideo,
  getLatestComments,
  replyToComment,
  researchTopics
};
