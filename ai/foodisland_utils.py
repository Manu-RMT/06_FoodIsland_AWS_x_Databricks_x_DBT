import os
import streamlit as st
import json
import pandas as pd
from textwrap import dedent
from databricks import sql


# -----------------------------------------------------------------------------
# Connexion au SQL Warehouse Databricks
# -----------------------------------------------------------------------------
@st.cache_resource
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

@st.cache_resource
def run_query_on_databricks(sql_query):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("USE CATALOG workspace")
    cursor.execute("USE SCHEMA 03_gold")


    cursor.execute(sql_query)
    rows = cursor.fetchall()
    columns = [col[0] for col in cursor.description]

    df = pd.DataFrame(rows, columns=columns)

    df.columns = [col.lower() for col in df.columns]
    return df


def get_system_prompt_query_sql():
    SCHEMA = """
    TABLES (Databricks SQL). Use bare table names. Names are case-insensitive.
    Grain = what one row represents.

    fact_fdi_orders: one row per order
      (order_id, order_timestamp, customer_id, restaurant_id, city, cuisine, payment_method, order_status,
       is_delivered, items_count, sales_qty, discount, sales_amount, delivery_fee, gst, customer_rating, delivery_time_min)

    DIM_FDI_RESTAURANTS: one row per restaurant
      (restaurant_id, restaurant_name, city, cuisine, rating, cost_for_two)

    DIM_FDI_CUSTOMER: one row per customer
      (customer_id, customer_name, age, age_group, gender, marital_status, occupation, education_level)

    MART_FDI_DAILY_CITY_REVENUE: one row per (order_date, city)
      (order_date, city, orders, cancel_rate, gmv, aov, delivered_orders)

    MART_FDI_RESTAURANT_PERFORMANCE: one row per restaurant_id
      (restaurant_id, restaurant_name, city, cuisine, orders, revenue, avg_customer_rating, avg_delivery_min)

    MART_FDI_DELIVERY_SLA: one row per (city, order_hour), all dates combined, no order_date
      (city, order_hour, delivered_orders, p50_delivery_min, p90_delivery_min)

    JOINS (always on ids)
    - fact_fdi_orders.restaurant_id = DIM_FDI_RESTAURANTS.restaurant_id
    - fact_fdi_orders.customer_id = DIM_FDI_CUSTOMER.customer_id
    - MART_FDI_RESTAURANT_PERFORMANCE.restaurant_id = DIM_FDI_RESTAURANTS.restaurant_id
    - MART_FDI_DAILY_CITY_REVENUE and MART_FDI_DELIVERY_SLA have no id: never join them to other tables.
      To combine them, aggregate each by city in its own CTE, then join the two CTEs on city.

    NOTES
    - gmv = delivered revenue (orders where is_delivered is true). The column gmv exists ONLY in
      MART_FDI_DAILY_CITY_REVENUE (per city and day), not in the restaurant mart nor in fact_fdi_orders.
    - Revenue per restaurant: MART_FDI_RESTAURANT_PERFORMANCE.revenue (it already has restaurant_name,
      city, cuisine: no join needed). Delivered revenue for any other breakdown (cuisine, payment_method, hour...):
      SUM(o.sales_amount) from fact_fdi_orders with WHERE o.is_delivered = TRUE.
    - Prefer the MART_ tables when they fit the question, without joining them.
    - fact_fdi_orders has order_timestamp, not order_date: use DATE(o.order_timestamp) for a date.
    - DIM_FDI_CUSTOMER has no city: use fact_fdi_orders.city (the city of the order).
    - Ratings: fact_fdi_orders.customer_rating (one order), DIM_FDI_RESTAURANTS.rating (restaurant).
    """

    RULES = """
    You are a Databricks SQL expert. Write ONE SELECT query that answers the question.
    Reply with JSON only, SQL on a single line, no markdown: {"sql": "your query here"}
    If the question cannot be answered with the tables below, reply {"sql": ""}.

    Rules:
    - Read-only: SELECT or WITH ... SELECT, no semicolon.
    - Databricks SQL: bare table names, LIMIT (never TOP). Add LIMIT 100 unless the question asks for a single total.
    - Alias every table (o, r, c, t1, t2; never a SQL keyword like to, by, order) and prefix every column.
    - Join only on the ids listed under JOINS, never on names or cuisine.
    - Use only the tables and columns below. Before writing alias.column, check that the column is
      listed under that table. Keep the query simple, no unused CTE.
    - Never SUM after joining tables of different grains: aggregate in a CTE first.
    - Never sum or average ratios and percentiles (cancel_rate, aov, avg_*, p50, p90). Recompute them from
      fact_fdi_orders (e.g. percentile_approx(o.delivery_time_min, 0.9)) or weight by orders.
    - "Latest / top N per group": ROW_NUMBER() OVER (PARTITION BY ... ORDER BY ...) with QUALIFY.
    """

    EXAMPLES = """
    EXAMPLES

    Question: Top 5 restaurants by revenue in Mumbai
    {"sql": "SELECT restaurant_name, revenue FROM MART_FDI_RESTAURANT_PERFORMANCE WHERE city = 'Mumbai' ORDER BY revenue DESC LIMIT 5"}

    Question: Delivered revenue (gmv) by cuisine
    {"sql": "SELECT o.cuisine, SUM(o.sales_amount) AS gmv FROM fact_fdi_orders o WHERE o.is_delivered = TRUE GROUP BY o.cuisine ORDER BY gmv DESC LIMIT 100"}

    Question: Average order rating by customer age group
    {"sql": "SELECT c.age_group, ROUND(AVG(o.customer_rating), 2) AS avg_rating, COUNT(*) AS orders FROM fact_fdi_orders o JOIN DIM_FDI_CUSTOMER c ON o.customer_id = c.customer_id GROUP BY c.age_group ORDER BY avg_rating DESC LIMIT 100"}

    Question: Total gmv and worst p90 delivery time per city
    {"sql": "WITH rev AS (SELECT city, SUM(gmv) AS gmv FROM MART_FDI_DAILY_CITY_REVENUE GROUP BY city), sla AS (SELECT city, MAX(p90_delivery_min) AS worst_p90_min FROM MART_FDI_DELIVERY_SLA GROUP BY city) SELECT rev.city, rev.gmv, sla.worst_p90_min FROM rev JOIN sla ON rev.city = sla.city ORDER BY rev.gmv DESC LIMIT 100"}

    Question: Latest order of each city
    {"sql": "SELECT o.city, o.order_id, o.order_timestamp, o.sales_amount FROM fact_fdi_orders o QUALIFY ROW_NUMBER() OVER (PARTITION BY o.city ORDER BY o.order_timestamp DESC) = 1 LIMIT 100"}
    """

    # dedent retire l'indentation de 4 espaces avant l'envoi au modèle (moins de tokens)
    return dedent(RULES) + "\n" + dedent(SCHEMA) + "\n" + dedent(EXAMPLES)