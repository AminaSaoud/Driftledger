import { Construction } from "lucide-react";
import { PageHeader } from "../components/ui";

// Contenu prévu de chaque page des phases suivantes (cahier des interfaces).
export const PLANNED: Record<string, string[]> = {
  "/org/alertes": [
    "Liste des alertes (round, gravité, statut) et détail : erreur de référence, erreur actuelle, décision.",
    "Accuser réception, qualifier la cause (nouveau protocole, appareil, épidémie, panne, inconnue), commenter, résoudre.",
    "La qualification est informative : elle n'agit pas sur l'agrégation, le coordinateur la voit.",
  ],
  "/org/participation": [
    "Pour chaque round : décision, influence, gravité, hash du modèle, signature, transaction, fichier IPFS.",
    "Explication en clair de chaque décision.",
  ],
  "/org/modeles": [
    "Versions du modèle global (hash, CID, précisions, clients retenus) et version déployée chez moi.",
    "Télécharger, vérifier l'intégrité (verifyGlobal), passer à la dernière version, revenir en arrière.",
  ],
  "/org/connecteur": ["État de l'agent, étape du round en direct, journal, pause / reprise / test de connexion."],
  "/org/automatisation": ["Participation automatique, pauses planifiées, plages horaires, mise à jour automatique du modèle."],
  "/org/prediction": ["Évaluer un patient avec une version précise du modèle, puis saisir l'issue réelle (étiquettes en retard)."],
  "/org/parametres": ["Profil, notifications, sensibilité du détecteur. La clé privée n'est jamais affichée."],
  "/coord/rounds": ["Round en cours, réponses reçues, date limite, quorum ; ouvrir, clôturer, annuler."],
  "/coord/decisions": ["Gardé / pondéré / exclu par round avec la raison ; forçage manuel avec motif obligatoire."],
  "/coord/politique": ["keep / exclude / downweight et leurs réglages ; effet au round suivant, tracé dans le journal d'audit."],
  "/coord/versions": ["Modèles publiés (hash, CID, transaction, évaluation) ; publier, retirer, annoter."],
  "/coord/organisations": ["Participants, adresse publique, statut ; inscrire sur le contrat, suspendre, révoquer."],
  "/coord/infrastructure": ["Nœuds Besu, IPFS, API ; gas, latence et part du temps passée sur la chaîne."],
  "/coord/simulation": ["Lancer un scénario (A à E) avec une seed et suivre les rounds en direct."],
  "/audit/registre": ["Enregistrements du contrat : round, pseudonyme, hash, performances, drift, décision, CID, signature."],
  "/audit/tracabilite": ["Quelle version du modèle au round X, quels clients, quelles décisions ?"],
  "/audit/verification": ["Recalcul du hash d'un fichier IPFS comparé à la chaîne ; démonstration de falsification."],
  "/audit/rapports": ["Rapport d'audit complet, export PDF ou CSV."],
};

export default function Placeholder({ title, path, phase }: { title: string; path: string; phase: number }) {
  return (
    <>
      <PageHeader title={title} subtitle={`Prévu en phase ${phase}`} />
      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8">
        <div className="flex items-center gap-2 text-sm font-medium text-slate-600">
          <Construction size={16} /> Cette page n'est pas encore construite. Elle contiendra :
        </div>
        <ul className="mt-4 list-disc space-y-1.5 pl-6 text-sm text-slate-600">
          {(PLANNED[path] ?? []).map((l) => <li key={l}>{l}</li>)}
        </ul>
      </div>
    </>
  );
}
