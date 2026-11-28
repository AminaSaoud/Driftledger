import { CircleCheck, CircleX, CloudOff, ShieldAlert } from "lucide-react";
import type { ChainStatus, VerifyResult } from "../lib/types";
import { useApi } from "../lib/data";
import { Hash } from "./ui";

/** Bandeau d'état de la blockchain pour le run affiché (et ce qu'on peut faire sans elle). */
export function ChainBanner() {
  const { data } = useApi<ChainStatus>("/chain/status");
  if (!data || data.available) return null;
  return (
    <div className="mb-6 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
      <CloudOff size={16} className="mt-0.5 shrink-0" />
      <div>
        <div className="font-medium">{data.recorded ? "Blockchain injoignable" : "Run sans blockchain"}</div>
        <div className="text-amber-800">
          {data.reason}
          {data.recorded && " Lancez le réseau : cd blockchain/besu ; docker compose up -d."}
          {!data.recorded && " Choisissez un run enregistré sur la chaîne (par exemple chain_batch_…)."}
        </div>
      </div>
    </div>
  );
}

export function useChainStatus() {
  return useApi<ChainStatus>("/chain/status").data;
}

/** Résultat d'une vérification : verdict + hash du fichier vs hash sur la chaîne. */
export function VerifyResultView({ r }: { r: VerifyResult }) {
  const tone = r.ok
    ? "border-emerald-200 bg-emerald-50 text-emerald-900"
    : "border-rose-200 bg-rose-50 text-rose-900";
  const Icon = r.ok ? CircleCheck : r.verdict === "invérifiable" ? ShieldAlert : CircleX;
  return (
    <div className={`rounded-lg border p-4 ${tone}`}>
      <div className="flex items-center gap-2 text-base font-semibold">
        <Icon size={18} />
        {r.verdict === "intègre" ? "Intègre" : r.verdict === "falsifié" ? "Falsifié" : "Invérifiable"}
        <span className="text-sm font-normal opacity-80">
          — {r.org == null ? "modèle global" : `modèle de l'organisation ${r.org}`}, round {r.round}
          {r.source && ` · source : ${r.source}`}
        </span>
      </div>
      {r.error && <p className="mt-1 text-sm">{r.error}</p>}
      {r.file_hash && (
        <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
          <dt className="opacity-70">Hash du fichier</dt>
          <dd className="mono break-all">{r.file_hash}</dd>
          <dt className="opacity-70">Hash sur la chaîne</dt>
          <dd className="mono break-all">{r.chain_hash}</dd>
          {r.cid && <><dt className="opacity-70">CID IPFS</dt><dd className="mono break-all">{r.cid}</dd></>}
          {r.signature_valid != null && (
            <><dt className="opacity-70">Signature du client</dt>
              <dd>{r.signature_valid ? "valide (vérifiée par le contrat)" : "invalide"}
                {r.registered_account && <> · compte <Hash value={r.registered_account} n={4} /></>}</dd></>
          )}
          {r.modification && (
            <><dt className="opacity-70">Modification</dt>
              <dd>poids [{r.modification.tableau}][{r.modification.indice}] :{" "}
                <span className="mono">{r.modification.avant}</span> → <span className="mono">{r.modification["après"]}</span>
                {" "}(plus petit écart possible en float32)</dd></>
          )}
          {r.duration_ms != null && <><dt className="opacity-70">Durée</dt><dd>{r.duration_ms} ms</dd></>}
        </dl>
      )}
    </div>
  );
}
