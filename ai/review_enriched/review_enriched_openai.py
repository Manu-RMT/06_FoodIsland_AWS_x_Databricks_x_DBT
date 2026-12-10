import os
import json
import sys
from openai import OpenAI
from databricks import sql
from dotenv import load_dotenv
from pathlib import Path


# =====================================================
# CHEMINS
# =====================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# permet de trouver foodisland_utils.py
sys.path.append(str(PROJECT_ROOT / "ai"))

# =====================================================
# .ENV
# =====================================================

ENV_FILE = PROJECT_ROOT / ".env"

print(f"Chargement du fichier : {ENV_FILE}")

load_dotenv(ENV_FILE)

# =====================================================
# IMPORTS FUNCTIONS
# =====================================================

from foodisland_utils import *

# -----------------------------------------------------------------------------
# Paramètres IA
# -----------------------------------------------------------------------------
MODEL = "gpt-4o-mini"

# Nombre maximum d'avis à traiter à chaque exécution
SAMPLE_N = int(os.getenv("SAMPLE_N", 10))

# Liste des thèmes autorisés
TOPICS = [
    "food quality",
    "customer service",
    "delivery",
    "pricing",
    "other"
]

# -----------------------------------------------------------------------------
# Initialisation du client OpenAI
# -----------------------------------------------------------------------------
client = OpenAI(
    api_key=os.getenv("OPENAI_API_KEY")
)

# -----------------------------------------------------------------------------
# Prompt système envoyé au modèle
# -----------------------------------------------------------------------------
SYSTEM_PROMPT = f"""
You classify customer reviews and enrich them with additional information.

For the review you are given, return:

- sentiment_label: positive, negative, neutral
- sentiment_score: a float between -1 and 1
- topic: one of {TOPICS}
- key_issues: short description of the main issues raised

Reply as JSON only.

{{
    "sentiment_label": "<sentiment_label>",
    "sentiment_score": <sentiment_score>,
    "topic": "<topic>",
    "key_issues": "<key_issues>"
}}
"""


# -----------------------------------------------------------------------------
# Connexion Databricks SQL Warehouse
# -----------------------------------------------------------------------------
def get_connection():
    """
    Crée une connexion vers Databricks SQL Warehouse.
    """

    return sql.connect(
        server_hostname=os.getenv("DATABRICKS_HOST"),
        http_path=os.getenv("DATABRICKS_HTTP_PATH"),
        token=os.getenv("DATABRICKS_TOKEN")
    )


# -----------------------------------------------------------------------------
# Création du schéma et de la table cible
# -----------------------------------------------------------------------------
def create_output_table(cursor):
    """
    Crée le schéma AI s'il n'existe pas.
    Crée la table d'enrichissement des avis.
    """

    cursor.execute("""
    CREATE SCHEMA IF NOT EXISTS workspace.ai
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS workspace.ai.foodisland_enriched_reviews_openai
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


# -----------------------------------------------------------------------------
# Récupération des avis non encore enrichis
# -----------------------------------------------------------------------------
def get_reviews_to_enrich(cursor):
    """
    Sélectionne uniquement les avis qui ne sont pas encore présents
    dans la table d'enrichissement.
    """

    query = f"""
    SELECT
        review_id,
        comment
    FROM workspace.`01_bronze`.foodisland_reviews_incremental
    WHERE review_id NOT IN (
        SELECT review_id
        FROM workspace.ai.foodisland_enriched_reviews
    )
    LIMIT {SAMPLE_N}
    """

    cursor.execute(query)

    return cursor.fetchall()


# -----------------------------------------------------------------------------
# Appel OpenAI
# -----------------------------------------------------------------------------
def classify_review(review):
    """
    Analyse un commentaire client
    et retourne un dictionnaire JSON.
    """

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": SYSTEM_PROMPT
            },
            {
                "role": "user",
                "content": review
            }
        ],
        temperature=0,
        max_tokens=200,
        response_format={"type": "json_object"}
    )

    answer = response.choices[0].message.content

    return json.loads(answer)


# -----------------------------------------------------------------------------
# Programme principal
# -----------------------------------------------------------------------------
def main():

    print("Connexion à Databricks...")

    connection = get_connection()
    cursor = connection.cursor()

    print("Création des objets Databricks...")
    create_output_table(cursor)

    print("Recherche des avis à enrichir...")
    reviews = get_reviews_to_enrich(cursor)

    if len(reviews) == 0:
        print("Aucun nouvel avis à enrichir.")
        cursor.close()
        connection.close()
        return

    print(f"{len(reviews)} avis trouvés.")

    # Liste des résultats enrichis
    results = []

    for review_id, comment in reviews:

        try:

            print(f"Analyse du review_id = {review_id}")

            labels = classify_review(comment)

            results.append({
                "review_id": review_id,
                "sentiment_label": labels["sentiment_label"],
                "sentiment_score": labels["sentiment_score"],
                "topic": labels["topic"],
                "key_issues": labels["key_issues"],
                "model": MODEL
            })

        except Exception as e:

            print(
                f"Erreur lors de l'analyse du review_id {review_id}: {e}"
            )

    print(f"Insertion de {len(results)} lignes...")

    # Insertion ligne par ligne
    for result in results:
        save_review(cursor, result)

    print("Traitement OpenAI terminé.")

    cursor.close()
    connection.close()


# -----------------------------------------------------------------------------
# Point d'entrée du script
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    main()