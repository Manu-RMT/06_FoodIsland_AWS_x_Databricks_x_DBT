import os
from databricks import sql
import json
import pandas as pd


# -----------------------------------------------------------------------------
# Connexion au SQL Warehouse Databricks
# -----------------------------------------------------------------------------
def get_connection():

    print("Connexion à Databricks...")

    return sql.connect(
        server_hostname=os.getenv("DATABRICKS_HOST"),
        http_path=os.getenv("DATABRICKS_HTTP_PATH"),
        access_token=os.getenv("DATABRICKS_TOKEN")
    )


# -----------------------------------------------------------------------------
# Création du schéma AI et de la table cible
# -----------------------------------------------------------------------------
def create_output_table(cursor):

    print("Vérification du schéma AI...")

    cursor.execute("""
    CREATE SCHEMA IF NOT EXISTS workspace.ai
    """)

    print("Vérification de la table foodisland_enriched_reviews...")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS workspace.ai.foodisland_enriched_reviews
    (
        review_id STRING,
        sentiment_label STRING,
        sentiment_score DOUBLE,
        topic STRING,
        key_issues STRING,
        model STRING,
        enriched_at TIMESTAMP
    )
    """)

    print("Table prête.")


# -----------------------------------------------------------------------------
# Chargement des reviews à enrichir
# -----------------------------------------------------------------------------
def get_reviews_to_enrich(cursor, SAMPLE_N):

    print("Recherche des reviews à enrichir...")

    query = f"""
    SELECT
        review_id,
        comment
    FROM workspace.`01_bronze`.foodisland_reviews_incremental

    WHERE review_id NOT IN
    (
        SELECT review_id
        FROM workspace.ai.foodisland_enriched_reviews
    )

    LIMIT {SAMPLE_N}
    """

    cursor.execute(query)

    rows = cursor.fetchall()

    print(f"{len(rows)} reviews trouvées.")

    return rows


# -----------------------------------------------------------------------------
# Analyse Gemini
# -----------------------------------------------------------------------------
def enrich_review(comment,model):

    prompt = f"""
Analyze this customer review.

Return ONLY a valid JSON object.

Do not return markdown.
Do not return explanations.

sentiment_label must be one of:
- positive
- negative
- neutral

topic must be one of:
- food quality
- customer service
- delivery
- pricing
- other

sentiment_score must be between -1 and 1.

key_issues must contain a short summary.

Use EXACTLY this schema:

{{
  "sentiment_label":"positive",
  "sentiment_score":0.8,
  "topic":"delivery",
  "key_issues":"late delivery"
}}

Review:
{comment}
"""

    response = model.generate_content(prompt)

    content = response.text.strip()

    # Nettoyage éventuel si Gemini renvoie du markdown
    content = content.replace("```json", "")
    content = content.replace("```", "")
    content = content.strip()

    return json.loads(content)


# -----------------------------------------------------------------------------
# Sauvegarde d'une review enrichie
# -----------------------------------------------------------------------------
def save_review(cursor, result):

    insert_sql = """
    INSERT INTO workspace.ai.foodisland_enriched_reviews
    (
        review_id,
        sentiment_label,
        sentiment_score,
        topic,
        key_issues,
        model,
        enriched_at
    )
    VALUES
    (
        ?,
        ?,
        ?,
        ?,
        ?,
        ?,
        current_timestamp()
    )
    """

    cursor.execute(
        insert_sql,
        (
            str(result["review_id"]),
            str(result["sentiment_label"]),
            float(result["sentiment_score"]),
            str(result["topic"]),
            str(result["key_issues"]),
            str(result["model"])
        )
    )


# =====================================================
# DATABRICKS
# =====================================================

def read_reviews_from_databricks(NEW_REVIEWS):
    conn = get_connection()
    cursor = conn.cursor()

    query = f"""
        SELECT review_id, city, rating, comment
        FROM workspace.`02_silver`.foodisland_slv_reviews
        WHERE comment is not null or comment <> ''
        LIMIT {NEW_REVIEWS}
    """
    cursor.execute(query)
    rows = cursor.fetchall()
    columns = [col[0] for col in cursor.description]

    df = pd.DataFrame(rows, columns=columns)

    cursor.close()
    conn.close()

    df.columns = [col.lower() for col in df.columns]
    return df



