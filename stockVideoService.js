/**
 * Stock Video Service (Pexels & Pixabay)
 * Fetches 100% copyright-free HD .mp4 video URLs based on topic.
 */

async function searchPexels(query, apiKey) {
  const url = `https://api.pexels.com/videos/search?query=${encodeURIComponent(query)}&orientation=portrait&per_page=6`;
  const res = await fetch(url, {
    headers: { Authorization: apiKey }
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `Pexels HTTP ${res.status}`);

  return (data.videos || []).map(v => {
    const hdFile = (v.video_files || []).find(f => f.quality === 'hd' && f.file_type === 'video/mp4') || v.video_files?.[0];
    return {
      source: 'Pexels (Copyright-Free)',
      id: v.id,
      title: `Pexels #${v.id} (${v.duration}s)`,
      duration: v.duration,
      thumbnail: v.image,
      mp4Url: hdFile ? hdFile.link : ''
    };
  }).filter(item => item.mp4Url);
}

async function searchPixabay(query, apiKey) {
  const url = `https://pixabay.com/api/videos/?key=${encodeURIComponent(apiKey)}&q=${encodeURIComponent(query)}&per_page=6`;
  const res = await fetch(url);
  const data = await res.json();
  if (!res.ok) throw new Error(`Pixabay HTTP ${res.status}`);

  return (data.hits || []).map(v => {
    const mp4Url = v.videos?.medium?.url || v.videos?.small?.url || v.videos?.large?.url || '';
    return {
      source: 'Pixabay (Copyright-Free)',
      id: v.id,
      title: v.tags || `Pixabay #${v.id}`,
      duration: v.duration,
      thumbnail: '',
      mp4Url
    };
  }).filter(item => item.mp4Url);
}

async function searchStockVideos(query = 'technology digital marketing') {
  const pexelsKey = process.env.PEXELS_API_KEY;
  const pixabayKey = process.env.PIXABAY_API_KEY;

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
    notes.push('Add free PEXELS_API_KEY or PIXABAY_API_KEY in .env for unlimited live topic search. Showing royalty-free sample .mp4 clips below for instant testing:');
    results.push(
      {
        source: 'CC0 Royalty-Free Clip',
        id: 'sample_1',
        title: 'Nature Flower Clip (CC0 MP4)',
        duration: 5,
        thumbnail: '',
        mp4Url: 'https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4'
      },
      {
        source: 'CC-BY Sample Clip',
        id: 'sample_2',
        title: 'Animation Demo Clip (MP4)',
        duration: 10,
        thumbnail: '',
        mp4Url: 'https://www.w3schools.com/html/mov_bbb.mp4'
      }
    );
  }

  return {
    query,
    configured: { pexels: Boolean(pexelsKey), pixabay: Boolean(pixabayKey) },
    notes,
    results
  };
}

module.exports = {
  searchStockVideos
};
