const fs = require('fs');
const path = require('path');
const { env } = require('./src/config/env');
const { ConnectedAccount } = require('./src/db/models');
const { isDatabaseConnected } = require('./src/db/connection');
const { encryptJson, decryptJson } = require('./src/utils/crypto');

const META_TOKENS_PATH = path.join(env.rootDir, 'meta_tokens.json');
const GRAPH_API = 'https://graph.facebook.com/v21.0';
const GRAPH_VIDEO_API = 'https://graph-video.facebook.com/v21.0';

async function loadSavedMetaAsync() {
  if (isDatabaseConnected()) {
    const acc = await ConnectedAccount.findOne({ provider: 'facebook' });
    if (acc && acc.encryptedTokens) {
      const dec = decryptJson(acc.encryptedTokens);
      if (dec) return dec;
    }
  }
  if (fs.existsSync(META_TOKENS_PATH)) {
    try {
      return JSON.parse(fs.readFileSync(META_TOKENS_PATH, 'utf-8'));
    } catch {}
  }
  return {
    userAccessToken: env.metaAccessToken || '',
    pageId: env.facebookPageId || '',
    pageName: '',
    pageAccessToken: '',
    instagramAccountId: env.instagramAccountId || ''
  };
}

function loadSavedMeta() {
  if (fs.existsSync(META_TOKENS_PATH)) {
    try {
      return JSON.parse(fs.readFileSync(META_TOKENS_PATH, 'utf-8'));
    } catch {}
  }
  return {
    userAccessToken: env.metaAccessToken || '',
    pageId: env.facebookPageId || '',
    pageName: '',
    pageAccessToken: '',
    instagramAccountId: env.instagramAccountId || ''
  };
}

async function saveMeta(data) {
  const existing = await loadSavedMetaAsync();
  const merged = { ...existing, ...data, updatedAt: new Date().toISOString() };

  if (isDatabaseConnected()) {
    await ConnectedAccount.updateOne(
      { provider: 'facebook' },
      {
        $set: {
          accountId: merged.pageId || merged.userId || '',
          accountName: merged.pageName || merged.userName || '',
          encryptedTokens: encryptJson(merged),
          status: merged.pageAccessToken ? 'connected' : 'disconnected',
          metadata: {
            pages: merged.pages || [],
            instagramAccountId: merged.instagramAccountId || ''
          }
        }
      },
      { upsert: true }
    );

    if (merged.instagramAccountId) {
      await ConnectedAccount.updateOne(
        { provider: 'instagram' },
        {
          $set: {
            accountId: merged.instagramAccountId,
            accountName: merged.pageName ? `${merged.pageName} (IG)` : 'Instagram Business',
            status: 'connected'
          }
        },
        { upsert: true }
      );
    }
  }

  try {
    fs.writeFileSync(META_TOKENS_PATH, JSON.stringify(merged, null, 2), { mode: 0o600 });
  } catch {}

  return {
    userId: merged.userId,
    userName: merged.userName,
    pageId: merged.pageId,
    pageName: merged.pageName,
    instagramAccountId: merged.instagramAccountId,
    pages: merged.pages || [],
    updatedAt: merged.updatedAt
  };
}

async function connectWithToken(token) {
  const cleanToken = String(token || '').trim();
  if (!cleanToken) throw new Error('Access token is required.');

  const meRes = await fetch(`${GRAPH_API}/me?fields=id,name&access_token=${encodeURIComponent(cleanToken)}`, {
    signal: AbortSignal.timeout(15000)
  });
  const me = await meRes.json();
  if (me.error) {
    throw new Error(me.error.message || 'Invalid or expired Meta access token.');
  }

  const accRes = await fetch(`${GRAPH_API}/me/accounts?fields=id,name,access_token,instagram_business_account&access_token=${encodeURIComponent(cleanToken)}`, {
    signal: AbortSignal.timeout(15000)
  });
  const accData = await accRes.json();
  if (accData.error) {
    throw new Error(accData.error.message || 'Unable to list Facebook Pages for this token.');
  }
  const pages = accData.data || [];
  const primaryPage = pages[0] || null;

  return saveMeta({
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
}

async function getPageStatus() {
  const meta = await loadSavedMetaAsync();
  if (!meta.pageAccessToken || !meta.pageId) {
    return {
      connected: false,
      hasUserToken: Boolean(meta.userAccessToken),
      pageId: meta.pageId || null,
      instagramAccountId: meta.instagramAccountId || null
    };
  }
  const res = await fetch(
    `${GRAPH_API}/${meta.pageId}?fields=id,name,followers_count,fan_count&access_token=${encodeURIComponent(meta.pageAccessToken)}`,
    { signal: AbortSignal.timeout(15000) }
  );
  const data = await res.json();
  if (data.error) {
    return { connected: false, error: data.error.message };
  }
  return {
    connected: true,
    page: data,
    instagramAccountId: meta.instagramAccountId || null
  };
}

async function getInstagramStatus() {
  const meta = await loadSavedMetaAsync();
  const token = meta.pageAccessToken || meta.userAccessToken;
  if (!meta.instagramAccountId || !token) {
    return { connected: false, instagramAccountId: meta.instagramAccountId || null };
  }
  const res = await fetch(
    `${GRAPH_API}/${meta.instagramAccountId}?fields=id,username,followers_count,media_count&access_token=${encodeURIComponent(token)}`,
    { signal: AbortSignal.timeout(15000) }
  );
  const data = await res.json();
  if (data.error) {
    return { connected: false, error: data.error.message, instagramAccountId: meta.instagramAccountId };
  }
  return { connected: true, account: data };
}

async function publishTextToPage({ message }) {
  const meta = await loadSavedMetaAsync();
  if (!meta.pageId || !meta.pageAccessToken) {
    throw new Error('Facebook Page not connected. Connect a Page token with pages_manage_posts first.');
  }
  const res = await fetch(`${GRAPH_API}/${meta.pageId}/feed`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(30000),
    body: JSON.stringify({
      message: String(message || '').trim(),
      access_token: meta.pageAccessToken
    })
  });
  const data = await res.json();
  if (data.error || !data.id) {
    throw new Error(data.error?.message || 'Facebook post failed.');
  }
  return {
    postId: data.id,
    pageId: meta.pageId,
    url: `https://www.facebook.com/${data.id}`
  };
}

async function uploadVideoToPage({ filePath, title, description }) {
  const meta = await loadSavedMetaAsync();
  if (!meta.pageId || !meta.pageAccessToken) {
    throw new Error('Facebook Page not connected. Connect a valid Meta Access Token with pages_manage_posts permission first.');
  }
  if (!filePath || !fs.existsSync(filePath)) {
    throw new Error(`Video file not found: ${filePath}`);
  }

  const stat = fs.statSync(filePath);
  if (stat.size > 450 * 1024 * 1024) {
    throw new Error('Video exceeds 450 MB upload limit.');
  }

  // Stream file via openAsBlob (Node 20+) so entire file is not duplicated in heap memory
  const fileBlob = await fs.openAsBlob(filePath, { type: 'video/mp4' });
  const formData = new FormData();
  formData.append('source', fileBlob, path.basename(filePath));
  formData.append('title', title || 'Uploaded via Altron AI');
  formData.append('description', description || '');
  formData.append('access_token', meta.pageAccessToken);

  const res = await fetch(`${GRAPH_VIDEO_API}/${meta.pageId}/videos`, {
    method: 'POST',
    body: formData,
    signal: AbortSignal.timeout(300000)
  });
  const data = await res.json();
  if (data.error || !data.id) {
    throw new Error(data.error?.message || 'Facebook video upload failed.');
  }

  return {
    videoId: data.id,
    pageId: meta.pageId,
    pageName: meta.pageName,
    url: `https://www.facebook.com/${meta.pageId}/videos/${data.id}`
  };
}

async function waitForInstagramContainer(containerId, accessToken, maxPolls = 12, intervalMs = 4000) {
  for (let i = 0; i < maxPolls; i++) {
    const statusRes = await fetch(
      `${GRAPH_API}/${containerId}?fields=status_code,status&access_token=${encodeURIComponent(accessToken)}`,
      { signal: AbortSignal.timeout(15000) }
    );
    const statusData = await statusRes.json();
    if (statusData.error) {
      throw new Error(statusData.error.message || 'Failed checking Instagram container status.');
    }
    const code = statusData.status_code;
    if (code === 'FINISHED') return true;
    if (code === 'ERROR' || code === 'EXPIRED') {
      throw new Error(`Instagram container failed (${code}): ${statusData.status || 'Processing error'}`);
    }
    await new Promise(r => setTimeout(r, intervalMs));
  }
  throw new Error('Timed out waiting for Instagram video container processing to finish.');
}

async function uploadReelToInstagram({ videoUrl, caption, pollFn = waitForInstagramContainer }) {
  const meta = await loadSavedMetaAsync();
  const token = meta.pageAccessToken || meta.userAccessToken;
  if (!meta.instagramAccountId || !token) {
    throw new Error('Instagram Business Account not linked. Connect a Facebook Page linked to your Instagram Professional account first.');
  }
  if (!videoUrl || !/^https:\/\//i.test(String(videoUrl).trim())) {
    throw new Error('Instagram Graph API requires a publicly accessible HTTPS video URL.');
  }

  // Step 1: Create Reel Media Container
  const containerRes = await fetch(`${GRAPH_API}/${meta.instagramAccountId}/media`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(30000),
    body: JSON.stringify({
      media_type: 'REELS',
      video_url: videoUrl.trim(),
      caption: caption || 'Posted via Altron AI',
      access_token: token
    })
  });
  const container = await containerRes.json();
  if (container.error || !container.id) {
    throw new Error(container.error?.message || 'Failed to create Instagram Reel container.');
  }

  // Step 2: Poll until container status_code === FINISHED
  await pollFn(container.id, token);

  // Step 3: Publish Container
  const publishRes = await fetch(`${GRAPH_API}/${meta.instagramAccountId}/media_publish`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    signal: AbortSignal.timeout(30000),
    body: JSON.stringify({
      creation_id: container.id,
      access_token: token
    })
  });
  const published = await publishRes.json();
  if (published.error || !published.id) {
    throw new Error(published.error?.message || 'Failed to publish Instagram Reel.');
  }

  // Fetch permalink if available
  let permalink = '';
  try {
    const mediaRes = await fetch(
      `${GRAPH_API}/${published.id}?fields=permalink&access_token=${encodeURIComponent(token)}`,
      { signal: AbortSignal.timeout(10000) }
    );
    const mediaData = await mediaRes.json();
    permalink = mediaData.permalink || '';
  } catch {}

  return {
    mediaId: published.id,
    containerId: container.id,
    instagramAccountId: meta.instagramAccountId,
    url: permalink
  };
}

module.exports = {
  loadSavedMeta,
  loadSavedMetaAsync,
  connectWithToken,
  getPageStatus,
  getInstagramStatus,
  publishTextToPage,
  uploadVideoToPage,
  uploadReelToInstagram,
  waitForInstagramContainer
};
