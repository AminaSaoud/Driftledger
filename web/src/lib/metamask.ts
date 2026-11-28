// Connexion MetaMask : demande du compte, puis signature du défi (personal_sign).
// La clé privée reste dans MetaMask ; seule la signature est envoyée à l'API.

interface Eip1193Provider {
  isMetaMask?: boolean;
  request(args: { method: string; params?: unknown[] }): Promise<unknown>;
  on?(event: string, handler: (...args: unknown[]) => void): void;
  removeListener?(event: string, handler: (...args: unknown[]) => void): void;
}

declare global {
  interface Window {
    ethereum?: Eip1193Provider;
  }
}

export const BESU_CHAIN = {
  chainId: "0x539", // 1337
  chainName: "DriftLedger (Besu privé)",
  nativeCurrency: { name: "Ether", symbol: "ETH", decimals: 18 },
  rpcUrls: ["http://127.0.0.1:8545"],
};

export function hasMetaMask(): boolean {
  return typeof window !== "undefined" && !!window.ethereum;
}

export function provider(): Eip1193Provider {
  if (!window.ethereum) throw new Error("MetaMask n'est pas installé dans ce navigateur.");
  return window.ethereum;
}

export async function requestAccount(): Promise<string> {
  const accounts = (await provider().request({ method: "eth_requestAccounts" })) as string[];
  if (!accounts?.length) throw new Error("Aucun compte autorisé dans MetaMask.");
  return accounts[0];
}

function toHex(text: string): string {
  const bytes = new TextEncoder().encode(text);
  return "0x" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function signMessage(address: string, message: string): Promise<string> {
  return (await provider().request({
    method: "personal_sign",
    params: [toHex(message), address],
  })) as string;
}

// Facultatif : ajoute le réseau Besu à MetaMask (utile pour voir les comptes du
// consortium ; la connexion au portail n'en a pas besoin).
export async function addBesuNetwork(): Promise<void> {
  await provider().request({ method: "wallet_addEthereumChain", params: [BESU_CHAIN] });
}

export function onAccountsChanged(handler: (accounts: string[]) => void): () => void {
  const p = window.ethereum;
  if (!p?.on) return () => {};
  const h = (...args: unknown[]) => handler(args[0] as string[]);
  p.on("accountsChanged", h);
  return () => p.removeListener?.("accountsChanged", h);
}

export function describeMetaMaskError(e: unknown): string {
  const err = e as { code?: number; message?: string };
  if (err?.code === 4001) return "Signature refusée dans MetaMask.";
  if (err?.code === -32002) return "Une demande MetaMask est déjà en attente : ouvrez l'extension.";
  return err?.message ?? String(e);
}
