import { useState } from "react";
import { Navigate } from "react-router-dom";
import { KeyRound, ShieldCheck, Wallet } from "lucide-react";
import { ROLE_HOME, useAuth } from "../lib/auth";
import { addBesuNetwork, describeMetaMaskError, hasMetaMask } from "../lib/metamask";

const STEPS = [
  "MetaMask vous demande quel compte utiliser.",
  "Le portail reçoit un message unique (défi) à signer.",
  "Vous signez dans MetaMask : c'est gratuit et n'autorise aucune transaction.",
  "Votre rôle est déduit de votre adresse enregistrée dans le consortium.",
];

export default function Login() {
  const { session, login } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  if (session) return <Navigate to={ROLE_HOME[session.role]} replace />;

  const connect = async () => {
    setBusy(true);
    setError(null);
    try {
      await login();
    } catch (e) {
      setError(describeMetaMaskError(e));
    } finally {
      setBusy(false);
    }
  };

  const addNetwork = async () => {
    setError(null);
    try {
      await addBesuNetwork();
      setInfo("Réseau DriftLedger (Besu, chainId 1337) ajouté à MetaMask.");
    } catch (e) {
      setError(describeMetaMaskError(e));
    }
  };

  const metamask = hasMetaMask();

  return (
    <div className="flex min-h-full items-center justify-center bg-gradient-to-br from-slate-50 to-brand-50 px-4">
      <div className="w-full max-w-md">
        <div className="mb-6 flex items-center justify-center gap-2">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-600 text-white">
            <ShieldCheck size={22} />
          </div>
          <div>
            <div className="text-lg font-semibold text-ink">DriftLedger</div>
            <div className="text-xs text-slate-500">Apprentissage fédéré traçable</div>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-7 shadow-sm">
          <h1 className="text-xl font-semibold text-ink">Connexion au portail</h1>
          <p className="mt-1 text-sm text-slate-500">
            Identifiez-vous avec le compte Ethereum de votre organisation.
          </p>

          {metamask ? (
            <button
              onClick={connect}
              disabled={busy}
              className="mt-6 flex w-full items-center justify-center gap-2 rounded-xl bg-brand-600 px-4 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-brand-700 disabled:opacity-60"
            >
              <Wallet size={18} />
              {busy ? "Signature en attente dans MetaMask…" : "Se connecter avec MetaMask"}
            </button>
          ) : (
            <div className="mt-6 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
              MetaMask n'est pas détecté dans ce navigateur.{" "}
              <a className="font-medium underline" href="https://metamask.io/download/" target="_blank" rel="noreferrer">
                Installer MetaMask
              </a>
              , puis importez la clé de votre organisation.
            </div>
          )}

          {error && (
            <div className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">
              {error}
            </div>
          )}
          {info && (
            <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
              {info}
            </div>
          )}

          <ol className="mt-6 space-y-2">
            {STEPS.map((s, i) => (
              <li key={s} className="flex gap-3 text-sm text-slate-600">
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-100 text-xs font-semibold text-slate-500">
                  {i + 1}
                </span>
                {s}
              </li>
            ))}
          </ol>

          <div className="mt-6 flex items-start gap-2 rounded-lg bg-slate-50 p-3 text-xs text-slate-500">
            <KeyRound size={14} className="mt-0.5 shrink-0" />
            Votre clé privée reste dans MetaMask : le portail ne reçoit que la signature.
          </div>

          {metamask && (
            <button onClick={addNetwork} className="mt-4 text-xs font-medium text-brand-700 hover:underline">
              Ajouter le réseau DriftLedger (Besu) à MetaMask
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
