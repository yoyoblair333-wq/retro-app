// Everything that talks to GenLayer goes through here (genlayer-js 2.2.0).
import { createClient, createAccount, generatePrivateKey, chains } from "genlayer-js";

const KEY_STORE = "retro.burnerKey";
const SENT_STORE = "retro.sentTxs";
const MESSAGE_METHODS = new Set(["settle", "contest", "cancel_round"]); // these emit value transfers

export const NETWORKS = {
  studionet: { chain: chains.studionet, label: "studionet", explorer: "https://explorer-studio.genlayer.com/tx/" },
};

export class Chain {
  constructor(network = "studionet") {
    this.net = NETWORKS[network];
    this.mode = "read-only";
    this.address = null;
    this.client = createClient({ chain: this.net.chain });
  }

  // a throwaway key kept in this browser only; studionet GEN has no value
  useBurner() {
    let key = localStorage.getItem(KEY_STORE);
    if (!key) {
      key = generatePrivateKey();
      localStorage.setItem(KEY_STORE, key);
    }
    const account = createAccount(key);
    this.client = createClient({ chain: this.net.chain, account });
    this.account = account;
    this.address = account.address;
    this.mode = "browser key";
    return this.address;
  }

  forgetBurner() {
    localStorage.removeItem(KEY_STORE);
  }

  async useWallet() {
    if (!window.ethereum) throw new Error("No browser wallet found.");
    const [addr] = await window.ethereum.request({ method: "eth_requestAccounts" });
    this.client = createClient({ chain: this.net.chain, account: addr, provider: window.ethereum });
    try {
      await this.client.connect("studionet");
    } catch (e) {
      console.warn("wallet network switch:", e);
    }
    this.account = undefined;
    this.address = addr;
    this.mode = "browser wallet";
    return addr;
  }

  async faucet(amount = 10n ** 20n) {
    if (!this.address) throw new Error("Choose a key first.");
    return this.client.request({ method: "sim_fundAccount", params: [this.address, Number(amount)] });
  }

  async balance() {
    if (!this.address) return null;
    return this.client.getBalance({ address: this.address });
  }

  async read(address, functionName, args = []) {
    return this.client.readContract({ address, functionName, args }); // JSON-safe: big ints come back as strings
  }

  async write(address, functionName, args = [], value = 0n) {
    if (!this.address) throw new Error("Choose a key or connect a wallet first.");
    const base = { address, functionName, args, value };
    let fees;
    try {
      fees = MESSAGE_METHODS.has(functionName)
        ? await this.client.estimateTransactionFeesForWrite({ ...base, account: this.account })
        : await this.client.estimateTransactionFees();
    } catch (e) {
      console.warn("fee estimate failed, sending with defaults:", e);
    }
    const hash = await this.client.writeContract({ ...base, account: this.account, fees });
    rememberTx(address, functionName, args, hash);
    return hash;
  }

  async wait(hash) {
    return this.client.waitForTransactionReceipt({ hash, waitUntil: "decided", interval: 4000, retries: 150 });
  }

  async appeal(txId) {
    if (!this.address) throw new Error("Choose a key or connect a wallet first.");
    const value = await this.client.getAppealCharge({ txId });
    const hash = await this.client.appealTransaction({ account: this.account, txId, value });
    return { hash, value };
  }

  explorer(hash) {
    return this.net.explorer + hash;
  }
}

// hashes this browser sent, so a comparison can be appealed without pasting its hash
export function rememberTx(contract, method, args, hash) {
  const all = JSON.parse(localStorage.getItem(SENT_STORE) || "[]");
  all.push({ contract: contract.toLowerCase(), method, args: JSON.stringify(args, big), hash, at: Date.now() });
  localStorage.setItem(SENT_STORE, JSON.stringify(all.slice(-500)));
}

export function knownTx(contract, method, args) {
  const all = JSON.parse(localStorage.getItem(SENT_STORE) || "[]");
  const key = JSON.stringify(args, big);
  const hit = all.filter((t) => t.contract === contract.toLowerCase() && t.method === method && t.args === key).pop();
  return hit ? hit.hash : null;
}

function big(_k, v) {
  return typeof v === "bigint" ? v.toString() : v;
}
