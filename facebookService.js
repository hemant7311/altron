const fs = require('fs');
const path = require('path');

const META_TOKENS_PATH = require('./runtimePaths').dataFile('meta_tokens.json');
const GRAPH_API = 'https://graph.facebook.com/v21.0';
const GRAPH_VIDEO_API = 'https://graph-video.facebook.com/v21.0';

function loadSavedMeta() {
  if (fs.existsSync(META_TOKENS_PATH)) {
    try {
      return JSON.parse(fs.readFileSync(META_TOKENS_PATH, 'utf-8'));
    } catch (e) {}
  }
  return {
    userAccessToken: process.env.META_ACCESS_TOKEN || '',
    pageId: process.env.FACEBOOK_PAGE_ID || '',
    pageName: '',
    pageAccessToken: '',
    instagramAccountId: process.env.INSTAGRAM_ACCOUNT_ID || ''
  };
}

function saveMeta(data) {
  const existing = loadSavedMeta();
  const merged = { ...existing, ...data, updatedAt: new Date().toISOString() };
  fs.mkdirSync(path.dirname(META_TOKENS_PATH), { recursive: true, mode: 0o700 });
    fs.writeFileSync(META_TOKENS_PATH, JSON.stringify(merged, null, 2), { mode: 0o600 });
  return merged;
}

async function connectWithToken(token) {
  const cleanToken = (token || '').trim();
  if (!cleanToken) throw new Error('Access token is required.');

  const meRes = await fetch(`${GRAPH_API}/me?fields=id,name&access_token=${encodeURIComponent(cleanToken)}`);
  const me = await meRes.json();
  if (me.error) {
    throw new Error(me.error.message || 'Invalid or expired Meta access token.');
  }

  const accRes = await fetch(`${GRAPH_API}/me/accounts?fields=id,name,access_token,instagram_business_account&access_token=${encodeURIComponent(cleanToken)}`);
  const accData = await accRes.json();
  const pages = accData.data || [];

  const primaryPage = pages[0] || null;
  const saved = saveMeta({
    userId: me.id,
    userName: me.name,
    userAccessToken: cleanToken,
    pageId: primaryPage ? primaryPage.id : '',
    pageName: primaryPage ? primaryPage.name : '',
    pageAccessToken: primaryPage ? primaryPage.access_token : '',
    instagramAccountId: primaryPage?.instagram_business_account?.id || '',
    pages: pages.map(p => ({
      id: p.id,
      name: p.name,
      hasInstagram: Boolean(p.instagram_business_account?.id)
    }))
  });

  return saved;
}

async function getPageStatus() {
  const meta = loadSavedMeta();
  if (!meta.pageAccessToken || !meta.pageId) {
    return { connected: false, meta };
  }
  const res = await fetch(`${GRAPH_API}/${meta.pageId}?fields=id,name,followers_count,fan_count&access_token=${encodeURIComponent(meta.pageAccessToken)}`);
  const data = await res.json();
  if (data.error) {
    return { connected: false, error: data.error.message, meta };
  }
  return { connected: true, page: data, instagramAccountId: meta.instagramAccountId };
}

async function uploadVideoToPage({ filePath, title, description }) {
  const meta = loadSavedMeta();
  if (!meta.pageId || !meta.pageAccessToken) {
    throw new Error('Facebook Page not connected. Paste a valid Meta Access Token with pages_manage_posts permission first.');
  }
  if (!filePath || !fs.existsSync(filePath)) {
    throw new Error(`Video file not found: ${filePath}`);
  }

  const fileBuffer = fs.readFileSync(filePath);
  const blob = new Blob([fileBuffer], { type: 'video/mp4' });
  const formData = new FormData();
  formData.append('source', blob, path.basename(filePath));
  formData.append('title', title || 'Uploaded via Altron AI');
  formData.append('description', description || '');
  formData.append('access_token', meta.pageAccessToken);

  const res = await fetch(`${GRAPH_VIDEO_API}/${meta.pageId}/videos`, {
    method: 'POST',
    body: formData
  });
  const data = await res.json();
  if (data.error) {
    throw new Error(data.error.message || 'Facebook video upload failed.');
  }

  return {
    videoId: data.id,
    pageId: meta.pageId,
    pageName: meta.pageName,
    url: `https://www.facebook.com/${meta.pageId}/videos/${data.id}`
  };
}

async function uploadReelToInstagram({ videoUrl, caption }) {
  const meta = loadSavedMeta();
  if (!meta.instagramAccountId || !meta.pageAccessToken) {
    throw new Error('Instagram Business Account not linked. Connect a Facebook Page linked to your Instagram Business/Creator account first.');
  }
  if (!videoUrl) {
    throw new Error('Instagram Graph API requires a publicly accessible video URL (e.g. from your deployed Vercel/domain server).');
  }

  // Step 1: Create Reel Media Container
  const containerRes = await fetch(`${GRAPH_API}/${meta.instagramAccountId}/media`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      media_type: 'REELS',
      video_url: videoUrl,
      caption: caption || 'Posted via Altron AI',
      access_token: meta.pageAccessToken
    })
  });
  const container = await containerRes.json();
  if (container.error) {
    throw new Error(container.error.message || 'Failed to create Instagram Reel container.');
  }

  // Step 2: Publish Container
  const publishRes = await fetch(`${GRAPH_API}/${meta.instagramAccountId}/media_publish`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      creation_id: container.id,
      access_token: meta.pageAccessToken
    })
  });
  const published = await publishRes.json();
  if (published.error) {
    throw new Error(published.error.message || 'Failed to publish Instagram Reel.');
  }

  return {
    mediaId: published.id,
    instagramAccountId: meta.instagramAccountId
  };
}

module.exports = {
  loadSavedMeta,
  connectWithToken,
  getPageStatus,
  uploadVideoToPage,
  uploadReelToInstagram
};
