const crypto = require('crypto');
const { GoogleGenAI } = require('@google/genai');
const { env } = require('../config/env');
const { WhatsAppMessage } = require('../db/models');
const logger = require('../utils/logger');

function isConfigured() {
  return Boolean(env.whatsappPhoneNumberId && env.metaAccessToken);
}

function verifyWebhookChallenge(mode, token, challenge) {
  if (!env.whatsappVerifyToken) {
    return { ok: false, status: 503, error: 'WHATSAPP_VERIFY_TOKEN is not configured.' };
  }
  if (mode === 'subscribe' && token === env.whatsappVerifyToken) {
    return { ok: true, status: 200, challenge: String(challenge || '') };
  }
  return { ok: false, status: 403, error: 'Webhook verification failed.' };
}

function verifyWebhookSignature(rawBody, signatureHeader) {
  if (!env.whatsappAppSecret) return true; // Only enforced when WHATSAPP_APP_SECRET is set
  if (!signatureHeader || !rawBody) return false;
  const expected = 'sha256=' + crypto.createHmac('sha256', env.whatsappAppSecret).update(rawBody).digest('hex');
  try {
    return crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(signatureHeader));
  } catch {
    return false;
  }
}

async function draftAiReply(senderName, messageText) {
  if (!env.geminiApiKey) {
    return 'Thank you for your message! I have received it and will review and reply shortly.';
  }
  try {
    const ai = new GoogleGenAI({ vertexai: false, apiKey: env.geminiApiKey });
    const res = await ai.models.generateContent({
      model: env.geminiModel,
      contents: `Draft a polite, concise reply (in the same language—Hindi or English—as the incoming message) on behalf of ${env.ownerName}. Do not confirm meetings or commitments automatically—propose checking availability.\nSender: ${senderName}\nMessage: ${messageText}`,
      config: { temperature: 0.4 }
    });
    return (res.text || '').trim();
  } catch (err) {
    logger.warn('COMMS', 'Gemini WhatsApp reply draft failed', { error: err });
    return 'Thank you for reaching out. I will review your message and respond soon.';
  }
}

async function processWebhookPayload(payload) {
  const processed = [];
  const entries = Array.isArray(payload?.entry) ? payload.entry : [];

  for (const entry of entries) {
    for (const change of (entry.changes || [])) {
      const value = change.value || {};
      const contacts = value.contacts || [];
      const messages = value.messages || [];
      const statuses = value.statuses || [];

      for (const st of statuses) {
        if (st.id) {
          await WhatsAppMessage.updateOne(
            { waMessageId: st.id },
            { $set: { deliveryStatus: st.status || 'updated' } }
          );
        }
      }

      for (const msg of messages) {
        const senderNumber = msg.from || '';
        const contact = contacts.find(c => c.wa_id === senderNumber);
        const senderName = contact?.profile?.name || senderNumber;
        const bodyText = msg.text?.body || `[${msg.type || 'media'} message]`;
        const isOptOut = /^(stop|unsubscribe|cancel|optout)$/i.test(bodyText.trim());

        const aiSuggestedReply = isOptOut ? '' : await draftAiReply(senderName, bodyText);
        const doc = await WhatsAppMessage.create({
          waMessageId: msg.id || '',
          senderNumber,
          senderName,
          direction: 'inbound',
          body: bodyText,
          aiSuggestedReply,
          approvalStatus: isOptOut ? 'opted_out' : 'pending_review',
          deliveryStatus: 'received',
          consentOptOut: isOptOut
        });
        processed.push(doc);
      }
    }
  }
  return processed;
}

async function sendApprovedReply(messageId, customReplyText = '') {
  if (!isConfigured()) {
    throw new Error('BLOCKED: WHATSAPP_PHONE_NUMBER_ID and META_ACCESS_TOKEN are required to send live WhatsApp messages.');
  }

  const record = await WhatsAppMessage.findById(messageId);
  if (!record) throw new Error('Message record not found.');
  if (record.consentOptOut) {
    throw new Error('Recipient has opted out (STOP). Cannot send outgoing messages.');
  }

  const textToSend = String(customReplyText || record.aiSuggestedReply || '').trim();
  if (!textToSend) throw new Error('Reply text cannot be empty.');

  const url = `https://graph.facebook.com/v21.0/${encodeURIComponent(env.whatsappPhoneNumberId)}/messages`;
  const res = await fetch(url, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${env.metaAccessToken}`,
      'Content-Type': 'application/json'
    },
    signal: AbortSignal.timeout(20000),
    body: JSON.stringify({
      messaging_product: 'whatsapp',
      to: record.senderNumber,
      type: 'text',
      text: { body: textToSend }
    })
  });
  const data = await res.json();
  if (!res.ok || data.error || !data.messages?.[0]?.id) {
    const errMsg = data.error?.message || `WhatsApp Cloud API HTTP ${res.status}`;
    record.approvalStatus = 'failed';
    record.error = errMsg;
    await record.save();
    throw new Error(errMsg);
  }

  record.approvalStatus = 'sent';
  await record.save();

  const outbound = await WhatsAppMessage.create({
    waMessageId: data.messages[0].id,
    senderNumber: record.senderNumber,
    senderName: record.senderName,
    direction: 'outbound',
    body: textToSend,
    approvalStatus: 'sent',
    deliveryStatus: 'sent'
  });

  logger.info('COMMS', 'Sent WhatsApp Cloud API reply', { waMessageId: outbound.waMessageId });
  return outbound;
}

module.exports = {
  isConfigured,
  verifyWebhookChallenge,
  verifyWebhookSignature,
  processWebhookPayload,
  sendApprovedReply,
  draftAiReply
};
