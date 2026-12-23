# Système de Scoring & Recommandation Explicable (XAI) — ScoGuide Cameroun

Ce document décrit en détail l'architecture et les formules du **moteur neuro-symbolique hybride d'orientation académique** implémenté dans `services/recommendation_engine.py` et connecté à l'interface de bilan (`scoguide/static/dashboard.js`).

---

## 1. Vue d'ensemble du pipeline

Lorsqu'un élève ou étudiant complète son bilan (en 4 étapes ou par import de bulletin), le moteur exécute 5 étapes :

1. **Normalisation des entrées** : nettoyage des matières, notes (exactes ou converties depuis un intervalle estimé), coefficients optionnels (défaut `1.0`), série secondaire, ville/région, mobilité et budget annuel en FCFA.
2. **Analyse académique & signaux cachés** : agrégation par *groupe du bulletin* et par *pôle disciplinaire* (au-delà de la simple moyenne générale), calcul de la dispersion et détection des forces/vigilances.
3. **Scoring des 10 grands cursus camerounais sur 6 dimensions (XAI)** : calcul d'un score global `/100` plafonné à `99.0` avec justifications textuelles par cursus.
4. **Recommandation équilibrée d'établissements** : sélection et notation des **11 Universités d'État** et des **413 IPES agréés MINESUP** correspondant aux 2 meilleurs cursus (jusqu'à 4 publics + 4 IPES dans le Top 8).
5. **Synthèse des KPIs & contexte Assistant IA** : génération des indicateurs clés du tableau de bord et du résumé transmis à l'assistant conversationnel.

---

## 2. Préparation des notes, intervalles et coefficients

### 2.1 Saisie par note exacte ou par intervalle
Si l'élève ne connaît pas sa note exacte `/20`, il peut sélectionner un intervalle dans l'interface ; la valeur centrale de l'intervalle est utilisée pour le scoring :

| Intervalle affiché | Équivalence GCE | Note de calcul (`/20`) |
|---|---|---|
| `18 – 20 · Excellent` | `A+` | `19.0` |
| `16 – 18 · Très Bien` | `A` | `17.0` |
| `14 – 16 · Bien` | `B` | `15.0` |
| `12 – 14 · Assez Bien` | `C` | `13.0` |
| `10 – 12 · Passable` | `D` | `11.0` |
| `8 – 10 · Insuffisant` | `E` | `9.0` |
| `< 8 · En difficulté` | `F` | `6.5` |

### 2.2 Coefficients optionnels & moyenne effective
- Le coefficient est **facultatif** : s'il n'est pas renseigné, il vaut **`1.0`** (borné entre `0.5` et `12.0` s'il est saisi).
- La moyenne effective est la moyenne pondérée des matières saisies :

$$\text{effective\_avg} = \frac{\sum_{i} (\text{note}_i \times \text{coef}_i)}{\max\left(0.5,\ \sum_{i} \text{coef}_i\right)}$$

### 2.3 Classification automatique par pôle disciplinaire
Chaque matière (francophone ou anglophone, générale ou technique) est classée automatiquement dans l'un des **7 pôles** :

| Code pôle | Libellé | Exemples de matières |
|---|---|---|
| `math_phys` | Sciences Exactes (Maths & Physique) | Mathématiques, Physique, PCT, Further Math, Statistique |
| `info_tech` | Informatique & Technologies | Informatique, Algorithmique, ICT, Computer Science, Réseaux |
| `bio_chimie` | Biologie, Chimie & Santé | SVT, Biologie, Chimie, Géologie, Nutrition, Puériculture, Food Science |
| `pratique_pro` | Technique, Pratique & Professionnel | TP, Dessin Technique, Mécanique, Électrotechnique, BTP, Topographie, ESF, Hôtellerie, Mode/Couture |
| `eco_gestion` | Économie, Gestion & Commerce | Comptabilité, Accounting, Économie, Finance, Droit, Marketing, Secrétariat, Management |
| `langues_lettres` | Lettres, Langues & Sciences Humaines | Français, Anglais, Philosophie, Littérature, Histoire-Géo, LV2, Latin |
| `arts_divers` | Arts, Sport & Éveil | EPS, Arts Plastiques, Musique, Théâtre |

---

## 3. Détection des signaux cachés (Analyse académique)

Avant de noter les filières, le moteur extrait des signaux explicables que la moyenne générale masque souvent :

- **Force cachée par groupe** : si le meilleur groupe du bulletin dépasse la moyenne générale d'au moins **`+1.3 pt`**.
- **Talents disciplinaires isolés** : matières atteignant au moins **`12/20`** avec un écart **`≥ +2.0 pts`** au-dessus de la moyenne générale.
- **Asymétrie du profil** : si l'écart-type des notes est **`≥ 2.6 pts`**, le moteur conseille des parcours spécialisés/professionnalisants (BTS/HND, IUT) valorisant les matières fortes.
- **Points de vigilance** : matières de coefficient `≥ 2` dont la note est **`< 10/20`**.
- **Trajectoire** : comparaison avec la moyenne antérieure / Probatoire (`effective_avg - prev_avg`).

---

## 4. Formule globale de scoring des cursus (6 dimensions)

Chacun des **10 grands cursus** (`CURSUS_CATALOG`) reçoit un score global `/100` (plafonné à `99.0`) :

$$\text{Score}_{\text{cursus}} = \min\Big(99.0,\ 0.30 \cdot S_{\text{acad}} + 0.10 \cdot S_{\text{traj}} + 0.25 \cdot S_{\text{nlp}} + 0.15 \cdot S_{\text{budget}} + 0.10 \cdot S_{\text{prox}} + 0.10 \cdot S_{\text{emp}} + \Delta_{\text{voie}}\Big)$$

| Dimension | Poids | Variable | Rôle principal |
|---|---:|---|---|
| **1. Académique & Série** | **30 %** | $S_{\text{acad}}$ | Moyenne sur les pôles clés du cursus + adéquation avec la série secondaire |
| **2. Affinités & Intérêts (NLP)** | **25 %** | $S_{\text{nlp}}$ | Similarité sémantique (embeddings + lexical) + domaines sélectionnés |
| **3. Viabilité Financière** | **15 %** | $S_{\text{budget}}$ | Adéquation du budget familial FCFA aux droits publics (`50 000 FCFA/an`) et frais IPES |
| **4. Trajectoire & Régularité** | **10 %** | $S_{\text{traj}}$ | Progression entre moyenne antérieure et actuelle (ou niveau actuel) |
| **5. Proximité Géographique** | **10 %** | $S_{\text{prox}}$ | Ville, région, régions voisines et mobilité acceptée |
| **6. Employabilité Cameroun** | **10 %** | $S_{\text{emp}}$ | Demande sur le marché camerounais 2025–2026 |
| **Bonus préférence de voie** | `+0` à `+3.5` | $\Delta_{\text{voie}}$ | Ajustement si parcours *Ingénieur/CPGE* (`+3.5` si moyenne `≥ 13`) ou *Court & Pro* (`+3.0`) |

### Détail de chaque dimension

#### Dimension 1 — Académique & Série (`30 %`)
1. **Note ciblée par pôles** : moyenne pondérée uniquement sur les pôles attendus par le cursus (`pole_weights`), ou `effective_avg` si aucun pôle n'est renseigné.
2. **Règle symbolique sur la série (`series_fit`)** : extraction des tokens exacts de la série (ex. `C`, `D`, `TI`, `S`, `A1–A5`, `ABI`, `B`, `E`, `F1–F8`, `CG`, `ACA`, `ACC`, `FIG`, `ESF`, `HO`, `IH`, `GCE`, `S1–S5`, `C1–C3`, `TVEE`) :
   - **`+8.0 pts`** si la série correspond aux séries attendues du cursus ;
   - **`-6.0 pts`** sinon.
3. **Calcul** :
   $$S_{\text{acad}} = \text{clamp}_{[25,\ 100]}\left(\frac{\text{pole\_score}_{20}}{16.5} \times 86.0 + \text{series\_fit}\right)$$
   *(Malus additionnel de `-14.0 pts`, plancher `25.0`, si `effective_avg < hard_min_avg` et `pole_score_20 < hard_min_avg + 1.0`.)*

#### Dimension 2 — Trajectoire (`10 %`)
- **Avec moyenne antérieure (`prev_avg`)** :
  - Progression `≥ +1.0 pt` → $\min(100,\ 82 + 5 \times \text{progression})$
  - Baisse `≤ -1.0 pt` → $\max(40,\ 68 + 6 \times \text{progression})$
  - Stable (`-1 < Δ < +1`) → `80.0` (si moyenne `≥ 12`), sinon `72.0`
- **Sans moyenne antérieure** : `90.0` (si `≥ 14`), `78.0` (si `≥ 12`), `55.0` (si `< 10`), sinon `72.0`.

#### Dimension 3 — Affinités & Intérêts NLP (`25 %`)
- Si l'élève a saisi des centres d'intérêt ou sélectionné des domaines :
  - **Cosinus sémantique** (embeddings FastEmbed/SBERT sur le texte libre + domaines, recalibré de `[0.18, 0.76]` vers `[20, 100]`) : poids `65 %`.
  - **Recouvrement lexical** (tokens communs avec le profil du cursus) : poids `35 %`.
  - **Bonus domaine explicitement sélectionné** : **`+24.0 pts`** (plafonné à `100.0`).
- Si aucun intérêt n'est renseigné : repli aligné sur les forces académiques ($\text{clamp}_{[45,\ 92]}(S_{\text{acad}} \times 0.92)$).

#### Dimension 4 — Viabilité Financière (`15 %`)
- **Public (Universités d'État — `50 000 FCFA/an`)** : `100.0` si budget `≥ 50 000 FCFA`, sinon `88.0`.
- **IPES (Privé agréé MINESUP)** :
  - `budget >= typical_cost` → **`96.0`** (*Dans votre budget*)
  - `budget >= min_cost` → **`78.0`** (*Budget juste*)
  - `budget / min_cost >= 0.75` → **`54.0`** (*Légèrement au-dessus*)
  - sinon → **`26.0`** (*Hors budget — privilégier le public ou une bourse*)
- Si le budget dépasse `150 000 FCFA` mais que la filière existe en Université d'État (hors préférence stricte *Court & Pro*), le score plancher est `82.0`.

#### Dimension 5 — Proximité Géographique (`10 %`)

| Situation géographique | Mobilité `ville` | Mobilité `region` | Mobilité `pays` |
|---|---:|---:|---:|
| Même ville | `100.0` | `100.0` | `100.0` |
| Même région | `62.0` | `84.0` | `84.0` |
| Région voisine | `35.0` | `48.0` | `74.0` |
| Région éloignée | `20.0` | `32.0` | `64.0` |

*(Si aucune ville/région n'est précisée : `80.0`.)*

#### Dimension 6 — Employabilité Cameroun (`10 %`)
Index statique calibré par filière sur les réalités du marché camerounais 2025–2026 :

| Cursus | Score d'employabilité | Fourchette salariale repère |
|---|---:|---|
| Informatique, Génie Logiciel, Cybersécurité & Data | `94` | 200 000 – 1 500 000+ FCFA/mois |
| Santé, Médecine, Pharmacie & Sciences Infirmières | `91` | 150 000 – 1 200 000 FCFA/mois |
| Génie Civil, BTP, Architecture & Topographie | `88` | 180 000 – 1 400 000 FCFA/mois |
| Génie Électrique, Mécanique, Énergie & Maintenance | `87` | 160 000 – 1 300 000 FCFA/mois |
| Transport, Logistique, Supply Chain & Douane-Transit | `86` | 150 000 – 950 000 FCFA/mois |
| Finance, Comptabilité, Audit, Banque & Management | `85` | 150 000 – 1 200 000 FCFA/mois |
| Agronomie, Agro-Industrie, Forêt & Environnement | `84` | 150 000 – 1 000 000 FCFA/mois |
| Marketing Digital, Communication, Journalisme & Commerce | `82` | 130 000 – 850 000 FCFA/mois |
| Hôtellerie, Restauration, Tourisme, Mode & Créativité | `80` | 110 000 – 750 000 FCFA/mois |
| Droit, Administration Publique (ENAM) & Diplomatie (IRIC) | `76` | 150 000 – 1 100 000 FCFA/mois |

---

## 5. Scoring des établissements recommandés (Top 8 équilibré)

À partir des **2 cursus arrivés en tête**, le moteur évalue séparément les **Universités d'État** (jusqu'à 4 retenues) et les **IPES autorisés MINESUP** (jusqu'à 4 retenus) :

### 5.1 Universités d'État publiques
$$\text{Score}_{\text{public}} = \min\Big(99.0,\ 0.38 \cdot S_{\text{pertinence}} + 0.30 \cdot S_{\text{budget}} + 0.24 \cdot S_{\text{prox}} + 0.08 \cdot \min(100,\ 6 \cdot \text{effective\_avg}) + 0.5 \cdot \Delta_{\text{système}}\Big)$$

- $S_{\text{pertinence}}$ : `94.0` pour le cursus #1, `82.0` pour le cursus #2.
- $\Delta_{\text{système}}$ : `+8.0` si le système de l'université (francophone / anglophone) correspond au sous-système de l'élève (`+4.0 pts` nets).

### 5.2 IPES agréés MINESUP
$$\text{Score}_{\text{IPES}} = \min\Big(98.0,\ 0.36 \cdot S_{\text{pertinence}} + 0.30 \cdot S_{\text{budget}} + 0.24 \cdot S_{\text{prox}} + 0.10 \cdot \min(100,\ 65 + 2 \cdot \text{effective\_avg}) + \Delta_{\text{classement}}\Big)$$

- $S_{\text{pertinence}}$ : `92.0` pour le cursus #1, `80.0` pour le cursus #2.
- $\Delta_{\text{classement}}$ : `+4.0` si l'IPES dispose d'une distinction / d'un classement officiel MINESUP.
- `budget_compatible` est vrai dès que $S_{\text{budget}} \ge 70.0$.

---

## 6. Transparence & Explicabilité (XAI)

Chaque carte de recommandation renvoie systématiquement :
- le **score global `/100`** et les **6 sous-scores détaillés** (`academique`, `trajectoire`, `interets_nlp`, `budget`, `proximite`, `employabilite`) ;
- la **voie d'entrée recommandée** selon le niveau (3ème/BEPC, 2nde/1ère, Terminale/GCE A-Level, Sans Bac/MINEFOP) ;
- les **justifications factuelles** reliées aux matières, au budget FCFA, à la proximité et au marché de l'emploi ;
- un prompt pré-rempli permettant d'approfondir immédiatement le plan d'admission avec l'**Assistant IA**.
