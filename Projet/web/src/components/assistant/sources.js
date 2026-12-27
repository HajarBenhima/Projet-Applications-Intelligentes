import { BookOpen, ChartColumn } from "lucide-react";
import { askData, askKnowledge } from "../../api/client";

// Les deux assistants disponibles côté serveur. Chaque question est traitée seule :
// le serveur ne garde pas le fil de la conversation (pas de mémoire entre deux questions).
export const SOURCES = {
  data: {
    label: "Résultats d'analyse",
    description: "Chiffres de conformité, alertes et zones, calculés comme le dashboard.",
    icon: ChartColumn,
    ask: askData,
    maxLength: 500,
    placeholder: "Posez une question sur vos résultats…",
    thinking: "Calcul à partir des résultats enregistrés",
    examples: [
      "Quel est le taux de conformité cette semaine ?",
      "Quel EPI manque le plus ?",
      "Combien d'alertes sont en attente ?",
      "Quelle zone est la moins conforme ?",
    ],
  },
  knowledge: {
    label: "Documents de sécurité",
    description: "Règles et obligations, avec le document et la page cités.",
    icon: BookOpen,
    ask: askKnowledge,
    maxLength: 1000,
    placeholder: "Posez une question sur les règles de sécurité…",
    thinking: "Recherche dans les documents de sécurité",
    examples: [
      "Quand le port du casque est-il obligatoire ?",
      "L'employeur peut-il faire payer les EPI ?",
      "Quelles sont les obligations de l'employeur pour les EPI ?",
    ],
  },
};

// Texte brut d'une réponse, pour le bouton « Copier » (avec les sources citées).
export function answerAsText(source, answer) {
  if (source !== "knowledge" || !answer.sources?.length) return answer.answer;
  const refs = answer.sources.map((s, i) => `[${i + 1}] ${s.document}, page ${s.page}`).join("\n");
  return `${answer.answer}\n\nSources :\n${refs}`;
}
