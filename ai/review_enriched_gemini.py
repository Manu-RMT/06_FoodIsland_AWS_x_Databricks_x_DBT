import os
import json

import google.generativeai as genai
from databricks import sql
from dotenv import load_dotenv

# -----------------------------------------------------------------------------
# Chargement des variables d'environnement
# -----------------------------------------------------------------------------
load_dotenv()

# Nombre maximum de reviews à traiter
SAMPLE_N = int(os.getenv("SAMPLE_N", 2))

# Modèle Gemini
MODEL = "gemini-3.5-flash-lite"

# -----------------------------------------------------------------------------
# Configuration Gemini
# -----------------------------------------------------------------------------
genai.configure(
    api_key=os.getenv("GEMINI_API_KEY")
)

model = genai.GenerativeModel(MODEL)

# -----------------------------------------------------------------------------
# Connexion Databricks
# -----------------------------------------------------------------------------
def get_connection():

    print("Connexion à Databricks...")

    return sql.connect(
        server_hostname=os.getenv("DATABRICKS_HOST"),
        http_path=os.getenv("DATABRICKS_HTTP_PATH"),
        token=os.getenv("DATABRICKS_TOKEN")
    )

# -----------------------------------------------------------------------------
# Création de la table cible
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
def get_reviews_to_enrich(cursor):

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
def enrich_review(comment):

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

# -----------------------------------------------------------------------------
# Programme principal
# -----------------------------------------------------------------------------
def main():

    try:

        print("=" * 80)
        print("FOODISLAND - ENRICHISSEMENT IA GEMINI")
        print("=" * 80)

        conn = get_connection()
        cursor = conn.cursor()

        create_output_table(cursor)

        reviews = get_reviews_to_enrich(cursor)

        if len(reviews) == 0:

            print("Aucune nouvelle review à enrichir.")

            cursor.close()
            conn.close()

            return

        print(f"Modèle utilisé : {MODEL}")

        for review_id, comment in reviews:

            try:

                print(f"\nAnalyse du review_id = {review_id}")

                labels = enrich_review(comment)

                result = {
                    "review_id": review_id,
                    "sentiment_label": labels["sentiment_label"],
                    "sentiment_score": labels["sentiment_score"],
                    "topic": labels["topic"],
                    "key_issues": labels["key_issues"],
                    "model": MODEL
                }

                save_review(cursor, result)

                print(
                    f"✅ {review_id}"
                    f" | {labels['sentiment_label']}"
                    f" | {labels['topic']}"
                )

            except Exception as e:

                print(
                    f"❌ Erreur analyse review {review_id} : {e}"
                )

        cursor.execute("""
        SELECT COUNT(*)
        FROM workspace.ai.foodisland_enriched_reviews
        """)

        total = cursor.fetchone()[0]

        print(f"\nNombre total de lignes : {total}")

        cursor.close()
        conn.close()

        print("=" * 80)
        print("PIPELINE TERMINÉ")
        print("=" * 80)

    except Exception as e:

        print("=" * 80)
        print("ERREUR PIPELINE")
        print("=" * 80)
        print(e)


# -----------------------------------------------------------------------------
# Point d'entrée
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    main()