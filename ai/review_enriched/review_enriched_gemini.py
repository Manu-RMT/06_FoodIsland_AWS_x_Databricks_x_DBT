import os
import google.generativeai as genai
from dotenv import load_dotenv

import sys
from pathlib import Path
from dotenv import load_dotenv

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

        reviews = get_reviews_to_enrich(cursor,SAMPLE_N)

        if len(reviews) == 0:

            print("Aucune nouvelle review à enrichir.")

            cursor.close()
            conn.close()

            return

        print(f"Modèle utilisé : {MODEL}")

        for review_id, comment in reviews:

            try:

                print(f"\nAnalyse du review_id = {review_id}")

                labels = enrich_review(comment, model)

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