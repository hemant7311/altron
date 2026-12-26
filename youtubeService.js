const fs = require('fs');
const path = require('path');
const { google } = require('googleapis');

const CLIENT_SECRET_PATH = path.join(__dirname, 'client_secret.json');
const TOKENS_PATH = require('./runtimePaths').dataFile('youtube_tokens.json');
const DEFAULT_CHANNEL_ID = process.env.YOUTUBE_CHANNEL_ID || 'UC8b0RByjt3Hf0-3YwMmZkZw';

const SCOPES = [
  'https://www.googleapis.com/auth/youtube.upload',
  'https://www.googleapis.com/auth/youtube.readonly',
  'https://www.googleapis.com/auth/youtube.force-ssl'
];

function getOAuth2Client(redirectUri = 'http://localhost:3000/api/youtube/callback') {
  if (!fs.existsSync(CLIENT_SECRET_PATH)) {
    throw new Error('client_secret.json not found in Altron directory.');
  }
  const raw = JSON.parse(fs.readFileSync(CLIENT_SECRET_PATH, 'utf-8'));
  const creds = raw.web || raw.installed;
  if (!creds) {
    throw new Error('Invalid client_secret.json format.');
  }

  const oauth2Client = new google.auth.OAuth2(
    creds.client_id,
    creds.client_secret,
    redirectUri
  );

  if (fs.existsSync(TOKENS_PATH)) {
    const tokens = JSON.parse(fs.readFileSync(TOKENS_PATH, 'utf-8'));
    oauth2Client.setCredentials(tokens);
  }

  oauth2Client.on('tokens', (newTokens) => {
    const existing = fs.existsSync(TOKENS_PATH)
      ? JSON.parse(fs.readFileSync(TOKENS_PATH, 'utf-8'))
      : {};
    const merged = { ...existing, ...newTokens };
    fs.mkdirSync(path.dirname(TOKENS_PATH), { recursive: true, mode: 0o700 });
    fs.writeFileSync(TOKENS_PATH, JSON.stringify(merged, null, 2), { mode: 0o600 });
  });

  return oauth2Client;
}

function isAuthenticated() {
  return fs.existsSync(TOKENS_PATH);
}

function getAuthUrl(redirectUri) {
  const oauth2Client = getOAuth2Client(redirectUri);
  return oauth2Client.generateAuthUrl({
    access_type: 'offline',
    prompt: 'consent',
    scope: SCOPES
  });
}

async function handleOAuthCallback(code, redirectUri) {
  const oauth2Client = getOAuth2Client(redirectUri);
  const { tokens } = await oauth2Client.getToken(code);
  oauth2Client.setCredentials(tokens);
  fs.mkdirSync(path.dirname(TOKENS_PATH), { recursive: true, mode: 0o700 });
    fs.writeFileSync(TOKENS_PATH, JSON.stringify(tokens, null, 2), { mode: 0o600 });
  return tokens;
}

async function getYouTubeClient() {
  if (isAuthenticated()) {
    const auth = getOAuth2Client();
    return google.youtube({ version: 'v3', auth });
  }
  if (process.env.YOUTUBE_API_KEY) {
    return google.youtube({ version: 'v3', auth: process.env.YOUTUBE_API_KEY });
  }
  throw new Error('YouTube not connected. Please click "Connect YouTube Channel" to authorize via OAuth.');
}

async function getChannelStats() {
  const youtube = await getYouTubeClient();
  const params = isAuthenticated()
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
        statsMap[v.id] = v.statistics?.viewCount || '0';
      });
    }

    recentVideos = rawItems.map((item) => ({
      videoId: item.contentDetails.videoId,
      title: item.snippet.title,
      publishedAt: item.snippet.publishedAt,
      views: statsMap[item.contentDetails.videoId] || '0',
      thumbnail: item.snippet.thumbnails?.high?.url || item.snippet.thumbnails?.medium?.url || item.snippet.thumbnails?.default?.url
    }));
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
  if (!isAuthenticated()) {
    throw new Error('OAuth authorization required to upload videos. Connect YouTube first.');
  }
  if (!filePath || !fs.existsSync(filePath)) {
    throw new Error(`Video file not found: ${filePath}`);
  }

  const youtube = await getYouTubeClient();
  const finalTitle = isShort && !title.toLowerCase().includes('#shorts')
    ? `${title} #Shorts`
    : title;

  const res = await youtube.videos.insert({
    part: ['snippet', 'status'],
    requestBody: {
      snippet: {
        title: finalTitle.slice(0, 100),
        description: description || 'Uploaded via Altron Autonomous Agent',
        tags,
        categoryId: '28' // Science & Technology
      },
      status: {
        privacyStatus // 'private', 'unlisted', or 'public'
      }
    },
    media: {
      body: fs.createReadStream(filePath)
    }
  });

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
  if (!isAuthenticated()) {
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
  isAuthenticated,
  getAuthUrl,
  handleOAuthCallback,
  getChannelStats,
  uploadVideo,
  getLatestComments,
  replyToComment,
  researchTopics
};
