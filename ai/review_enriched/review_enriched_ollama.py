import os
import json
import requests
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
# CONFIGURATION
# =====================================================

SAMPLE_N = int(os.getenv("SAMPLE_N", 1))
print(f"SAMPLE_N : {SAMPLE_N}")

MODEL = os.getenv(
    "OLLAMA_MODEL",
    "llama3.2:latest"
)

OLLAMA_HOST = os.getenv(
    "OLLAMA_HOST",
    "http://host.docker.internal:11434"
)

OLLAMA_URL = f"{OLLAMA_HOST}/api/generate"

print(f"OLLAMA_HOST : {OLLAMA_HOST}")
print(f"OLLAMA_MODEL : {MODEL}")

# =====================================================
# IMPORTS FUNCTIONS
# =====================================================

from foodisland_utils import *

# ==========================================================
# TEST OLLAMA
# ==========================================================

def check_ollama():
    try:

        response = requests.get(
            f"{OLLAMA_HOST}/api/tags",
            timeout=10
        )

        response.raise_for_status()

        models = [
            model["name"]
            for model in response.json()["models"]
        ]

        print("\nModèles Ollama disponibles :")

        for model in models:
            print(f" - {model}")

        if MODEL not in models:
            raise Exception(
                f"Le modèle '{MODEL}' n'est pas installé.\n"
                f"Installe-le avec : ollama pull {MODEL}"
            )

    except Exception as e:

        raise Exception(
            f"Impossible de contacter Ollama : {e}"
        )

# ==========================================================
# ENRICHISSEMENT REVIEW
# ==========================================================

def enrich_review(comment):

    if comment is None:
        comment = ""

    comment = str(comment)

    prompt = f"""
You are a customer review analyst.

Return ONLY valid JSON.

Review:

{comment}

Expected JSON format:

{{
 "sentiment_label": "positive|negative|neutral",
 "sentiment_score": 0.0,
 "topic": "...",
 "key_issues": "..."
}}

Rules:

sentiment_score between 0 and 1
no explanation
valid JSON only
"""

    response = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "prompt": prompt,
            "format": "json",
            "stream": False
        },
        timeout=300
    )

    response.raise_for_status()

    result = response.json()["response"]

    try:

        labels = json.loads(result)

        return {
            "sentiment_label": labels.get(
                "sentiment_label",
                "neutral"
            ),
            "sentiment_score": float(
                labels.get(
                    "sentiment_score",
                    0.5
                )
            ),
            "topic": labels.get(
                "topic",
                "unknown"
            ),
            "key_issues": labels.get(
                "key_issues",
                ""
            ),
        }

    except Exception:

        start = result.find("{")
        end = result.rfind("}")

        if start >= 0 and end >= 0:

            labels = json.loads(
                result[start:end + 1]
            )

            return {
                "sentiment_label": labels.get(
                    "sentiment_label",
                    "neutral"
                ),
                "sentiment_score": float(
                    labels.get(
                        "sentiment_score",
                        0.5
                    )
                ),
                "topic": labels.get(
                    "topic",
                    "unknown"
                ),
                "key_issues": labels.get(
                    "key_issues",
                    ""
                ),
            }

        raise Exception(
            f"JSON invalide retourné : {result}"
        )

# ==========================================================
# MAIN
# ==========================================================

def main():

    conn = None
    cursor = None

    try:

        print("=" * 80)
        print("FOODISLAND - ENRICHISSEMENT IA OLLAMA")
        print("=" * 80)

        print(f"Serveur Ollama : {OLLAMA_HOST}")
        print(f"Modèle utilisé : {MODEL}")

        check_ollama()

        conn = get_connection()

        cursor = conn.cursor()

        create_output_table(cursor)

        reviews = get_reviews_to_enrich(
            cursor,
            SAMPLE_N
        )

        if len(reviews) == 0:

            print("\nAucune review à enrichir.")

            return

        print(
            f"\nNombre de reviews à traiter : {len(reviews)}"
        )

        for review_id, comment in reviews:

            try:

                print(
                    f"\nAnalyse du review_id = {review_id}"
                )

                labels = enrich_review(comment)

                result = {
                    "review_id": review_id,
                    "sentiment_label": labels["sentiment_label"],
                    "sentiment_score": labels["sentiment_score"],
                    "topic": labels["topic"],
                    "key_issues": labels["key_issues"],
                    "model": MODEL
                }

                save_review(
                    cursor,
                    result
                )

                print(
                    f"✅ {review_id}"
                    f" | {result['sentiment_label']}"
                    f" | {result['topic']}"
                )

            except Exception as e:

                print(
                    f"❌ Erreur analyse review "
                    f"{review_id} : {e}"
                )

        cursor.execute("""
        SELECT COUNT(*)
        FROM workspace.ai.foodisland_enriched_reviews
        """)

        total = cursor.fetchone()[0]

        print(
            f"\nNombre total de lignes : {total}"
        )

        print("=" * 80)
        print("PIPELINE TERMINÉ")
        print("=" * 80)

    except Exception as e:

        print("=" * 80)
        print("ERREUR PIPELINE")
        print("=" * 80)

        print(e)

        # IMPORTANT :
        # Airflow doit voir un code de retour != 0
        sys.exit(1)

    finally:

        if cursor:
            cursor.close()

        if conn:
            conn.close()

# ==========================================================
# MAIN
# ==========================================================

if __name__ == "__main__":
    main()