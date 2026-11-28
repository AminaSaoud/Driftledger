// Formes des réponses de l'API (api/data.py).

export type Role = "organisation" | "coordinator" | "auditor";

export interface Session {
  token: string;
  address: string;
  role: Role;
  org: number | null;
}

export interface RunSummary {
  name: string;
  n_rounds: number | null;
  rounds_done: number;
  live: boolean;
  updated_at: number;
  n_clients: number | null;
  drift: boolean;
  drift_round: number | null;
  detection: string | null;
  policy: string | null;
  tolerance: number | null;
  reference_window: number | null;
  blockchain: boolean;
  contract: string | null;
  ipfs: boolean;
}

export type Decision = "kept" | "excluded" | "downweighted";

export interface OrgRound {
  round: number;
  client: number;
  client_id?: string | null;
  n_examples?: number;
  acc_before: number;
  f1_before?: number;
  acc_after: number;
  f1_after?: number;
  train_loss?: number;
  drift_detected?: number | null;
  detector_estimation?: number | null;
  flagged?: number | null;
  e_ref?: number | null;
  delta_e?: number | null;
  decision?: Decision | null;
  agg_weight?: number | null;
  downweight_factor?: number | null;
  influence?: number | null;
  decision_source?: string | null;
  decision_reason?: string | null;
  model_hash?: string | null;
  hash_verified?: number | null;
  signature_valid?: number | null;
  ipfs_cid?: string | null;
  chunk_size?: number | null;
  n_train?: number | null;
  stream_pass?: number | null;
  passes_completed?: number | null;
}

export interface GlobalRound {
  round: number;
  accuracy: number;
  f1: number;
  loss: number;
  acc_new?: number | null;
  f1_new?: number | null;
  global_model_hash?: string | null;
  global_model_cid?: string | null;
  round_status?: string | null;
  round_reason?: string | null;
}

export type OrgStatusLabel = "Normal" | "Alerte de drift" | "Réduit" | "Écarté" | "En attente";

export interface OrgStatus {
  run: RunSummary;
  org: number;
  status: OrgStatusLabel;
  last: OrgRound | null;
  global: GlobalRound | null;
  rounds_participated: number;
}

export interface OrgMetrics {
  run: RunSummary;
  org: number;
  rounds: OrgRound[];
  global: GlobalRound[];
}

export interface OrgOverview {
  org: number;
  client_id: string | null;
  status: OrgStatusLabel;
  last: OrgRound;
  alerts: number;
  rounds_flagged: number;
  rounds_excluded: number;
}

export interface CoordOverview {
  run: RunSummary;
  organisations: OrgOverview[];
  global: GlobalRound[];
}

export interface ModelVersion extends GlobalRound {
  n_kept: number | null;
}

// ---------- phase 2 : alertes et participation ----------

export type AlertStatus = "ouverte" | "prise_en_compte" | "qualifiee" | "resolue";

export interface Alert {
  id: string;
  run: string;
  org: number;
  start_round: number;
  end_round: number | null;
  last_round: number;
  duration: number;
  no_degradation: boolean;
  e_ref: number | null;
  error_start: number;
  error_now: number;
  delta_e_now: number | null;
  delta_e_max: number | null;
  severity: "aucune" | "faible" | "moyenne" | "élevée";
  decision_now: Decision | null;
  decisions: Record<string, number>;
  status: AlertStatus;
  status_label: string;
  resolution: "manuelle" | "automatique" | null;
  acknowledged_at: number | null;
  acknowledged_by: string | null;
  cause: string | null;
  cause_label: string | null;
  cause_note: string | null;
  qualified_at: number | null;
  qualified_by: string | null;
  resolved_at: number | null;
  resolved_by: string | null;
  resolution_note: string | null;
  comments: number;
}

export interface AlertComment {
  id: number;
  ts: number;
  author: string;
  text: string;
}

export interface AuditEntry {
  id: number;
  ts: number;
  actor: string;
  role: Role;
  org: number | null;
  action: string;
  target: string | null;
  details: Record<string, unknown> | null;
  reason: string | null;
}

export interface AlertDetail {
  run: RunSummary;
  alert: Alert;
  rounds: OrgRound[];
  comments: AlertComment[];
  history: AuditEntry[];
}

export interface Contribution extends OrgRound {
  tx_hash: string | null;
  block: number | null;
  tx_kind: string | null;
}

// ---------- phase 3 : registre, vérification, infrastructure ----------

export interface ChainStatus {
  available: boolean;
  recorded: boolean;
  reason?: string;
  contract?: string | null;
  chain_id?: number;
  block?: number;
  last_committed_round?: number;
  mode?: string;
  ipfs?: boolean;
}

export interface LedgerUpdate {
  round: number;
  client_id: string;
  org: number | null;
  model_hash: string;
  acc_before: number;
  acc_after: number;
  f1_after: number;
  drift_detected: boolean;
  decision: Decision;
  ipfs_cid: string;
  signature_valid: boolean;
  block: number;
  tx_hash: string;
  timestamp: number;
}

export interface LedgerRound {
  round: number;
  global_model_hash: string;
  global_model_cid: string;
  n_clients: number;
  n_kept: number;
  block: number;
  tx_hash: string;
  timestamp: number;
}

export interface Ledger {
  run: RunSummary;
  contract: string;
  chain_id: number;
  server: string;
  last_committed_round: number;
  updates: LedgerUpdate[];
  rounds: LedgerRound[];
  registered: { client_id: string; org: number | null; account: string; block: number }[];
}

export interface Trace {
  run: RunSummary;
  round: number;
  commit: LedgerRound;
  received_model_hash: string | null;
  clients: LedgerUpdate[];
}

export interface VerifyResult {
  round: number;
  org: number | null;
  source: string;
  cid?: string | null;
  file_hash?: string;
  chain_hash?: string;
  verdict: "intègre" | "falsifié" | "invérifiable";
  ok: boolean;
  duration_ms?: number;
  signature_valid?: boolean;
  registered_account?: string | null;
  modification?: { tableau: number; indice: number; avant: number; "après": number };
  error?: string;
}

export interface VerifyAll {
  source: string;
  global_ok: number;
  global_total: number;
  local_ok: number;
  local_total: number;
  signatures_ok: number;
  signatures_total: number;
  failures: VerifyResult[];
  duration_s: number;
}

export interface Deployment {
  run: string;
  org: number;
  round: number;
  model_hash: string | null;
  verified: boolean | null;
  ts: number;
  actor: string;
}

export interface OverheadRound {
  round: number;
  gas: number;
  txs: number;
  calldata: number;
  chain_s: number | null;
  fl_s: number | null;
  ipfs_s?: number | null;
}

export interface Overhead {
  available: boolean;
  mode?: string;
  deploy_gas?: number | null;
  total_gas?: number;
  total_txs?: number;
  gas_per_round?: number | null;
  txs_per_round?: number | null;
  calldata_per_round?: number | null;
  chain_s_per_round?: number | null;
  ipfs_s_per_round?: number | null;
  fl_s_per_round?: number | null;
  chain_share?: number | null;
  ipfs_share?: number | null;
  rounds?: OverheadRound[];
}

export interface NodeStatus {
  url: string;
  ok: boolean;
  block?: number;
  peers?: number;
  latency_ms?: number;
  error?: string;
}

export interface Infrastructure {
  run: RunSummary;
  nodes: NodeStatus[];
  ipfs: { url: string; ok: boolean; peer_id?: string; objects?: number; size_bytes?: number; latency_ms?: number; error?: string };
  api: { ok: boolean };
  overhead: Overhead;
}

// ---------- phase 4 : pilotage par le coordinateur ----------

export interface ControlInfo {
  controllable: boolean;
  launched_from_portal: boolean;
  control: {
    mode?: "auto" | "manuel" | null;
    open_until?: number | null;
    quorum?: number | null;
    stop?: boolean | null;
    suspended?: number[] | null;
    revoked?: number[] | null;
    version?: number | null;
  };
}

export type RoundStatus = "planifie" | "collecte" | "agregation" | "publication" | "termine" | "annule";

export interface RoundRow {
  round: number;
  status: RoundStatus;
  reason: string;
  accuracy: number;
  decisions: Record<string, number>;
  responses: number[] | null;
  transitions: { state: RoundStatus; ts: number }[];
}

export interface RoundsData extends ControlInfo {
  run: RunSummary;
  state: { round?: number; state?: RoundStatus; mode?: string; updated_at?: number; n_rounds?: number };
  rounds: RoundRow[];
}

export interface Override {
  decision: Decision;
  factor: number | null;
  scope: "next" | "until_revoked";
  reason: string;
  from_round: number;
  by?: string;
  at?: number;
}

export interface DecisionRow {
  round: number;
  client: number;
  client_id?: string | null;
  decision: Decision;
  decision_source?: string | null;
  decision_reason?: string | null;
  delta_e?: number | null;
  agg_weight?: number | null;
  influence?: number | null;
  flagged?: number | null;
  drift_detected?: number | null;
  acc_before?: number;
}

export interface DecisionsData extends ControlInfo {
  run: RunSummary;
  rows: DecisionRow[];
  overrides: Record<string, Override>;
}

export interface PolicySettings {
  on_drift: string;
  reference_window: number;
  recovery_tolerance: number;
  min_factor: number;
  severity_slope: number;
}

export interface PolicyData extends ControlInfo {
  run: RunSummary;
  initial: PolicySettings;
  effective: PolicySettings;
  policies: string[];
  history: AuditEntry[];
}

export interface Release {
  status: "published" | "withdrawn" | null;
  notes: { ts: number; actor: string; text: string }[];
  published_at?: number | null;
  withdrawn_at?: number | null;
  withdraw_reason?: string | null;
}

export interface VersionWithRelease extends ModelVersion {
  release: Release;
}

export interface OrgAdmin {
  org: number;
  address: string;
  status: "active" | "suspended" | "revoked";
  status_reason: string | null;
  status_since: number | null;
  registered_block: number | null;
  revoked_block: number | null;
}

export interface SimulationStatus {
  scenarios: { id: string; label: string }[];
  status: {
    running: boolean;
    name?: string;
    scenario?: string;
    params?: Record<string, unknown>;
    started_at?: number;
    exit_code?: number | null;
    log_tail?: string[];
    run?: string | null;
  };
}
