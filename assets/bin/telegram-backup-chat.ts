import { spawn, execFileSync } from 'node:child_process';
import { constants, lstatSync, openSync, closeSync, readFileSync, fstatSync, existsSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { Database } from 'bun:sqlite';


function telegramApiBase(): string {
  const home = process.env.HOME || homedir()
  const helper = join(home, 'bin/telegram-api')
  if (existsSync(helper)) return execFileSync('python3', [helper, 'base'], { encoding: 'utf8', timeout: 5000, stdio: ['ignore', 'pipe', 'pipe'] }).trim()
  let configured = process.env.TELEGRAM_API_BASE || ''
  if (!configured) {
    try { configured = /^(?:export\s+)?TELEGRAM_API_BASE\s*=(.*)$/m.exec(readFileSync(join(process.env.TELEGRAM_STATE_DIR || join(home, '.claude/channels/telegram'), '.env'), 'utf8'))?.[1]?.trim() || '' } catch {}
  }
  if (configured && configured !== 'https://api.telegram.org') throw new Error('Telegram local API helper unavailable; no cloud fallback')
  return 'https://api.telegram.org'
}

// The owner's notice language (OWNER_NOTICE_LOCALE) from the kit's one catalog, next to this file;
// Ukrainian when the profile sets none or anything fails (owner, 02.11.2026: one agent fully in Russian).
const catalog = join(dirname(fileURLToPath(import.meta.url)), 'agent_notice_locale.py');
function localized(home: string, key: string, ukrainian: string, values: Record<string, string> = {}): string {
  let text = ukrainian;
  try {
    text = execFileSync('python3', [catalog, home, key, ukrainian], { encoding: 'utf8', timeout: 5000, stdio: ['ignore', 'pipe', 'ignore'] }) || ukrainian;
  } catch { /* The Ukrainian copy stays. */ }
  return text.replace(/\{(\w+)\}/g, (whole, name: string) => Object.hasOwn(values, name) ? values[name]! : whole);
}

type Message = { message_id: number; text?: string; caption?: string; from?: { id: number }; chat: { id: number; type: string } };
type Owner = { home: string; ownerChatId: string; botToken: string };
type Options = Owner & { message: Message; text?: string; quoted?: boolean };
type Result = { ok: boolean; error?: string; text?: string; recoveryKey?: boolean; enable?: boolean; githubLogin?: boolean; nonce?: string; closed?: boolean; failureNotified?: boolean };
type Login = {
  phase: 'pending' | 'accepted' | 'retrying' | 'unconfirmed' | 'closed' | 'complete' | 'cancelled' | 'failed';
  receipt: Promise<void>; signal: () => void; closing?: Promise<void>; reportedPending?: boolean; error?: string;
};
// A GitHub token is a word of its own: «highs_and_lows.csv» or «laughs_count» is not one.
export const githubSecret = /(?<![A-Za-z0-9_])(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]{20,}/u;
// Owner, 13.11.2026: «Агент должен понимать по контексту смысл и сам вызывать эту команду. Что это за поиск по
// ключевым словам… Это агент или терминал». No phrase list decides the setup any more: the agent understands the
// owner in any words and calls the backup_setup tool with one of these steps. Only a pasted GitHub token is taken
// away before the model, because a secret must never reach it.
export const backupActions = ['connect', 'reconnect', 'connect-manually', 'repository', 'key-saved', 'run', 'cancel', 'status'] as const;

// The same check as currentOwnerPrivateRequest in modules/telegram-corporate/chat-policy.ts, kept here because the
// backup setup exists without the corporate module: deliveryId must be the owner's own open request in his private
// chat, in a turn that holds only his words (no forward, no other person).
export function ownerPrivateRequest(db: Database, ownerId: string, stamp: string | null, deliveryId: string): boolean {
  if (!stamp || !/^[1-9]\d{0,19}$/.test(ownerId) || !deliveryId) return false;
  try {
    const row = db.query(`SELECT r.chat_id, r.thread_id, r.request_payload, r.turn_id, t.turn_id AS current_turn FROM delivery_results r
      JOIN delivery_sessions s ON s.session_id=r.session_id AND s.stamp=r.stamp
      JOIN delivery_turns t ON t.turn_id=coalesce(r.response_turn_id,r.turn_id) AND t.session_id=r.session_id
      JOIN delivery_turn_messages m ON m.turn_id=r.turn_id AND m.delivery_id=r.delivery_id
      WHERE r.delivery_id=? AND r.stamp=? AND r.state IN ('pending','deferred') AND t.closed_at IS NULL`)
      .get(deliveryId, stamp) as { chat_id: string; thread_id: string | null; request_payload: string; turn_id: number; current_turn: number } | null;
    if (!row || row.chat_id !== ownerId || row.thread_id != null) return false;
    const turns = db.query(`SELECT r.request_payload FROM delivery_turn_messages m
      LEFT JOIN delivery_results r ON r.delivery_id=m.delivery_id WHERE m.turn_id IN (?,?)`)
      .all(row.turn_id, row.current_turn) as Array<{ request_payload: string | null }>;
    const own = (payload: string | null) => {
      const meta = JSON.parse(payload ?? 'null')?.params?.meta;
      return meta?.user_id === ownerId && meta.forward_from == null && meta.sender_chat_id == null
        && meta.kind !== 'confirm_press';
    };
    if (!turns.length || !turns.every(turn => own(turn.request_payload))) return false;
    const meta = JSON.parse(row.request_payload)?.params?.meta;
    // His press of the confirm button is a request, not his words (chat-policy.ts).
    if (!meta || meta.user_id !== ownerId || meta.chat_id !== ownerId || meta.delivery_id !== deliveryId
      || meta.forward_from != null || meta.sender_chat_id != null || meta.thread_id != null
      || meta.kind === 'confirm_press') return false;
    const messageId = Number(meta.message_id);
    return Number.isSafeInteger(messageId) && messageId > 0;
  } catch { return false; }
}

function privateRead(path: string): Buffer {
  for (let parent = dirname(path);; parent = dirname(parent)) {
    if (lstatSync(parent).isSymbolicLink()) throw new Error('private-path-unsafe');
    if (dirname(parent) === parent) break;
  }
  const fd = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW);
  try {
    const st = fstatSync(fd);
    if (!st.isFile() || st.nlink !== 1 || (st.mode & 0o077) || st.uid !== process.getuid?.() || st.size > 131072) throw new Error('private-file-unsafe');
    return readFileSync(fd);
  } finally { closeSync(fd); }
}

function run(home: string, name: string, args: string[], value?: unknown, timeout = 180_000, progress?: (value: Result) => void): Promise<Result> {
  return new Promise((resolve) => {
    // No shell, credential argv, credential environment, or raw child diagnostics.
    const child = spawn('python3', [join(home, 'bin', name), '--home', home, ...args], {
      cwd: home, env: { HOME: home, PATH: '/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin', LANG: 'C.UTF-8', PYTHONNOUSERSITE: '1' },
      stdio: ['pipe', 'pipe', 'ignore'],
    });
    let output = '', final: Result | undefined, ended = false;
    const finish = (value: Result) => { if (!ended) { ended = true; clearTimeout(timer); resolve(value); } };
    const timer = setTimeout(() => { child.kill('SIGTERM'); finish({ ok: false, error: 'setup-timeout' }); }, timeout);
    child.stdin.on('error', () => {});
    child.stdout.on('data', data => {
      output += data.toString();
      if (output.length > 131072) { child.kill(); finish({ ok: false }); return; }
      let newline: number;
      while ((newline = output.indexOf('\n')) >= 0) {
        const line = output.slice(0, newline); output = output.slice(newline + 1);
        try {
          const event = JSON.parse(line);
          if (event.progress === true) progress?.(event);
          else final = event;
        } catch { /* Raw subprocess output is never forwarded. */ }
      }
    });
    child.on('error', () => finish({ ok: false, error: 'helper-unavailable' }));
    child.on('close', () => { try { finish(final ?? JSON.parse(output)); } catch { finish({ ok: false }); } });
    child.stdin.end(value === undefined ? undefined : JSON.stringify(value));
  });
}

async function api(token: string, method: string, body: object | FormData): Promise<any> {
  const response = await fetch(telegramApiBase() + '/bot' + token + '/' + method, {
    method: 'POST', signal: AbortSignal.timeout(20_000),
    ...(body instanceof FormData ? { body } : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  });
  const result = await response.json() as { ok?: boolean; result?: unknown };
  if (!response.ok || result.ok !== true) throw new Error('telegram-unconfirmed');
  return result.result;
}

export function createBackupChat(deps = { run, api, privateRead }, { receiptMs = 1500, retryMs = 2000 } = {}) {
  const queues = new Map<string, Promise<void>>();
  const running = new Set<string>();
  // Only the receipt state lives here. The owner-only progress text never becomes a tool result.
  const logins = new Map<string, Login>();
  const undeliveredUntil = new Map<string, number>();
  const seen = new Set<string>();
  const words = (o: Owner) => ({
    say: (text: string) => deps.api(o.botToken, 'sendMessage', { chat_id: Number(o.ownerChatId), text }),
    tr: (key: string, ukrainian: string, values?: Record<string, string>) => localized(o.home, key, ukrainian, values),
  });
  // One owner's steps run one at a time, in order; a helper call never blocks the Telegram poller.
  function enqueue<T>(key: string, work: () => Promise<T>): Promise<T> {
    const task = (queues.get(key) ?? Promise.resolve()).then(work);
    const settled = task.then(() => {}, () => {});
    queues.set(key, settled);
    void settled.finally(() => { if (queues.get(key) === settled) queues.delete(key); });
    return task;
  }
  function reason(o: Owner, error?: string): string {
    const { tr } = words(o);
    return error === 'github-login-expired' ? tr('backup.chat_login_expired', 'Час для входу в GitHub минув.')
      : error === 'github-cli-missing' ? tr('backup.chat_cli_missing', 'На сервері ще немає GitHub CLI. Потрібне оновлення встановлення.')
      : error?.startsWith('github-login') ? tr('backup.chat_login_unfinished', 'Вхід у GitHub не завершено.')
      : error === 'github-repository-public' ? tr('backup.chat_public', 'Репозиторій публічний. Обери Private у GitHub.')
      : error === 'busy' ? tr('backup.chat_busy', 'Зараз виконується бекап. Спробуй після його завершення.')
      : error === 'repository-invalid' ? tr('backup.chat_repository_needed', 'Потрібне посилання на приватний репозиторій GitHub з README, наприклад https://github.com/логін/my-agent-backup.')
      : tr('backup.chat_setup_failed', 'Не вдалося завершити налаштування. Перевір адресу приватного репозиторію та права й строк дії токена.');
  }
  function loginReceipt(o: Owner, login: Pick<Login, 'phase' | 'error'>): Result {
    const { tr } = words(o);
    switch (login.phase) {
      case 'accepted': return { ok: true, text: tr('backup.chat_code_accepted', 'Telegram прийняв окреме повідомлення з кодом для цього чату. Відкрий його й підтвердь вхід на сторінці GitHub. Новий код не потрібен.') };
      case 'pending': return { ok: true, text: tr('backup.chat_code_pending', 'Вхід у GitHub уже розпочато. Чекаю підтвердження від Telegram про надсилання коду. Повторно запускати вхід не потрібно.') };
      case 'retrying': return { ok: true, text: tr('backup.chat_login_retry', 'Telegram поки не підтвердив надсилання коду. Повторюю надсилання того самого повідомлення. Новий вхід не потрібен.') };
      case 'closed': return { ok: true, text: tr('backup.chat_code_closed', 'Telegram не підтвердив надсилання коду. Цю спробу входу в GitHub закрито. Можна розпочати нову.') };
      case 'unconfirmed': return { ok: true, text: tr('backup.chat_code_unconfirmed', 'Telegram не підтвердив надсилання коду. Завершення цієї спроби входу в GitHub ще не підтверджено. Не запускай другу спробу.') };
      case 'complete': return { ok: true, text: tr('backup.chat_login_complete', 'GitHub підключено. Код більше не потрібен. Готовність резервної копії перевіримо окремо.') };
      case 'cancelled': return { ok: true, text: tr('backup.chat_login_cancelled', 'Цю спробу входу в GitHub скасовано.') };
      case 'failed': return { ok: false, error: 'github-login-failed', text: reason(o, login.error) };
    }
  }

  function startLogin(o: Owner, nonce: string): Login {
    const key = o.home + ':' + o.ownerChatId, { say } = words(o);
    let signal!: () => void;
    const receipt = new Promise<void>(resolve => { signal = resolve; });
    const login: Login = { phase: 'pending', receipt, signal };
    logins.set(key, login);
    // Pause callbacks while a cancel or replacement is being decided. A rejected change keeps the same attempt.
    const current = async () => {
      while (login.closing) await login.closing;
      return logins.get(key) === login;
    };
    let sending = false, finished = false;
    const code = async (text: string) => {
      for (let attempt = 0; attempt < 3; attempt++) {
        if (!await current() || finished) return;
        try {
          const message = await say(text);
          if (!await current() || finished) return;
          if (Number.isSafeInteger(message?.message_id) && message.message_id > 0
            && (message.chat == null || String(message.chat.id) === o.ownerChatId)) {
            login.phase = 'accepted';
            signal();
            return;
          }
        } catch { /* No receipt. A network error alone does not establish non-delivery. */ }
        if (!await current() || finished) return;
        if (attempt < 2) {
          login.phase = 'retrying';
          await new Promise(resolve => setTimeout(resolve, retryMs));
        }
      }
      login.phase = 'unconfirmed';
      for (let attempt = 0; attempt < 3; attempt++) {
        if (!await current() || finished) return;
        const ended: Result = await deps.run(o.home, 'agent-backup-chat', [], { owner: o.ownerChatId, operation: 'login-ended', nonce })
          .catch(() => ({ ok: false }));
        if (!await current() || finished) return;
        if (ended.ok) {
          // An already replaced nonce may be the successful login whose final response is still on the way.
          if (ended.closed === true) {
            login.phase = 'closed';
            logins.delete(key);
            undeliveredUntil.set(key, Date.now() + 600_000);
            // The initial tool response may already have said the program is still trying.
            if (login.reportedPending) void say(loginReceipt(o, login).text!).catch(() => {});
          }
          signal();
          return;
        }
        signal();
        if (attempt < 2) await new Promise(resolve => setTimeout(resolve, 1000));
      }
    };
    void deps.run(o.home, 'agent-backup-github-login', [], { owner: o.ownerChatId, nonce }, 660_000,
      event => {
        if (event.text && !sending && !finished) {
          sending = true;
          void code(event.text);
        }
      },
    ).catch((): Result => ({ ok: false, error: 'github-login-failed' })).then(async result => {
      finished = true;
      if (!await current()) return;
      login.phase = result.ok ? 'complete' : result.error === 'setup-cancelled' ? 'cancelled' : 'failed';
      login.error = result.error;
      signal();
      if (login.phase === 'failed') {
        await deps.run(o.home, 'agent-backup-chat', [], { owner: o.ownerChatId, operation: 'login-ended', nonce });
      }
      if (await current()) await later(o, result, current);
    }).catch(() => {}).finally(() => { if (logins.get(key) === login) logins.delete(key); });
    return login;
  }

  // The key file goes directly to the owner, never through the model.
  async function follow(o: Owner, result: Result, current = async () => true): Promise<void> {
    const key = o.home + ':' + o.ownerChatId, { say, tr } = words(o);
    if (!await current()) return;
    if (result.githubLogin) {
      if (!logins.has(key) && result.nonce) startLogin(o, result.nonce);
      return;
    }
    if (result.recoveryKey) {
      const bytes = deps.privateRead(join(o.home, '.local/state/agent-full-backup/recovery-key.txt'));
      const form = new FormData(); form.set('chat_id', o.ownerChatId);
      form.set('document', new Blob([new Uint8Array(bytes)]), 'agent-recovery-key.txt');
      await deps.api(o.botToken, 'sendDocument', form);
      if (!await current()) return;
      await deps.run(o.home, 'agent-backup-chat', [], { owner: o.ownerChatId, operation: 'key-delivered' });
    }
    if (result.enable && await current()) {
      running.add(key);
      // This script installs the existing schedule and verifies the first upload.
      void deps.run(o.home, 'agent-backup-chat', [], { owner: o.ownerChatId, operation: 'wait-context' }).then(ready =>
        ready.ok ? deps.run(o.home, 'agent-full-backup', ['enable'], undefined, 24 * 3600_000) : ready,
      ).then(async completed => {
        const finished = await deps.run(o.home, 'agent-backup-chat', [], { owner: o.ownerChatId, operation: 'finished' });
        if (!completed.ok) {
          if (completed.failureNotified === true) return;
          // A retry can fall within the daily notification cooldown. Only render known causes.
          switch (completed.error) {
            case 'sanitizer-rejected-source':
              return say(tr('backup.progress_rejected', 'Не вдалося безпечно підготувати файл для бекапу. Завантаження не почалося. Повторний вхід у GitHub не потрібен.'));
            case 'sanitizer-timeout':
              return say(tr('backup.progress_timeout', 'Час на перевірку файлу вичерпано. Ця копія не завантажена. Повторний вхід у GitHub не потрібен.'));
            case 'snapshot-coverage-incomplete':
              return say(tr('backup.progress_coverage', 'Через неповне охоплення файлів копію не завантажено. Причину зазначено у звіті перевірки.'));
          }
        }
        await say(completed.ok && finished.ok
          ? tr('backup.chat_done', 'Готово: першу копію завантажено й перевірено. Далі автобекап працює раз на добу о 22:00 за часом Лісабона й зберігає 14 останніх копій у приватному репозиторії. Ключі доступу до сервісів не входять у копію.')
          : tr('backup.chat_unconfirmed', 'Першу копію не підтверджено. Налаштування збережено. Попроси мене перевірити бекап — подивлюся, що з ним.'));
      }).catch(() => {}).finally(() => running.delete(key));
    }
  }
  // A result with no agent turn to carry it (the GitHub sign-in ended, a pasted token was used): its words go to the owner.
  async function later(o: Owner, result: Result, current = async () => true): Promise<void> {
    const { say, tr } = words(o);
    if (result.error === 'setup-cancelled') return;
    if (!result.ok) { await say(tr('backup.chat_continue', '{reason} Щоб продовжити, просто скажи мені.', { reason: reason(o, result.error) })); return; }
    if (result.text) await say(result.text);
    await follow(o, result, current);
  }
  // A step the agent chose after understanding the owner. Its words come back for the agent to answer him with.
  async function act(o: Owner & { action: string; repository?: string }): Promise<Result> {
    const key = o.home + ':' + o.ownerChatId, { tr } = words(o);
    if (!/^[1-9]\d*$/.test(o.ownerChatId) || !(backupActions as readonly string[]).includes(o.action)) return { ok: false, error: 'invalid-request' };
    let started: Login | undefined;
    const step = await enqueue(key, async (): Promise<Result> => {
      if (o.action === 'status' && (undeliveredUntil.get(key) ?? 0) > Date.now()) return loginReceipt(o, { phase: 'closed' });
      undeliveredUntil.delete(key);
      if (running.has(key) && o.action === 'status') {
        return { ok: true, text: tr('backup.progress_running', 'Копія ще створюється. Завантаження поки не підтверджено.') };
      }
      if (running.has(key)) return { ok: true, text: tr('backup.chat_first_running', 'Перша копія ще створюється. Повідомлю результат після перевірки завантаження.') };
      const pending = logins.get(key);
      if (pending && ['connect', 'reconnect', 'status', 'run', 'key-saved'].includes(o.action)) return loginReceipt(o, pending);
      const closing = pending && ['cancel', 'connect-manually', 'repository'].includes(o.action);
      let resume: (() => void) | undefined;
      if (pending && closing) pending.closing = new Promise<void>(resolve => { resume = resolve; });
      let result: Result;
      try {
        result = await deps.run(o.home, 'agent-backup-chat', [], { owner: o.ownerChatId, operation: o.action, ...(o.repository === undefined ? {} : { repository: o.repository }) });
        if (!result.ok) return { ok: false, error: result.error, text: reason(o, result.error) };
        if (pending && closing) {
          logins.delete(key);
          pending.phase = 'cancelled';
          pending.signal();
        }
      } finally {
        if (pending && resume) {
          delete pending.closing;
          resume();
        }
      }
      if (o.action === 'status') return { ok: true, text: result.text };
      if (result.githubLogin) {
        if (pending && !closing) return loginReceipt(o, pending);
        if (!result.nonce) return { ok: false, error: 'github-login-failed', text: reason(o, 'github-login-failed') };
        started = startLogin(o, result.nonce);
        return { ok: true };
      }
      await follow(o, result);
      return { ok: true, text: result.text };
    }).catch(() => ({ ok: false, error: 'setup-failed', text: tr('backup.chat_unfinished', 'Налаштування не завершено.') }));
    if (!started) return step;
    // Do not hold the owner's queue while waiting for the first Telegram acknowledgement.
    const login = started;
    await new Promise<void>(resolve => {
      const timer = setTimeout(resolve, receiptMs);
      void login.receipt.then(() => { clearTimeout(timer); resolve(); });
    });
    const receipt = loginReceipt(o, login);
    login.reportedPending = ['pending', 'retrying', 'unconfirmed'].includes(login.phase);
    if (o.action !== 'reconnect' && ['accepted', 'pending', 'retrying'].includes(login.phase)) {
      receipt.text += ' ' + tr('backup.progress_signup', 'Якщо ще немає акаунта GitHub, зареєструйся на https://github.com/signup. Після входу я налаштую копії в приватному репозиторії.');
    }
    return receipt;
  }
  // Only a message that carries a GitHub token stops here: it is deleted before the model sees it.
  async function handle(o: Options): Promise<boolean> {
    // The receiver passes the words it gives the model: a Telegram 10.1+ rich message has no `text`.
    const m = o.message, text = o.text ?? m.text ?? m.caption ?? '';
    if (!githubSecret.test(text)) return false;
    const owner = /^[1-9]\d*$/.test(o.ownerChatId) && m.chat.type === 'private'
      && String(m.from?.id) === o.ownerChatId && String(m.chat.id) === o.ownerChatId;
    const { say, tr } = words(o);
    let deleted = false;
    try { await deps.api(o.botToken, 'deleteMessage', { chat_id: m.chat.id, message_id: m.message_id }); deleted = true; } catch { /* Fail closed: no token storage or model fallback. */ }
    // A forward or an edit is a quote, not the owner handing over his token: it is only taken away.
    if (!owner || !deleted || o.quoted) {
      if (m.chat.type === 'private' && !(owner && deleted)) await deps.api(o.botToken, 'sendMessage', { chat_id: m.chat.id, text: deleted
        ? tr('backup.chat_token_deleted', 'Повідомлення з токеном видалено. Налаштувати бекап може лише власник у своєму особистому чаті.')
        : tr('backup.chat_token_not_deleted', 'Не вдалося видалити повідомлення з токеном. Видали його та відклич токен у GitHub. Токен не передано моделі й не використано.') }).catch(() => {});
      return true;
    }
    const key = o.home + ':' + o.ownerChatId;
    const id = key + ':' + m.message_id;
    if (seen.has(id)) return true;
    seen.add(id);
    if (seen.size > 2048) seen.delete(seen.values().next().value!);
    // Claim the input immediately. Network/setup work must not block the Telegram poller.
    void enqueue(key, async () => {
      undeliveredUntil.delete(key);
      try {
        if (running.has(key)) { await say(tr('backup.chat_first_running', 'Перша копія ще створюється. Повідомлю результат після перевірки завантаження.')); return; }
        await later(o, await deps.run(o.home, 'agent-backup-chat', [], { owner: o.ownerChatId, text, deleted }));
      } catch {
        await say(tr('backup.chat_continue', '{reason} Щоб продовжити, просто скажи мені.', { reason: tr('backup.chat_unfinished', 'Налаштування не завершено.') })).catch(() => {});
      }
    });
    return true;
  }
  return { handle, act, idle: () => Promise.all([...queues.values()]) };
}

const chat = createBackupChat();
export const handleBackupMessage = chat.handle;
export const backupAction = chat.act;
