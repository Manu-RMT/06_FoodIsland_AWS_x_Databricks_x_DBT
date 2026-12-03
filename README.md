# 🍕 FoodIsland — AWS × Databricks × dbt

A complete batch data pipeline that takes Zomato-style food delivery data from raw CSVs all the way to AI-powered analytics:

**Food delivery dataset → Amazon S3 → Databricks → dbt → Airflow → AI (Gemini / OpenAI / Ollama / Databricks)**

![Databricks](https://img.shields.io/badge/Databricks-FF3621?logo=databricks&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-FF694B?logo=dbt&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-232F3E?logo=amazonaws&logoColor=white)
![Airflow](https://img.shields.io/badge/Airflow-017CEE?logo=apacheairflow&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white)

The dataset lands in an S3 data lake and flows into Databricks, where dbt transforms it through medallion layers: Bronze raw tables, cleaned **Silver** tables (`02_silver`) and business-ready **Gold** tables (`03_gold`) with dimensions, a fact table and aggregate marts. Apache Airflow, running in Docker, orchestrates the pipeline. On top of the lakehouse sits an AI lane: LLM enrichment turns free-text reviews into structured columns, RAG lets you chat with your reviews, and text-to-SQL lets you query the Gold layer in plain language. Streamlit serves the AI apps.

> This project is the Databricks counterpart of a Snowflake pipeline built on the same dataset: same data, different platform.

## Architecture

![Architecture](docs/architecture.png)

## What gets built

| Layer | Where | What |
|---|---|---|
| Source | CSV files | 4 real dimension files + 3 generated fact files: ~10M orders, ~23M order items, ~300K free-text reviews |
| Lake | Amazon S3 | `raw/` bucket, one folder per CSV |
| Bronze | Databricks | Raw tables built by the Databricks job `bronze_pipeline`, triggered from Airflow <!-- TODO: schema name and loading method inside the job (COPY INTO / Auto Loader / external location) --> |
| Silver | Databricks `02_silver` | Cleaned, typed and renamed tables (for example `foodisland_slv_reviews`) |
| Gold | Databricks `03_gold` | Dimensions, an orders fact table and business marts |
| AI | Databricks `ai` | LLM-enriched reviews (`foodisland_enriched_reviews`), RAG chat, text-to-SQL |
| Orchestration | Airflow (Docker) | One DAG of 8 tasks in `airflow/dags/`: Databricks job, dbt Silver and Gold with tests, review enrichment, AI models |
| CI/CD | GitHub Actions | <!-- TODO: what the workflow checks, or remove this row if not built yet --> |

## Tech stack

Python · Pandas · Amazon S3 · Databricks (SQL warehouse, Unity Catalog) · dbt (dbt-databricks) · Apache Airflow (Docker) · Gemini, OpenAI, Ollama and Databricks Model Serving · Streamlit

## Gold data model

| Table | Grain | Content |
|---|---|---|
| `fact_fdi_orders` | one order | amounts, discount, delivery fee, GST, customer rating, delivery time |
| `DIM_FDI_RESTAURANTS` | one restaurant | name, city, cuisine, rating, cost for two |
| `DIM_FDI_CUSTOMER` | one customer | age, age group, gender, marital status, occupation, education level |
| `MART_FDI_DAILY_CITY_REVENUE` | (day, city) | orders, cancel rate, GMV, AOV, delivered orders |
| `MART_FDI_RESTAURANT_PERFORMANCE` | one restaurant | orders, revenue, average rating, average delivery time |
| `MART_FDI_DELIVERY_SLA` | (city, hour) | delivered orders, p50 and p90 delivery time |

GMV means revenue of delivered orders only.

<!-- TODO: add the dbt lineage graph (dbt docs generate / serve) -->

## Repository structure

```
06_FoodIsland_AWS_x_Databricks_x_DBT/
├── ai/                              # AI layer
│   ├── chatbot_foodisland/          #   RAG chat (Gemini and Ollama versions) + text-to-SQL
│   ├── review_enriched/             #   LLM enrichment of reviews
│   ├── foodisland_utils.py          #   Databricks connection helpers
│   └── foodisland_utils_streamlit.py
├── airflow/                         # Airflow on Docker
│   ├── dags/                        #   pipeline DAGs
│   ├── plugins/
│   ├── Dockerfile
│   ├── docker-compose.yaml
│   ├── requirements.txt
│   └── .env.example                 #   template for credentials
├── FoodIsland_DBT/                  # dbt project
│   ├── foodisland_project/          #   models (Silver, Gold), tests
│   └── requirements.txt
├── Partie Databricks/               # <!-- TODO: notebooks / SQL scripts: describe -->
└── docs/
    └── architecture.png
```

The dataset (several GB of CSV), logs, dbt `target/` artifacts and every `.env` file are intentionally not committed.

## How the pipeline works

### 1 · Data lands in S3
The CSV files are uploaded to an S3 bucket, one `raw/` folder per table.

### 2 · S3 → Databricks
<!-- TODO: describe how Databricks reads S3 (Unity Catalog storage credential + external location, IAM role) and how Bronze tables are loaded. -->

### 3 · Transform with dbt (medallion)
- **Silver**: one model per source, with cleaning, typing and renaming.
- **Gold**: dimensions (`DIM_FDI_RESTAURANTS`, `DIM_FDI_CUSTOMER`), the orders fact (`fact_fdi_orders`) and one mart per business question: daily city revenue, restaurant performance, delivery SLA.
- **Tests** run with `dbt test` after each layer (`dbt_test_silver`, `dbt_test_gold`). <!-- TODO: list the test types used (unique, not_null, relationships, accepted_values...) -->

### 4 · Orchestrate with Airflow
Airflow runs in Docker (`airflow/Dockerfile` and `airflow/docker-compose.yaml`). One DAG chains the whole pipeline, and each step only starts when the previous one succeeded:

| # | Task | Operator | What it does |
|---|---|---|---|
| 1 | `bronze_pipeline` | `DatabricksRunNowOperator` | Runs the Databricks job that builds the Bronze tables |
| 2 | `dbt_silver` | `BashOperator` | dbt models of the Silver layer |
| 3 | `dbt_test_silver` | `BashOperator` | dbt tests on Silver |
| 4 | `dbt_gold` | `BashOperator` | dbt models of the Gold layer |
| 5 | `dbt_test_gold` | `BashOperator` | dbt tests on Gold |
| 6 | `enrich_reviews_with_databricks` | `BashOperator` | LLM enrichment of reviews with Databricks Model Serving |
| 7 | `enrich_reviews_with_ollama` | `BashOperator` | Same enrichment with a local Ollama model |
| 8 | `dbt_build_ai` | `BashOperator` | dbt models built on the enriched reviews |

Running the tests between layers means a data quality failure in Silver stops the pipeline before Gold is built.

### 5 · AI layer — three capabilities

- **LLM enrichment** (`ai/review_enriched/`): the LLM is a transformation step. It reads review text from Silver and writes structured results to `workspace.ai.foodisland_enriched_reviews`. The enrichment runs with Databricks Model Serving or with a local Ollama model (two Airflow tasks), then `dbt_build_ai` builds dbt models on top of the enriched table.
- **RAG** (`ai/chatbot_foodisland/`): *chat with your reviews*. Reviews are embedded, the most similar ones are retrieved by cosine similarity, and the LLM answers using only those reviews, displayed as sources with a relevance score. Embeddings are cached in a parquet file. Available with Gemini or with Ollama running locally.
- **Text-to-SQL**: *chat with your Gold layer*. The model receives the Gold schema, join rules and examples, then writes Databricks SQL for a plain-language question. <!-- TODO: confirm the SELECT-only guard before running the query. -->

The AI provider is selected in `.env` with `AI_PROVIDER`: `databricks`, `ollama`, `gemini` or `openai`.

## Running it

```bash
# 1. Credentials (one template per component)
cp ai/.env.example ai/.env                  # fill DATABRICKS_* and the API keys you use
cp airflow/.env.example airflow/.env

# 2. dbt
cd FoodIsland_DBT
pip install -r requirements.txt
cd foodisland_project
dbt debug && dbt build

# 3. Airflow (Docker)
cd airflow
docker compose build && docker compose up -d
# open http://localhost:8080, un-pause the DAG and trigger it

# 4. AI apps
pip install streamlit pandas numpy pyarrow python-dotenv databricks-sql-connector google-genai ollama openai
cd ai
streamlit run chatbot_foodisland/rag_chatbot_gemini.py
# or: streamlit run chatbot_foodisland/rag_chatbot_ollama.py   (after: ollama pull nomic-embed-text && ollama pull qwen2.5:3b)
```

<!-- TODO: check the exact paths and commands above against your folders (dbt profile location, Airflow UI port). -->

The first run of the RAG app computes the review embeddings, which can take a few minutes on Gemini's free tier. The result is then read from the cache.

## Security

Secrets live in local `.env` files that are **not committed**, and in the dbt `profiles.yml`, which must stay outside the repository or be git-ignored. Only the `.env.example` templates, without real values, are versioned.

## Skills demonstrated

- **Data engineering**: medallion architecture, dimensional modeling, dbt, 10M+ row volumes
- **Platforms**: Databricks (Unity Catalog, SQL warehouse), AWS S3, Airflow on Docker
- **Applied AI**: LLM enrichment, RAG, embeddings, text-to-SQL, provider comparison (Gemini, OpenAI, Ollama, Databricks Model Serving)
- **Engineering practice**: secrets management, reproducible environments

## Author

**Manu** — Data & BI Engineer · [GitHub](https://github.com/Manu-RMT)
