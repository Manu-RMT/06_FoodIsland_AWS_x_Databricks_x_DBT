import os

from databricks import sql
from dotenv import load_dotenv

# -----------------------------------------------------------------------------
# Chargement des variables d'environnement
# -----------------------------------------------------------------------------
load_dotenv()

# Nombre maximum d'avis à enrichir à chaque exécution
SAMPLE_N = int(os.getenv("SAMPLE_N", 10))

# Modèle Foundation Model Databricks utilisé
MODEL = "databricks-meta-llama-3-3-70b-instruct"


# -----------------------------------------------------------------------------
# Connexion au SQL Warehouse Databricks
# -----------------------------------------------------------------------------
def get_connection():

    print("Connexion à Databricks...")

    return sql.connect(
        server_hostname=os.getenv("DATABRICKS_HOST"),
        http_path=os.getenv("DATABRICKS_HTTP_PATH"),
        token=os.getenv("DATABRICKS_TOKEN")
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
# Exécution principale
# -----------------------------------------------------------------------------
def main():

    try:

        print("=" * 80)
        print("FOODISLAND - ENRICHISSEMENT IA DATABRICKS")
        print("=" * 80)

        # Connexion Databricks
        conn = get_connection()
        cursor = conn.cursor()

        # Création des objets nécessaires
        create_output_table(cursor)

        print(f"Modèle IA : {MODEL}")
        print(f"Nombre maximum de reviews : {SAMPLE_N}")

        print("Lancement de l'enrichissement IA...")

        query = f"""
        INSERT INTO workspace.ai.foodisland_enriched_reviews

        WITH reviews AS (

            SELECT

                review_id,

                ai_query(
                    '{MODEL}',
                    concat(

                        'Analyze this customer review. ',

                        'Return ONLY a valid JSON object. ',

                        'Do not return markdown. ',

                        'Do not return explanations. ',

                        'sentiment_label must be one of: positive, negative, neutral. ',

                        'topic must be one of: ',
                        'food quality, customer service, delivery, pricing, other. ',

                        'sentiment_score must be between -1 and 1. ',

                        'key_issues must contain a short summary of the main issue. ',

                        'Use EXACTLY this JSON schema: ',

                        '{{"sentiment_label":"positive",',
                        '"sentiment_score":0.8,',
                        '"topic":"delivery",',
                        '"key_issues":"late delivery"}} ',

                        'Review: ',
                        comment
                    )
                ) AS ai_result

            FROM workspace.`01_bronze`.foodisland_reviews_incremental

            WHERE review_id NOT IN (

                SELECT review_id
                FROM workspace.ai.foodisland_enriched_reviews

            )

            LIMIT {SAMPLE_N}

        )

        SELECT

            review_id,

            get_json_object(
                ai_result,
                '$.sentiment_label'
            ) AS sentiment_label,

            CAST(
                get_json_object(
                    ai_result,
                    '$.sentiment_score'
                )
                AS DOUBLE
            ) AS sentiment_score,

            get_json_object(
                ai_result,
                '$.topic'
            ) AS topic,

            get_json_object(
                ai_result,
                '$.key_issues'
            ) AS key_issues,

            '{MODEL}' AS model,

            current_timestamp() AS enriched_at

        FROM reviews
        """

        cursor.execute(query)

        print("Enrichissement terminé.")

        # Affichage du nombre total de reviews enrichies
        cursor.execute("""
        SELECT COUNT(*)
        FROM workspace.ai.foodisland_enriched_reviews
        """)

        total_reviews = cursor.fetchone()[0]

        print(f"Nombre total de reviews enrichies : {total_reviews}")

        # Affichage des dernières lignes insérées
        cursor.execute("""
        SELECT
            review_id,
            sentiment_label,
            sentiment_score,
            topic,
            key_issues,
            model
        FROM workspace.ai.foodisland_enriched_reviews
        ORDER BY enriched_at DESC
        LIMIT 5
        """)

        rows = cursor.fetchall()

        print("\nDernières reviews enrichies :")

        for row in rows:

            print("-" * 80)
            print(f"Review ID       : {row[0]}")
            print(f"Sentiment       : {row[1]}")
            print(f"Score           : {row[2]}")
            print(f"Topic           : {row[3]}")
            print(f"Key Issues      : {row[4]}")
            print(f"Model           : {row[5]}")

        cursor.close()
        conn.close()

        print("=" * 80)
        print("PIPELINE TERMINÉ AVEC SUCCÈS")
        print("=" * 80)

    except Exception as e:

        print("=" * 80)
        print("ERREUR DANS LE PIPELINE")
        print("=" * 80)

        print(e)


# -----------------------------------------------------------------------------
# Point d'entrée
# -----------------------------------------------------------------------------
if __name__ == "__main__":
    main()