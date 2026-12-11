const fs = require('fs');
const path = require('path');
const { GoogleGenAI } = require('@google/genai');
const { env } = require('../config/env');
const { JobApplication } = require('../db/models');
const logger = require('../utils/logger');

function loadApplicantProfile() {
  const profilePath = path.join(env.rootDir, 'applicant_profile.json');
  if (fs.existsSync(profilePath)) {
    try {
      return JSON.parse(fs.readFileSync(profilePath, 'utf-8'));
    } catch {}
  }
  return {
    full_name: env.ownerName,
    target_roles: ['Full Stack Developer', 'Digital Marketing Specialist'],
    technical_skills: ['Node.js', 'React', 'JavaScript', 'Python', 'MongoDB'],
    digital_marketing_skills: ['SEO', 'Meta Ads', 'Google Ads', 'Lead Generation']
  };
}

function getAllProfileSkills(profile) {
  return [
    ...(Array.isArray(profile.technical_skills) ? profile.technical_skills : []),
    ...(Array.isArray(profile.digital_marketing_skills) ? profile.digital_marketing_skills : []),
    ...(Array.isArray(profile.skills) ? profile.skills : [])
  ].map(s => String(s).trim()).filter(Boolean);
}

function computeSkillMatch(job, profile) {
  const skills = getAllProfileSkills(profile);
  const haystack = `${job.title} ${job.description} ${(job.tags || []).join(' ')}`.toLowerCase();
  const matched = [];

  for (const skill of skills) {
    const token = skill.toLowerCase().split('(')[0].trim();
    if (token.length >= 2 && haystack.includes(token)) {
      matched.push(skill);
    }
  }

  const roles = (profile.target_roles || []).map(r => r.toLowerCase());
  const roleBoost = roles.some(r => {
    const words = r.split(/\s+/).filter(w => w.length > 3);
    return words.some(w => job.title.toLowerCase().includes(w));
  }) ? 25 : 0;

  const skillScore = skills.length > 0 ? Math.min(75, Math.round((matched.length / Math.min(skills.length, 6)) * 75)) : 20;
  return {
    matchScore: Math.min(100, skillScore + roleBoost),
    matchedSkills: matched.slice(0, 10)
  };
}

function stripHtml(html) {
  return String(html || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
}

async function fetchRemotiveJobs(query) {
  const url = `https://remotive.com/api/remote-jobs?search=${encodeURIComponent(query)}&limit=10`;
  const res = await fetch(url, { signal: AbortSignal.timeout(15000) });
  if (!res.ok) throw new Error(`Remotive HTTP ${res.status}`);
  const data = await res.json();
  return (data.jobs || []).map(j => ({
    externalJobId: `remotive_${j.id}`,
    source: 'remotive',
    title: j.title || 'Untitled Role',
    company: j.company_name || 'Unknown Company',
    location: j.candidate_required_location || 'Remote',
    salary: j.salary || '',
    description: stripHtml(j.description).slice(0, 1500),
    applyUrl: j.url || '',
    tags: Array.isArray(j.tags) ? j.tags : []
  }));
}

async function fetchArbeitnowJobs(query) {
  const res = await fetch('https://www.arbeitnow.com/api/job-board-api', { signal: AbortSignal.timeout(15000) });
  if (!res.ok) throw new Error(`Arbeitnow HTTP ${res.status}`);
  const data = await res.json();
  const terms = String(query || '').toLowerCase().split(/\s+/).filter(w => w.length > 2);
  return (data.data || [])
    .filter(j => {
      if (terms.length === 0) return true;
      const text = `${j.title} ${j.description} ${(j.tags || []).join(' ')}`.toLowerCase();
      return terms.some(t => text.includes(t));
    })
    .slice(0, 10)
    .map(j => ({
      externalJobId: `arbeitnow_${j.slug}`,
      source: 'arbeitnow',
      title: j.title || 'Untitled Role',
      company: j.company_name || 'Unknown Company',
      location: j.location || (j.remote ? 'Remote' : 'Unspecified'),
      salary: '',
      description: stripHtml(j.description).slice(0, 1500),
      applyUrl: j.url || '',
      tags: Array.isArray(j.tags) ? j.tags : []
    }));
}

async function fetchAdzunaJobs(query) {
  if (!env.adzunaAppId || !env.adzunaAppKey) return [];
  const url = `https://api.adzuna.com/v1/api/jobs/in/search/1?app_id=${encodeURIComponent(env.adzunaAppId)}&app_key=${encodeURIComponent(env.adzunaAppKey)}&results_per_page=10&what=${encodeURIComponent(query)}`;
  const res = await fetch(url, { signal: AbortSignal.timeout(15000) });
  if (!res.ok) throw new Error(`Adzuna HTTP ${res.status}`);
  const data = await res.json();
  return (data.results || []).map(j => ({
    externalJobId: `adzuna_${j.id}`,
    source: 'adzuna',
    title: j.title || 'Untitled Role',
    company: j.company?.display_name || 'Unknown Company',
    location: j.location?.display_name || 'India',
    salary: j.salary_min ? `${j.salary_min} - ${j.salary_max || ''}` : '',
    description: stripHtml(j.description).slice(0, 1500),
    applyUrl: j.redirect_url || '',
    tags: []
  }));
}

async function discoverJobs({ query = '', location = '' } = {}) {
  const profile = loadApplicantProfile();
  const searchQuery = String(query || '').trim() || (profile.target_roles?.[0] || 'Full Stack Developer');
  const rawResults = [];
  const sourceErrors = [];

  const tasks = [
    fetchRemotiveJobs(searchQuery).catch(e => { sourceErrors.push(`Remotive: ${e.message}`); return []; }),
    fetchArbeitnowJobs(searchQuery).catch(e => { sourceErrors.push(`Arbeitnow: ${e.message}`); return []; }),
    fetchAdzunaJobs(searchQuery).catch(e => { sourceErrors.push(`Adzuna: ${e.message}`); return []; })
  ];

  const settled = await Promise.all(tasks);
  settled.forEach(list => rawResults.push(...list));

  const locFilter = String(location || '').trim().toLowerCase();
  const filtered = locFilter
    ? rawResults.filter(j => j.location.toLowerCase().includes(locFilter) || j.location.toLowerCase().includes('remote'))
    : rawResults;

  const saved = [];
  for (const job of filtered) {
    if (!job.applyUrl) continue;
    const { matchScore, matchedSkills } = computeSkillMatch(job, profile);
    const doc = await JobApplication.findOneAndUpdate(
      { externalJobId: job.externalJobId, source: job.source },
      {
        $setOnInsert: {
          externalJobId: job.externalJobId,
          source: job.source,
          title: job.title,
          company: job.company,
          location: job.location,
          salary: job.salary,
          description: job.description,
          applyUrl: job.applyUrl,
          matchScore,
          matchedSkills,
          status: 'discovered',
          legacySimulated: false
        }
      },
      { upsert: true, returnDocument: 'after' }
    );
    saved.push(doc);
  }

  saved.sort((a, b) => b.matchScore - a.matchScore);
  logger.info('JOB', `Discovered ${saved.length} real jobs for query "${searchQuery}"`);
  return {
    query: searchQuery,
    count: saved.length,
    sourceErrors,
    jobs: saved
  };
}

async function generateCoverLetterForJob(jobId) {
  const job = await JobApplication.findById(jobId);
  if (!job) throw new Error('Job record not found.');
  const profile = loadApplicantProfile();

  const verifiedSkills = getAllProfileSkills(profile).join(', ');
  const verifiedExp = profile.experience_years || 'relevant experience';
  const verifiedEdu = profile.education || '';

  if (!env.geminiApiKey) {
    const template = `Dear Hiring Team at ${job.company},\n\nI am writing to apply for the ${job.title} position (${job.location}). Based on my verified background (${verifiedExp}; ${verifiedEdu}) and skills in ${verifiedSkills}, I am excited to contribute to your team.\n\nBest regards,\n${profile.full_name || env.ownerName}`;
    job.coverLetter = template;
    job.status = job.status === 'discovered' ? 'draft' : job.status;
    await job.save();
    return { job, sourceType: 'template_no_api_key' };
  }

  const ai = new GoogleGenAI({ vertexai: false, apiKey: env.geminiApiKey });
  const prompt = `Write a concise, tailored cover letter (max 180 words) using ONLY the applicant's verified facts below. NEVER invent degrees, companies, or metrics not listed.
Applicant Name: ${profile.full_name}
Title: ${profile.title || ''}
Verified Experience: ${verifiedExp}
Verified Education: ${verifiedEdu}
Verified Skills: ${verifiedSkills}
Target Job: ${job.title} at ${job.company} (${job.location})
Job Snippet: ${job.description.slice(0, 700)}`;

  const res = await ai.models.generateContent({
    model: env.geminiModel,
    contents: prompt,
    config: { temperature: 0.4 }
  });

  job.coverLetter = (res.text || '').trim();
  if (job.status === 'discovered') job.status = 'draft';
  await job.save();
  return { job, sourceType: 'ai_generated' };
}

module.exports = {
  loadApplicantProfile,
  computeSkillMatch,
  discoverJobs,
  generateCoverLetterForJob
};
