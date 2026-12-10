"""
==============================================================================
DAG FOODISLAND - VERSION COSMOS
==============================================================================

Objectif
---------
Orchestrer l'ensemble du pipeline FoodIsland :

    Databricks Bronze
            ↓
       dbt Silver
            ↓
        dbt Gold
            ↓
 Enrichissement Databricks
            ↓
   Enrichissement Ollama
            ↓
      Marts IA (dbt)

Cette version utilise Astronomer Cosmos afin de transformer
chaque modèle dbt en tâche Airflow.

Avantages par rapport aux BashOperator :
----------------------------------------

Ancien DAG :

    dbt_silver
    dbt_test_silver
    dbt_gold
    dbt_test_gold
    dbt_build_ai

Nouveau DAG Cosmos :

    dbt_silver
      ├─ foodisland_silv_orders_run
      ├─ foodisland_silv_reviews_run
      ├─ ...
      └─ foodisland_project_test

    dbt_gold
      ├─ fact_fdi_orders_run
      ├─ dim_fdi_customer_run
      ├─ ...
      └─ foodisland_project_test

    dbt_build_ai
      └─ mart_fdi_reviews_insights_run

Chaque modèle dbt devient une tâche Airflow indépendante.

Bénéfices :
------------
- meilleure observabilité
- dépendances dbt visibles dans Airflow
- relance d'un seul modèle en erreur
- suivi détaillé des temps d'exécution
- moins de scripts Bash à maintenir

Retour d'expérience :
---------------------

Cosmos a initialement été configuré avec :

    /opt/airflow/dbt_venv/bin/dbt

mais cet environnement contenait :

    dbt-core      1.10.13
    dbt-databricks 1.10.2

ce qui provoquait :

    AttributeError:
    'SimpleNamespace' object has no attribute 'file_format'

La solution a été de laisser Cosmos utiliser
le binaire dbt principal présent dans le PATH :

    /home/airflow/.local/bin/dbt

qui correspond à la même installation que celle
utilisée par les BashOperator historiques.

==============================================================================
"""

from datetime import datetime


# =============================================================================
# COMPATIBILITÉ AIRFLOW 2 / AIRFLOW 3
# =============================================================================

# Airflow 3
try:
    from airflow.sdk import DAG

# Airflow 2
except ImportError:
    from airflow import DAG


# BashOperator Airflow 3
try:
    from airflow.providers.standard.operators.bash import BashOperator

# BashOperator Airflow 2
except ImportError:
    from airflow.operators.bash import BashOperator


# =============================================================================
# OPÉRATEURS
# =============================================================================

from airflow.providers.databricks.operators.databricks import (
    DatabricksRunNowOperator
)

from cosmos import (
    DbtTaskGroup,
    ExecutionConfig,
    ProfileConfig,
    ProjectConfig,
    RenderConfig,
)

from cosmos.constants import (
    InvocationMode,
    TestBehavior,
)


# =============================================================================
# CONFIGURATION DBT / COSMOS
# =============================================================================

# Emplacement du projet dbt
DBT_PROJECT_PATH = "/opt/airflow/dbt/foodisland_project"

# Emplacement du profiles.yml
DBT_PROFILES_YML = "/opt/airflow/.dbt/profiles.yml"


# Nom du profil déclaré :
#
# profiles.yml
#
# foodisland_project:
#   outputs:
#     dev:
#
# et
#
# dbt_project.yml
#
# profile: foodisland_project
#
DBT_PROFILE_NAME = "foodisland_project"

# Target dbt
DBT_TARGET = "dev"


# =============================================================================
# PROJET DBT
# =============================================================================

project_config = ProjectConfig(
    dbt_project_path=DBT_PROJECT_PATH
)


# =============================================================================
# EXÉCUTION DBT
# =============================================================================

# Cosmos exécutera les commandes :
#
# dbt deps
# dbt run
# dbt test
#
# sous forme de sous-processus.
#
# IMPORTANT :
#
# Ne pas spécifier :
#
#     /opt/airflow/dbt_venv/bin/dbt
#
# car cet environnement a provoqué une incompatibilité
# entre dbt-core et dbt-databricks.
#
# En laissant simplement SUBPROCESS,
# Cosmos utilise automatiquement le dbt présent
# dans le PATH du conteneur :
#
#     /home/airflow/.local/bin/dbt
#
# qui est exactement celui des BashOperator.
#
execution_config = ExecutionConfig(
    invocation_mode=InvocationMode.SUBPROCESS,
)


# =============================================================================
# PROFIL DBT
# =============================================================================

# Réutilise exactement le même profil dbt que :
#
# dbt run --profiles-dir /opt/airflow/.dbt
#
# Aucun secret n'est stocké dans le DAG :
#
# DATABRICKS_HOST
# DATABRICKS_HTTP_PATH
# DATABRICKS_TOKEN
#
# sont récupérés depuis les variables d'environnement.
#
profile_config = ProfileConfig(
    profile_name=DBT_PROFILE_NAME,
    target_name=DBT_TARGET,
    profiles_yml_filepath=DBT_PROFILES_YML,
)


# =============================================================================
# FONCTION UTILITAIRE POUR CRÉER UN GROUPE DBT
# =============================================================================

def dbt_group(group_id, select, test_behavior):
    """
    Génère automatiquement un DbtTaskGroup Cosmos.

    Exemple :

    dbt_group(
        "dbt_silver",
        ["path:models/02_silver"],
        TestBehavior.AFTER_ALL
    )

    produit :

        foodisland_silv_orders_run
        foodisland_silv_reviews_run
        ...
        foodisland_project_test

    Paramètres :
    ------------
    group_id :
        Nom du groupe Airflow.

    select :
        Sélecteur dbt (path:, tag:, model, etc.).

    test_behavior :
        AFTER_ALL
            Tous les modèles puis les tests.

        AFTER_EACH
            Test après chaque modèle
            (équivalent dbt build).
    """

    return DbtTaskGroup(
        group_id=group_id,
        project_config=project_config,
        profile_config=profile_config,
        execution_config=execution_config,
        render_config=RenderConfig(
            select=select,
            test_behavior=test_behavior,
        ),
    )


# =============================================================================
# DÉFINITION DU DAG
# =============================================================================

with DAG(

    dag_id="foodisland_pipeline_cosmos",

    start_date=datetime(2026, 1, 1),

    schedule=None,

    catchup=False,

    max_active_runs=1,

    tags=[
        "foodisland",
        "databricks",
        "dbt",
        "cosmos",
    ],

) as dag:

    # =========================================================================
    # BRONZE
    # =========================================================================
    #
    # Exécution du Job Databricks Bronze :
    # ingestion + préparation de la couche RAW
    #
    bronze_pipeline = DatabricksRunNowOperator(
        task_id="bronze_pipeline",
        databricks_conn_id="databricks_default",
        job_id=1052502654050571,
    )

    # =========================================================================
    # SILVER
    # =========================================================================
    #
    # Remplace :
    #
    #   dbt_silver
    #   dbt_test_silver
    #
    # Exécute tous les modèles situés dans :
    #
    #   models/02_silver
    #
    # Les tests dbt sont exécutés une seule fois
    # à la fin du groupe.
    #
    dbt_silver = dbt_group(
        "dbt_silver",
        select=["path:models/02_silver"],
        test_behavior=TestBehavior.AFTER_ALL,
    )

    # =========================================================================
    # GOLD
    # =========================================================================
    #
    # Remplace :
    #
    #   dbt_gold
    #   dbt_test_gold
    #
    # Exécute tous les modèles Gold et lance
    # les tests dbt à la fin du groupe.
    #
    dbt_gold = dbt_group(
        "dbt_gold",
        select=["path:models/03_gold"],
        test_behavior=TestBehavior.AFTER_ALL,
    )

    # =========================================================================
    # ENRICHISSEMENT DES AVIS (DATABRICKS)
    # =========================================================================
    #
    # Ajout d'informations contextualisées
    # à partir des données Databricks.
    #
    enrich_reviews_with_databricks = BashOperator(
        task_id="enrich_reviews_with_databricks",
        bash_command=(
            "python "
            "/opt/airflow/ai/review_enriched/"
            "review_enriched_databricks.py"
        ),
    )

    # =========================================================================
    # ENRICHISSEMENT DES AVIS (OLLAMA)
    # =========================================================================
    #
    # Analyse des commentaires via LLM local.
    #
    enrich_reviews_with_ollama = BashOperator(
        task_id="enrich_reviews_with_ollama",
        bash_command=(
            "python "
            "/opt/airflow/ai/review_enriched/"
            "review_enriched_ollama.py"
        ),
    )

    # =========================================================================
    # MARTS IA
    # =========================================================================
    #
    # Équivalent de :
    #
    # dbt build --select tag:ia
    #
    # AFTER_EACH :
    #
    # Chaque modèle est testé juste après
    # sa construction.
    #
    dbt_build_ai = dbt_group(
        "dbt_build_ai",
        select=["tag:ia"],
        test_behavior=TestBehavior.AFTER_EACH,
    )

    # =========================================================================
    # PIPELINE COMPLET
    # =========================================================================
    #
    # Bronze
    #   ↓
    # Silver
    #   ↓
    # Gold
    #   ↓
    # Enrichissement Databricks
    #   ↓
    # Enrichissement Ollama
    #   ↓
    # Marts IA
    #
    (
        bronze_pipeline
        >> dbt_silver
        >> dbt_gold
        >> enrich_reviews_with_databricks
        >> enrich_reviews_with_ollama
        >> dbt_build_ai
    )