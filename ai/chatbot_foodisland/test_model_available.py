from databricks import sql
from dotenv import load_dotenv
import os

load_dotenv()

# conn = sql.connect(
#     server_hostname=os.getenv("DATABRICKS_HOST"),
#     http_path=os.getenv("DATABRICKS_HTTP_PATH"),
#     access_token=os.getenv("DATABRICKS_TOKEN")
# )

# cursor = conn.cursor()

# cursor.execute("SELECT 1")

# print(cursor.fetchall())


# token = os.getenv("DATABRICKS_TOKEN")

# print("TOKEN FOUND:", token is not None)
# print("TOKEN LENGTH:", len(token) if token else 0)
# print("TOKEN START:", token[:10] if token else "None")



# list_models.py

provider = input(
    "Provider (gemini/openai/ollama) : "
).strip().lower()


# -------------------------
# GEMINI
# -------------------------

if provider == "gemini":

    from google import genai

    client = genai.Client(
        api_key=os.getenv("GEMINI_API_KEY")
    )

    print("\n=== GEMINI MODELS ===\n")

    for model in client.models.list():
        print(model.name)

# -------------------------
# OPENAI
# -------------------------

elif provider == "openai":

    from openai import OpenAI

    client = OpenAI(
        api_key=os.getenv("OPENAI_API_KEY")
    )

    print("\n=== OPENAI MODELS ===\n")

    models = client.models.list()

    for model in sorted(models.data, key=lambda x: x.id):
        print(model.id)

# -------------------------
# OLLAMA
# -------------------------

elif provider == "ollama":

    import ollama

    client = ollama.Client(
        host=os.getenv(
            "OLLAMA_HOST",
            "http://localhost:11434"
        )
    )

    print("\n=== OLLAMA MODELS ===\n")

    for model in client.list().models:
        print(model.model)

else:

    print(
        "Provider invalide. "
        "Utiliser gemini, openai ou ollama."
    )