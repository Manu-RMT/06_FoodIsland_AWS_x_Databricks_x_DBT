# 🍕 FoodIsland — AWS × Databricks × dbt
 
Un pipeline data batch complet, des fichiers CSV bruts jusqu'à l'analytique augmentée par l'IA, sur des données de livraison de repas de type Zomato :
 
**Jeu de données → Amazon S3 → Databricks → dbt → Airflow → IA (Gemini / OpenAI / Ollama / Databricks)**
 
![Databricks](https://img.shields.io/badge/Databricks-FF3621?logo=databricks&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-FF694B?logo=dbt&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-232F3E?logo=amazonaws&logoColor=white)
![Airflow](https://img.shields.io/badge/Airflow-017CEE?logo=apacheairflow&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white)
 
Les données arrivent dans un data lake S3 puis dans Databricks, où dbt les transforme en architecture Médaillon : tables brutes **Bronze**, tables nettoyées **Silver** (`02_silver`) et tables **Gold** prêtes pour le métier (`03_gold`), avec des dimensions, une table de faits et des marts agrégés. Apache Airflow, exécuté dans Docker, orchestre le pipeline. Au-dessus du lakehouse, une voie IA propose trois capacités : l'enrichissement des avis libres par un LLM en colonnes structurées, un RAG pour discuter avec les avis, et du text-to-SQL pour interroger la couche Gold en langage naturel. Streamlit expose les applications IA.
 
> Ce projet est la version Databricks d'un pipeline Snowflake construit sur le même jeu de données : mêmes données, autre plateforme.
 
## Architecture
 
<!-- <img width="1700" height="840" alt="architecture" src="https://github.com/user-attachments/assets/5c309d4e-32f7-417e-85b9-cfd6dd364c07" /> */ -->

<img width="1700" height="840" alt="architecture" src="https://github.com/user-attachments/assets/8baea580-0da0-46f8-85d4-22ed09b760d2" />

 ## Ce qui est construit
 
| Couche | Où | Contenu |
|---|---|---|
| Source | Fichiers CSV | 4 fichiers de dimensions réelles + 3 fichiers de faits générés : ~10 M de commandes, ~23 M de lignes de commande, ~300 K avis en texte libre |
| Lac | Amazon S3 | Bucket `raw/`, un dossier par CSV |
| Bronze | Databricks | Tables brutes construites par le job Databricks `bronze_pipeline`, déclenché depuis Airflow <!-- TODO : nom du schéma et méthode de chargement dans le job (COPY INTO / Auto Loader / external location) --> |
| Silver | Databricks `02_silver` | Tables nettoyées, typées et renommées (par exemple `foodisland_slv_reviews`) |
| Gold | Databricks `03_gold` | Dimensions, table de faits des commandes et marts métier |
| IA | Databricks `ai` | Avis enrichis par LLM (`foodisland_enriched_reviews`), chat RAG, text-to-SQL |
| Orchestration | Airflow (Docker) | Un DAG de 8 tâches dans `airflow/dags/` : job Databricks, dbt Silver et Gold avec tests, enrichissement des avis, modèles IA |
| CI/CD | GitHub Actions | <!-- TODO : ce que vérifie le workflow, ou supprimer cette ligne s'il n'existe pas encore --> |
 
## Stack technique
 
Python · Pandas · Amazon S3 · Databricks (SQL warehouse, Unity Catalog) · dbt (dbt-databricks) · Apache Airflow (Docker) · Gemini, OpenAI, Ollama et Databricks Model Serving · Streamlit
 
## Modèle de données Gold
 
| Table | Grain | Contenu |
|---|---|---|
| `fact_fdi_orders` | une commande | montants, remise, frais de livraison, TVA, note client, temps de livraison |
| `DIM_FDI_RESTAURANTS` | un restaurant | nom, ville, cuisine, note, coût pour deux |
| `DIM_FDI_CUSTOMER` | un client | âge, tranche d'âge, genre, situation familiale, profession, niveau d'études |
| `MART_FDI_DAILY_CITY_REVENUE` | (jour, ville) | commandes, taux d'annulation, GMV, panier moyen, commandes livrées |
| `MART_FDI_RESTAURANT_PERFORMANCE` | un restaurant | commandes, chiffre d'affaires, note moyenne, délai moyen de livraison |
| `MART_FDI_DELIVERY_SLA` | (ville, heure) | commandes livrées, délais de livraison p50 et p90 |
 
La GMV correspond au chiffre d'affaires des commandes livrées uniquement.
 
<!-- TODO : ajouter le graphe de lignage dbt (dbt docs generate / serve) -->
 
## Structure du dépôt
 
```
06_FoodIsland_AWS_x_Databricks_x_DBT/
├── ai/                              # Couche IA
│   ├── chatbot_foodisland/          #   Chat RAG (versions Gemini et Ollama) + text-to-SQL
│   ├── review_enriched/             #   Enrichissement des avis par LLM
│   ├── foodisland_utils.py          #   Connexion à Databricks
│   └── foodisland_utils_streamlit.py
├── airflow/                         # Airflow sur Docker
│   ├── dags/                        #   DAG du pipeline
│   ├── plugins/
│   ├── Dockerfile
│   ├── docker-compose.yaml
│   ├── requirements.txt
│   └── .env.example                 #   modèle des identifiants
├── FoodIsland_DBT/                  # Projet dbt
│   ├── foodisland_project/          #   modèles (Silver, Gold) et tests
│   └── requirements.txt
├── Partie Databricks/               # <!-- TODO : notebooks / scripts SQL : à décrire -->
└── docs/
    └── architecture.png
```
 
Le jeu de données (plusieurs Go de CSV), les logs, les artefacts `target/` de dbt et tous les fichiers `.env` ne sont volontairement pas versionnés.
 
## Fonctionnement du pipeline
 
### 1 · Les données arrivent dans S3
Les fichiers CSV sont déposés dans un bucket S3, avec un dossier `raw/` par table.
 
### 2 · S3 → Databricks
<!-- TODO : décrire comment Databricks lit S3 (storage credential Unity Catalog + external location, rôle IAM) et comment les tables Bronze sont chargées. -->
 
### 3 · Transformation avec dbt (médaillon)
- **Silver** : un modèle par source, avec nettoyage, typage et renommage.
- **Gold** : les dimensions (`DIM_FDI_RESTAURANTS`, `DIM_FDI_CUSTOMER`), la table de faits (`fact_fdi_orders`) et un mart par question métier : revenu quotidien par ville, performance des restaurants, SLA de livraison.
- **Tests** lancés avec `dbt test` après chaque couche (`dbt_test_silver`, `dbt_test_gold`). <!-- TODO : lister les types de tests utilisés (unique, not_null, relationships, accepted_values...) -->
### 4 · Orchestration avec Airflow
Airflow tourne dans Docker (`airflow/Dockerfile` et `airflow/docker-compose.yaml`). Un seul DAG enchaîne tout le pipeline, et chaque étape ne démarre que si la précédente a réussi :
 
| # | Tâche | Opérateur | Rôle |
|---|---|---|---|
| 1 | `bronze_pipeline` | `DatabricksRunNowOperator` | Lance le job Databricks qui construit les tables Bronze |
| 2 | `dbt_silver` | `BashOperator` | Modèles dbt de la couche Silver |
| 3 | `dbt_test_silver` | `BashOperator` | Tests dbt sur Silver |
| 4 | `dbt_gold` | `BashOperator` | Modèles dbt de la couche Gold |
| 5 | `dbt_test_gold` | `BashOperator` | Tests dbt sur Gold |
| 6 | `enrich_reviews_with_databricks` | `BashOperator` | Enrichissement des avis par LLM avec Databricks Model Serving |
| 7 | `enrich_reviews_with_ollama` | `BashOperator` | Même enrichissement avec un modèle Ollama local |
| 8 | `dbt_build_ai` | `BashOperator` | Modèles dbt construits sur les avis enrichis |
 
Placer les tests entre les couches signifie qu'un problème de qualité en Silver arrête le pipeline avant la construction de Gold.
 
### 5 · Couche IA : trois capacités
 
- **Enrichissement par LLM** (`ai/review_enriched/`) : le LLM sert d'étape de transformation. Il lit le texte des avis de Silver et écrit des résultats structurés dans `workspace.ai.foodisland_enriched_reviews`. L'enrichissement s'exécute avec Databricks Model Serving ou avec un modèle Ollama local (deux tâches Airflow), puis `dbt_build_ai` construit des modèles dbt sur la table enrichie.
- **RAG** (`ai/chatbot_foodisland/`) : *discuter avec ses avis*. Les avis sont transformés en embeddings, les plus proches de la question sont retrouvés par similarité cosinus, et le LLM répond uniquement à partir de ces avis, affichés comme sources avec un score de pertinence. Les embeddings sont mis en cache dans un fichier parquet. Disponible avec Gemini ou avec Ollama en local.
- **Text-to-SQL** : *interroger la couche Gold*. Le modèle reçoit le schéma Gold, les règles de jointure et des exemples, puis écrit du SQL Databricks à partir d'une question en langage naturel. <!-- TODO : confirmer le garde « SELECT uniquement » avant l'exécution de la requête. -->
Le fournisseur d'IA se choisit dans le `.env` avec `AI_PROVIDER` : `databricks`, `ollama`, `gemini` ou `openai`.
 
## Lancer le projet
 
```bash
# 1. Identifiants (un modèle par composant)
cp ai/.env.example ai/.env                  # renseigner DATABRICKS_* et les clés API utilisées
cp airflow/.env.example airflow/.env
 
# 2. dbt
cd FoodIsland_DBT
pip install -r requirements.txt
cd foodisland_project
dbt debug && dbt build
 
# 3. Airflow (Docker)
cd airflow
docker compose build && docker compose up -d
# ouvrir http://localhost:8080, activer le DAG puis le déclencher
 
# 4. Applications IA
pip install streamlit pandas numpy pyarrow python-dotenv databricks-sql-connector google-genai ollama openai
cd ai
streamlit run chatbot_foodisland/rag_chatbot_gemini.py
# ou : streamlit run chatbot_foodisland/rag_chatbot_ollama.py   (après : ollama pull nomic-embed-text && ollama pull qwen2.5:3b)
```
 
<!-- TODO : vérifier les chemins et commandes ci-dessus avec tes dossiers (emplacement du profil dbt, port de l'interface Airflow). -->
 
Le premier lancement de l'application RAG calcule les embeddings des avis, ce qui peut prendre quelques minutes avec l'offre gratuite de Gemini. Le résultat est ensuite relu depuis le cache.
 
## Sécurité
 
Les secrets sont dans des fichiers `.env` locaux **non versionnés**, et dans le `profiles.yml` de dbt, qui doit rester hors du dépôt ou être ignoré par Git. Seuls les modèles `.env.example`, sans valeurs réelles, sont versionnés.
 
## Compétences démontrées
 
- **Data engineering** : architecture Médaillon, modélisation dimensionnelle, dbt, volumes de plus de 10 M de lignes
- **Plateformes** : Databricks (Unity Catalog, SQL warehouse), AWS S3, Airflow sur Docker
- **IA appliquée** : enrichissement par LLM, RAG, embeddings, text-to-SQL, comparaison de fournisseurs (Gemini, OpenAI, Ollama, Databricks Model Serving)
- **Bonnes pratiques d'ingénierie** : gestion des secrets, environnements reproductibles
## Auteur
 
**Manu** — Ingénieur Data & BI · [GitHub](https://github.com/Manu-RMT)
<!-- TODO : ajouter le lien LinkedIn -->
 
