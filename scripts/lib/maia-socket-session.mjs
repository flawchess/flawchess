/**
 * maia-socket-session.mjs: a Maia session answered by `maia_gpu_server.py` over a Unix socket, with the same
 * `run(feeds)` contract as the wasm session in `node-engine-providers.mjs`. For calibration runs only.
 * The wire format is described in the server's docstring.
 */
import net from 'node:net';

const TOKEN_FLOATS = 64 * 12;
const REQUEST_FLOATS = TOKEN_FLOATS + 2;
const POLICY_FLOATS = 4352;
const VALUE_FLOATS = 3;
const REPLY_BYTES = 4 + 4 * (POLICY_FLOATS + VALUE_FLOATS);

/** `onDeath` is called once when the server goes away: an unanswered policy call must end the run, not weaken a bot. */
export async function connectMaiaSocket(socketPath, onDeath) {
  const socket = net.createConnection(socketPath);
  await new Promise((resolve, reject) => {
    socket.once('connect', resolve);
    socket.once('error', reject);
  });
  const pending = new Map();
  let nextId = 0;
  let received = Buffer.alloc(0);

  const settleReply = (reply) => {
    const id = reply.readUInt32LE(0);
    const resolve = pending.get(id);
    pending.delete(id);
    if (pending.size === 0) socket.unref();
    // Copied so that the floats are aligned and own their memory.
    const floats = new Float32Array(new Uint8Array(reply.subarray(4)).buffer);
    resolve?.({
      logits_move: { data: floats.slice(0, POLICY_FLOATS), dispose() {} },
      logits_value: { data: floats.slice(POLICY_FLOATS), dispose() {} },
    });
  };
  socket.on('data', (chunk) => {
    received = received.length === 0 ? chunk : Buffer.concat([received, chunk]);
    while (received.length >= REPLY_BYTES) {
      settleReply(received.subarray(0, REPLY_BYTES));
      received = received.subarray(REPLY_BYTES);
    }
  });
  let isDead = false;
  const die = (cause) => {
    if (isDead) return;
    isDead = true;
    onDeath(cause);
  };
  socket.on('error', die);
  socket.on('close', () => die(new Error('Maia server closed the connection')));
  socket.unref(); // an idle connection must not keep a finished script alive

  return {
    run(feeds) {
      return new Promise((resolve) => {
        const id = nextId++;
        const floats = new Float32Array(REQUEST_FLOATS);
        floats.set(feeds.tokens.data);
        floats[TOKEN_FLOATS] = feeds.elo_self.data[0];
        floats[TOKEN_FLOATS + 1] = feeds.elo_oppo.data[0];
        const request = Buffer.alloc(4 + floats.byteLength);
        request.writeUInt32LE(id, 0);
        Buffer.from(floats.buffer).copy(request, 4);
        pending.set(id, resolve);
        socket.ref();
        socket.write(request);
      });
    },
  };
}
