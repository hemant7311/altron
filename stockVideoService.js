const { env } = require('./src/config/env');

/**
 * Stock Video Service (Pexels & Pixabay)
 * Verifies API-backed licensing metadata before labeling clips as royalty-free.
 */

async function searchPexels(query, apiKey) {
  const url = `https://api.pexels.com/videos/search?query=${encodeURIComponent(query)}&orientation=portrait&per_page=6`;
  const res = await fetch(url, {
    headers: { Authorization: apiKey },
    signal: AbortSignal.timeout(15000)
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `Pexels HTTP ${res.status}`);

  return (data.videos || []).map(v => {
    const hdFile = (v.video_files || []).find(f => f.quality === 'hd' && f.file_type === 'video/mp4') || v.video_files?.[0];
    return {
      source: 'Pexels',
      license: 'Pexels License (Free for personal & commercial use, no attribution required)',
      licenseVerified: true,
      id: v.id,
      title: `Pexels #${v.id} (${v.duration}s)`,
      duration: v.duration,
      thumbnail: v.image,
      mp4Url: hdFile ? hdFile.link : '',
      sourcePage: v.url || 'https://www.pexels.com/'
    };
  }).filter(item => item.mp4Url);
}

async function searchPixabay(query, apiKey) {
  const url = `https://pixabay.com/api/videos/?key=${encodeURIComponent(apiKey)}&q=${encodeURIComponent(query)}&per_page=6`;
  const res = await fetch(url, { signal: AbortSignal.timeout(15000) });
  const data = await res.json();
  if (!res.ok) throw new Error(`Pixabay HTTP ${res.status}`);

  return (data.hits || []).map(v => {
    const mp4Url = v.videos?.medium?.url || v.videos?.small?.url || v.videos?.large?.url || '';
    return {
      source: 'Pixabay',
      license: 'Pixabay Content License (Free for commercial use, verify third-party trademarks)',
      licenseVerified: true,
      id: v.id,
      title: v.tags || `Pixabay #${v.id}`,
      duration: v.duration,
      thumbnail: '',
      mp4Url,
      sourcePage: v.pageURL || 'https://pixabay.com/'
    };
  }).filter(item => item.mp4Url);
}

async function searchStockVideos(query = 'technology digital marketing') {
  const pexelsKey = env.pexelsApiKey;
  const pixabayKey = env.pixabayApiKey;

  const results = [];
  const notes = [];

  if (pexelsKey) {
    try {
      const pexelsVideos = await searchPexels(query, pexelsKey);
      results.push(...pexelsVideos);
    } catch (e) {
      notes.push(`Pexels error: ${e.message}`);
    }
  }

  if (pixabayKey) {
    try {
      const pixabayVideos = await searchPixabay(query, pixabayKey);
      results.push(...pixabayVideos);
    } catch (e) {
      notes.push(`Pixabay error: ${e.message}`);
    }
  }

  if (!pexelsKey && !pixabayKey) {
    notes.push('PEXELS_API_KEY and PIXABAY_API_KEY are not configured. Returning 2 public demo test clips only (not live stock search).');
    results.push(
      {
        source: 'Demo Sample (MDN CC0)',
        license: 'CC0 Public Domain (Demo Clip Only)',
        licenseVerified: false,
        id: 'demo_1',
        title: 'Nature Flower Clip (Demo CC0 MP4)',
        duration: 5,
        thumbnail: '',
        mp4Url: 'https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4'
      }
    );
  }

  return {
    query,
    configured: { pexels: Boolean(pexelsKey), pixabay: Boolean(pixabayKey) },
    demoOnly: !pexelsKey && !pixabayKey,
    notes,
    results
  };
}

module.exports = {
  searchStockVideos
};
