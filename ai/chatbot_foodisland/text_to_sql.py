import sys
import os
import streamlit as st
import databricks.sql as dbsql
import ollama
import json
import time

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

from foodisland_utils import read_reviews_from_databricks

# =====================================================
# IMPORTS FUNCTIONS
# =====================================================

from foodisland_utils import get_system_prompt_query_sql, run_query_on_databricks


MODEL = "llama3.2:latest"

FORBIDDEN_WORDS = [
    "DROP",
    "DELETE",
    "UPDATE",
    "INSERT",
    "TRUNCATE",
    "CREATE",
    "REPLACE",
    "GRANT",
    "REVOKE"
]


EXEMPLE_QUESTION = [
    'Top 10 des villes par GMV',
    'Quelles restaurants ont le plus de commandes',
    'Moyenne durée de livraison par ville'
]

OLLAMA_HOST = os.getenv(
    "OLLAMA_HOST",
    "http://localhost:11434"
)


client = ollama.Client(host=OLLAMA_HOST)


SYSTEM_PROMPT = get_system_prompt_query_sql()

def generate_sql_from_question(question):
    """
    Generate SQL query from natural language question using LLM.
    """
    prompt = f"""
    Question: {question}
    """
    
    response = client.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt}
        ],
        options={
            "temperature": 0
        }
    )

    # st.write(response)
    # Extract SQL from response
    answer =  response["message"]["content"]
    sql_result = json.loads(answer)["sql"]

    # st.write(sql_result)
    return sql_result


def is_safe(sql):
    lowered = sql.lower()

    if not lowered.startswith("select") and not lowered.startswith("with"):
        return False

    for word in FORBIDDEN_WORDS:
        if word in lowered:
            return False

    return True



    
st.title("FoodIsland Chatbot - Chat with your data")
st.caption(f"Ask in English, {MODEL} writes the SQL, Databricks executes it and returns the result.") 


with st.sidebar:
    st.header("Example Questions")
    for q in EXEMPLE_QUESTION:
        st.markdown(f" - {q}")

question = st.text_input("Enter your question here", 
                         placeholder="e.g. Top 10 restaurants by revenune in Banglore")


if question:

    try:
        # Chronométrage génération SQL
        start = time.time()

        sql = generate_sql_from_question(question)

        end = time.time()

        st.info(f"SQL généré en {end - start:.2f} sec")

    except Exception as e:
        st.error(f"Erreur Ollama : {e}")
        st.stop()

    st.code(sql, language="sql")

    if not is_safe(sql):
        st.error(
            "The generated SQL is not safe to run. Please modify your question."
        )

    else:
        try:
            # Exécution Databricks
            df_res = run_query_on_databricks(sql)

            st.success(f"{len(df_res)} rows returned")

            st.dataframe(
                df_res,
                hide_index=True
            )

        except Exception as e:
            st.error(f"Erreur Databricks : {e}")