const { google } = require('googleapis');
const youtubeService = require('../../youtubeService');
const { InterviewRecord } = require('../db/models');
const { env } = require('../config/env');
const logger = require('../utils/logger');

async function getScopeStatus() {
  const authed = await youtubeService.isAuthenticatedAsync();
  const scopes = await youtubeService.getGrantedScopes();
  return {
    googleConnected: authed,
    calendarAuthorized: scopes.some(s => s.includes('calendar')),
    gmailAuthorized: scopes.some(s => s.includes('gmail')),
    scopes
  };
}

async function listUpcomingCalendarEvents(maxResults = 10) {
  const status = await getScopeStatus();
  if (!status.googleConnected || !status.calendarAuthorized) {
    return {
      connected: false,
      needsReconnect: true,
      message: 'Google Calendar scope not yet authorized. Click "Connect Google (YouTube + Calendar + Gmail)" to grant access.',
      events: []
    };
  }

  const auth = await youtubeService.getOAuth2Client();
  const calendar = google.calendar({ version: 'v3', auth });
  const res = await calendar.events.list({
    calendarId: 'primary',
    timeMin: new Date().toISOString(),
    maxResults,
    singleEvents: true,
    orderBy: 'startTime'
  });

  const events = (res.data.items || []).map(ev => ({
    googleEventId: ev.id,
    title: ev.summary || 'Untitled Event',
    start: ev.start?.dateTime || ev.start?.date || '',
    end: ev.end?.dateTime || ev.end?.date || '',
    htmlLink: ev.htmlLink || '',
    status: ev.status || 'confirmed'
  }));

  return { connected: true, needsReconnect: false, events };
}

async function createCalendarInterview({ title, startIso, endIso, attendeeEmail = '', recruiterName = '', notes = '' }) {
  const status = await getScopeStatus();
  if (!status.googleConnected || !status.calendarAuthorized) {
    throw new Error('Google Calendar is not authorized yet. Reconnect Google OAuth in Integrations to grant calendar permissions.');
  }

  const startDate = new Date(startIso);
  const endDate = endIso ? new Date(endIso) : new Date(startDate.getTime() + 30 * 60 * 1000);
  if (Number.isNaN(startDate.getTime())) {
    throw new Error('Invalid start date/time.');
  }

  // Duplicate prevention: check existing local or Google Calendar overlap
  const dup = await InterviewRecord.findOne({
    title,
    scheduledAt: startDate,
    status: 'confirmed_google_calendar'
  });
  if (dup) {
    throw new Error('An interview with the same title and time is already confirmed in Google Calendar.');
  }

  const auth = await youtubeService.getOAuth2Client();
  const calendar = google.calendar({ version: 'v3', auth });

  // Check availability via freebusy
  const fbRes = await calendar.freebusy.query({
    requestBody: {
      timeMin: startDate.toISOString(),
      timeMax: endDate.toISOString(),
      timeZone: env.timezone,
      items: [{ id: 'primary' }]
    }
  });
  const busy = fbRes.data.calendars?.primary?.busy || [];
  if (busy.length > 0) {
    throw new Error(`Calendar conflict detected between ${startDate.toISOString()} and ${endDate.toISOString()}.`);
  }

  const evRes = await calendar.events.insert({
    calendarId: 'primary',
    requestBody: {
      summary: title,
      description: notes || `Interview scheduled via Altron (${recruiterName || 'Recruiter'})`,
      start: { dateTime: startDate.toISOString(), timeZone: env.timezone },
      end: { dateTime: endDate.toISOString(), timeZone: env.timezone },
      ...(attendeeEmail ? { attendees: [{ email: attendeeEmail }] } : {})
    }
  });

  if (!evRes.data || !evRes.data.id) {
    throw new Error('Google Calendar API did not return a confirmed event ID.');
  }

  const record = await InterviewRecord.create({
    eventId: `gcal_${evRes.data.id}`,
    googleEventId: evRes.data.id,
    googleCalendarLink: evRes.data.htmlLink || '',
    title,
    recruiterName,
    recruiterContact: attendeeEmail,
    scheduledAt: startDate,
    scheduledSlotText: startDate.toLocaleString('en-IN', { timeZone: env.timezone }),
    timezone: env.timezone,
    status: 'confirmed_google_calendar',
    source: 'google_calendar',
    legacySimulated: false,
    notes
  });

  logger.info('COMMS', 'Created confirmed Google Calendar interview', { googleEventId: evRes.data.id });
  return record;
}

async function cancelCalendarInterview(interviewId) {
  const record = await InterviewRecord.findById(interviewId);
  if (!record) throw new Error('Interview record not found.');

  if (record.googleEventId) {
    const status = await getScopeStatus();
    if (!status.googleConnected || !status.calendarAuthorized) {
      throw new Error('Google Calendar authorization required to cancel remote event.');
    }
    const auth = await youtubeService.getOAuth2Client();
    const calendar = google.calendar({ version: 'v3', auth });
    await calendar.events.delete({
      calendarId: 'primary',
      eventId: record.googleEventId
    });
  }

  record.status = 'cancelled';
  await record.save();
  return record;
}

async function listRecentEmails(maxResults = 8) {
  const status = await getScopeStatus();
  if (!status.googleConnected || !status.gmailAuthorized) {
    return {
      connected: false,
      needsReconnect: true,
      message: 'Gmail read-only scope not authorized yet. Reconnect Google OAuth in Integrations to read recent emails.',
      emails: []
    };
  }

  const auth = await youtubeService.getOAuth2Client();
  const gmail = google.gmail({ version: 'v1', auth });
  const listRes = await gmail.users.messages.list({
    userId: 'me',
    maxResults,
    q: 'in:inbox'
  });

  const msgs = listRes.data.messages || [];
  const emails = [];
  for (const m of msgs.slice(0, maxResults)) {
    const detail = await gmail.users.messages.get({
      userId: 'me',
      id: m.id,
      format: 'metadata',
      metadataHeaders: ['From', 'Subject', 'Date']
    });
    const headers = detail.data.payload?.headers || [];
    const getH = (name) => headers.find(h => h.name.toLowerCase() === name.toLowerCase())?.value || '';
    emails.push({
      id: m.id,
      from: getH('From'),
      subject: getH('Subject'),
      date: getH('Date'),
      snippet: detail.data.snippet || ''
    });
  }

  return { connected: true, needsReconnect: false, emails };
}

module.exports = {
  getScopeStatus,
  listUpcomingCalendarEvents,
  createCalendarInterview,
  cancelCalendarInterview,
  listRecentEmails
};
