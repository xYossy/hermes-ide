import { strict as assert } from 'node:assert';
import { createBoundedMessageStore } from './bridge_helpers.js';

// Replicate the /react handler logic so it can be exercised without booting
// the full bridge (Baileys socket + express listener).
function makeHandler({ sock, connectionState, messageStore }) {
  return async (req, res) => {
    if (!sock || connectionState !== 'connected') {
      return res.status(503).json({ error: 'Not connected' });
    }
    const messageId = String(req?.body?.messageId || '').trim();
    const emoji = typeof req?.body?.emoji === 'string' ? req.body.emoji : '';
    if (!messageId) return res.status(400).json({ error: 'messageId required' });
    const cached = messageStore.get(messageId);
    const key = cached?.key || req?.body?.key;
    if (!key?.remoteJid) return res.status(404).json({ error: 'message not found' });
    try {
      await sock.sendMessage(key.remoteJid, { react: { text: emoji, key } });
      return res.json({ success: true });
    } catch (err) {
      console.warn('[bridge] failed to send reaction:', err.message);
      return res.status(500).json({ error: 'Failed to send reaction' });
    }
  };
}

function makeRes() {
  const r = { statusCode: 200, body: null };
  r.status = (code) => { r.statusCode = code; return r; };
  r.json = (obj) => { r.body = obj; return r; };
  return r;
}

// -- reacts to the cached message key -------------------------------------
{
  const store = createBoundedMessageStore(4);
  const key = { id: 'm1', remoteJid: '15551234567@s.whatsapp.net' };
  store.remember({ key, message: { conversation: 'hi' } });
  const calls = [];
  const sock = { sendMessage: async (jid, payload) => { calls.push({ jid, payload }); } };
  const handler = makeHandler({ sock, connectionState: 'connected', messageStore: store });
  const res = makeRes();
  await handler({ body: { messageId: 'm1', emoji: '⏳' } }, res);
  assert.equal(res.statusCode, 200);
  assert.deepEqual(res.body, { success: true });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].jid, '15551234567@s.whatsapp.net');
  assert.deepEqual(calls[0].payload, { react: { text: '⏳', key } });
  console.log('  ✓ reacts to the cached message key');
}

// -- 404 when the id is unknown -------------------------------------------
{
  const store = createBoundedMessageStore(4);
  const sock = { sendMessage: async () => {} };
  const handler = makeHandler({ sock, connectionState: 'connected', messageStore: store });
  const res = makeRes();
  await handler({ body: { messageId: 'nope', emoji: '⏳' } }, res);
  assert.equal(res.statusCode, 404);
  assert.deepEqual(res.body, { error: 'message not found' });
  console.log('  ✓ 404 when the id is unknown');
}

// -- 503 when not connected -----------------------------------------------
{
  const store = createBoundedMessageStore(4);
  const sock = { sendMessage: async () => {} };
  const handler = makeHandler({ sock, connectionState: 'disconnected', messageStore: store });
  const res = makeRes();
  await handler({ body: { messageId: 'm1', emoji: '⏳' } }, res);
  assert.equal(res.statusCode, 503);
  assert.deepEqual(res.body, { error: 'Not connected' });
  console.log('  ✓ 503 when not connected');
}

console.log('\n✅ All bridge react tests passed.');