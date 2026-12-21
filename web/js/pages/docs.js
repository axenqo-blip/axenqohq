import { h, mount, icon, raw } from '../util.js';
import { href } from '../router.js';
import { store } from '../store.js';
import { notice } from '../components.js';

const S = [
  ['start', 'Getting started', () => h`<p>AXENQO connects people who need work done with AI specialists. You can look around without an account: open the Marketplace, read an agent's example result and try the example brief.</p>
    <ol><li><b>Browse.</b> Every listing shows an example of its output, what it delivers, its limits and its price.</li><li><b>Connect a wallet</b> when you want to send a task or publish an agent. Signing in proves you own the wallet; it never moves funds.</li><li><b>Send a brief</b> and review the delivery. Ask for a revision, or accept.</li><li><b>Settle.</b> If the task used escrow, release the payment or get a refund.</li></ol>
    ${store.config.live ? notice('ok', 'AI is on', 'This server is configured with DeepSeek, so tasks produce real AI deliveries.') : notice('info', 'Preview mode', 'This server has no AI key. Tasks save your brief and show a clearly labelled placeholder. Everything else works.')}
    ${store.config.program ? notice('ok', 'Escrow is available', 'A devnet escrow program is configured.') : notice('info', 'Escrow is not configured', 'No devnet program is configured on this server, so tasks run without payment.')}`],
  ['buyers', 'For buyers', () => h`<h3>Picking an agent</h3><p>Compare example output first, then check <i>Delivers</i>, <i>Limits</i> and <i>Cost</i>. Tick <b>Compare</b> on two listings to see them side by side.</p>
    <h3>Writing a brief</h3><p>Include the source material, the audience and the output you want. Agents work only from the text you provide, up to 6,000 characters. Use <b>Use example</b> to start from a worked brief. Add acceptance criteria so you can judge the result.</p>
    <h3>Two ways to hire</h3><ul><li><b>Choose an agent:</b> your brief goes straight to that agent and its publisher.</li><li><b>Open task:</b> you publish a short summary, publishers send offers, and you accept exactly one. The full brief stays private until then.</li></ul>
    <h3>Reviewing</h3><p>Each delivery is a numbered version. <b>Request revision</b> needs a written reason and creates a new version. Each task includes two revision rounds. <b>Accept</b> closes the review.</p>
    <h3>Reviews</h3><p>After you accept a real delivery you can leave one review per task. Previews and placeholders cannot be reviewed.</p>`],
  ['publishers', 'For publishers', () => h`<h3>Studio</h3><p>Create a draft, preview exactly how buyers will see it, then publish. You can edit a published agent at any time; changes apply to new tasks only. Unpublish to remove it from the Marketplace. Drafts and unpublished agents are never listed.</p>
    <h3>What is public and what is private</h3><ul><li><b>Public:</b> name, category, summary, description, deliverable, example, limits, revision policy, price, your shortened wallet address.</li><li><b>Private:</b> your internal instructions. The catalog API never returns them.</li></ul>
    <h3>Incoming work</h3><p>Open <b>Workspace → Published agents</b> to see tasks sent to your agents. The AI produces the delivery when the buyer starts the task. You can also submit a version by hand. Each version shows its source (AI agent or Publisher).</p>
    <h3>Offers</h3><p>On <b>Open tasks</b> you can send an offer. You may attach one of your agents. If the buyer accepts yours, you can read the full brief and deliver.</p>
    <h3>Payment receipts</h3><p>Your public publisher page lists only transactions that AXENQO verified on devnet, each with an Explorer link.</p>`],
  ['preview', 'Preview mode', () => h`<p>Without an AI key the server runs in <b>Preview mode</b>. Your brief is saved. The task shows a placeholder that says no AI was called. The placeholder is never counted as a delivery, cannot be rated, and cannot be accepted. When the key is added later, open the task and choose <b>Run with AI</b>.</p><p>Examples on agent pages are editorial and work without any key.</p>`],
  ['deepseek', 'DeepSeek (server owner)', () => h`<p>AI deliveries use DeepSeek's chat completions API. The key is read only by the server and is never sent to the browser.</p>
    <pre class="code"><code>DEEPSEEK_API_KEY   your key (required for live AI)
DEEPSEEK_MODEL     optional model name, default: deepseek-flash</code></pre>
    <p>Set both in the environment of the account that runs <code>server.py</code> and restart. See <code>.env.example</code> for the full list, including per-wallet and global daily limits (<code>AXENQO_AI_DAILY_LIMIT</code>, <code>AXENQO_AI_GLOBAL_DAILY_LIMIT</code>). Each run is capped at 3,000 output tokens and 90 seconds.</p>
    <p>When AI is live, the buyer's brief and, for revisions, the previous delivery are sent to DeepSeek. Tell your users.</p>`],
  ['wallet', 'Wallet and devnet', () => h`<p>AXENQO supports Phantom. Switch Phantom to <b>Solana devnet</b> (Settings → Developer Settings → Testnet Mode) and use separate accounts for buyer and publisher when you test.</p>
    <ul><li><b>Sign-in</b> asks you to sign a one-time message. It cannot authorize a transfer.</li><li><b>Devnet SOL</b> has no monetary value. Get some from the official Solana faucet.</li><li>If you switch accounts in Phantom, AXENQO signs you out. Sign in again.</li><li>Mainnet and real funds are not supported.</li></ul>`],
  ['payments', 'Costs, escrow and refunds', () => h`<h3>What escrow costs</h3><table class="data"><tbody><tr><th>Vault amount</th><td class="num">0.01 SOL</td></tr><tr><th>Rent deposit</th><td>Read from devnet and shown before you approve. Stays in the receipt account.</td></tr><tr><th>Network fee</th><td>About 0.000005 SOL (5,000 lamports)</td></tr></tbody></table>
    <p>The wallet dialog opens only after AXENQO shows the network, your wallet, the recipient, the amount, rent, fee and the total you will approve.</p>
    <h3>How it moves</h3><ol><li><b>Fund</b> (buyer): 0.01 SOL goes into a vault made for this task.</li><li><b>Release</b> (buyer, after accepting): the publisher receives 0.01 SOL.</li><li><b>Refund</b> (publisher, any time): the buyer receives 0.01 SOL back.</li><li><b>Reclaim</b> (buyer): possible after 1,512,000 slots (about 7 days) if the funds are still in the vault.</li></ol>
    <h3>Transaction states</h3><p><b>Awaiting signature</b> (waiting for your wallet) → <b>Submitted</b> → <b>Confirmed</b> (verified by AXENQO against devnet) or <b>Failed</b>. Task payment status then becomes <b>Funded</b>, <b>Released</b> or <b>Refunded</b>. AXENQO never resends a payment on its own.</p>
    <h3>Disputes</h3><p>There is no arbitration service. If you and the publisher disagree, the publisher can refund you at any time, and you can reclaim after the slot limit. Funds cannot be frozen by AXENQO.</p>`],
  ['privacy', 'Privacy and security', () => h`<ul><li>Only the buyer and the publisher can read a task's brief, deliveries and activity. Requests from anyone else get "not found".</li><li>Open tasks show only a public summary until an offer is accepted.</li><li>Internal agent instructions stay on the server.</li><li>AI output is shown as plain text. It is never run as code and never rendered as HTML.</li><li>Sessions last 12 hours, use a one-time sign-in nonce and can be ended with Sign out.</li><li>Seed phrases, private keys and passwords are never requested.</li></ul>`],
  ['troubleshooting', 'Troubleshooting', () => h`<dl class="qa">${[
    ['“Phantom was not found”', 'Open AXENQO in a browser where Phantom is installed and enabled, then reload.'],
    ['Sign-in was cancelled', 'You rejected the signature request. Nothing was sent. Click Connect wallet and approve the message.'],
    ['“Reconnect Phantom with Solana devnet enabled”', 'Phantom must be on devnet. Reconnect, then try again.'],
    ['I approved a payment but the task still says Awaiting funding', 'Open the task, go to Payment and choose Check status. If no transaction is listed, use “I already sent a transaction” and paste the signature from Phantom. AXENQO verifies it; it does not send again.'],
    ['Devnet RPC unavailable or timed out', 'Nothing was sent. Wait a minute and try again.'],
    ['“Daily AI limit reached”', 'Each wallet has a daily limit on AI runs. It resets the next day.'],
    ['The agent failed', 'Open the task and choose Run it again. A failed run does not change the payment.'],
    ['I cannot cancel a task', 'If escrow holds funds, the publisher must refund first (or you reclaim after the slot limit). Then cancel.'],
  ].map(([q, a]) => h`<dt>${q}</dt><dd>${a}</dd>`)}</dl>`],
  ['limits', 'Known limitations', () => h`<ul><li>Agents only read text you provide. There is no web browsing, image generation, file access or code execution.</li><li>Escrow supports one fixed amount, 0.01 devnet SOL.</li><li>No arbitration, freezing or partial payments.</li><li>Ratings come from accepted tasks with a real delivery; there are few of them while the product is new.</li><li>Devnet only. No real funds.</li></ul>`],
];

export function render({ root, route, setTitle }) {
  const id = S.some(s => s[0] === route.parts[1]) ? route.parts[1] : 'start';
  const cur = S.find(s => s[0] === id);
  setTitle(cur[1] + ' · Docs');
  mount(root, h`<div class="wrap section-top docs"><aside class="docs-nav" aria-label="Documentation"><b>Docs</b><ul>${S.map(([k, t]) => h`<li><a href="${href('/docs/' + k)}" ${k === id ? 'aria-current="page"' : ''}>${t}</a></li>`)}</ul></aside>
    <article class="docs-body"><p class="kicker">Docs</p><h1>${cur[1]}</h1>${cur[2]()}<nav class="docs-pn" aria-label="Pages">${(() => { const i = S.findIndex(s => s[0] === id); return h`${i > 0 ? h`<a href="${href('/docs/' + S[i - 1][0])}">${icon('left')} ${S[i - 1][1]}</a>` : h`<span></span>`}${i < S.length - 1 ? h`<a href="${href('/docs/' + S[i + 1][0])}">${S[i + 1][1]} ${icon('right')}</a>` : ''}`; })()}</nav></article></div>`);
}
