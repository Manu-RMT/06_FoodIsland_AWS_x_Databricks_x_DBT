import os
import html
import sys

from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
import ollama

from dotenv import load_dotenv

# =====================================================
# CHEMINS
# =====================================================

BASE_DIR = Path(__file__).resolve().parent.parent

# permet de trouver foodisland_utils.py
sys.path.append(str(BASE_DIR))

# =====================================================
# .ENV
# =====================================================

ENV_FILE = BASE_DIR / ".env"

print(f"Chargement du fichier : {ENV_FILE}")

load_dotenv(dotenv_path=ENV_FILE)

# =====================================================
# IMPORTS PROJET
# =====================================================

from foodisland_utils import get_connection
# =====================================================
# CONFIGURATION
# =====================================================

load_dotenv()

OLLAMA_HOST = os.getenv("OLLAMA_HOST","http://localhost:11434")
EMBEDDING_MODEL = "nomic-embed-text:latest"
CHAT_MODEL = os.getenv("OLLAMA_CHAT_MODEL","llama3.2:latest")
NEW_REVIEWS = 1000
DEFAULT_TOP_K = 5
BATCH_SIZE = 50
AI_PROVIDER = "ollama"

CACHE_FILE = (
    f"review_embeddings_"
    f"{AI_PROVIDER}_"
    f"{EMBEDDING_MODEL.replace(':', '_')}.parquet"
)

# nomic-embed-text attend un préfixe selon l'usage (à retirer avec d'autres modèles d'embedding)
DOC_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "

EXAMPLE_QUESTIONS = [
    "Quelles sont les plaintes les plus fréquentes sur la livraison ?",
    "Qu'est-ce que les clients adorent le plus ?",
    "Que disent les avis sur le rapport qualité-prix ?",
    "Y a-t-il des problèmes de propreté ou d'hygiène ?",
]

client = ollama.Client(host=OLLAMA_HOST)

# set_page_config doit être la première commande Streamlit
st.set_page_config(
    page_title="FoodIsland AI Chatbot (Ollama)",
    page_icon="🍽️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# =====================================================
# STYLE (CSS)
# =====================================================

st.markdown(
    """
    <style>
    .block-container { padding-top: 2rem; max-width: 1100px; }

    .hero {
        background: linear-gradient(135deg, #ff7a18 0%, #ff4d6d 55%, #8e44ad 100%);
        border-radius: 18px;
        padding: 28px 32px;
        margin-bottom: 22px;
        color: white;
        box-shadow: 0 8px 24px rgba(255, 77, 109, 0.25);
    }
    .hero h1 { margin: 0; font-size: 2.1rem; font-weight: 800; color: white; }
    .hero p  { margin: 6px 0 0 0; font-size: 1.02rem; opacity: 0.92; color: white; }

    .review-card {
        background: rgba(128, 128, 128, 0.08);
        border: 1px solid rgba(128, 128, 128, 0.22);
        border-left: 5px solid #ff4d6d;
        border-radius: 12px;
        padding: 14px 16px;
        margin-bottom: 10px;
    }
    .review-head {
        display: flex; justify-content: space-between; align-items: center;
        flex-wrap: wrap; gap: 8px; margin-bottom: 8px;
    }
    .badge {
        display: inline-block;
        background: linear-gradient(90deg, #ff7a18, #ff4d6d);
        color: white; font-weight: 600; font-size: 0.78rem;
        padding: 3px 12px; border-radius: 999px;
    }
    .stars { color: #f5b301; font-size: 1.05rem; letter-spacing: 2px; }
    .review-text { font-size: 0.95rem; line-height: 1.5; }

    .score-row {
        display: flex; align-items: center; gap: 10px;
        margin-top: 10px; font-size: 0.78rem; opacity: 0.85;
    }
    .score-track {
        flex: 1; height: 6px; border-radius: 999px;
        background: rgba(128, 128, 128, 0.25); overflow: hidden;
    }
    .score-fill {
        height: 100%; border-radius: 999px;
        background: linear-gradient(90deg, #ff7a18, #ff4d6d);
    }

    div[data-testid="stMetric"] {
        background: rgba(128, 128, 128, 0.08);
        border: 1px solid rgba(128, 128, 128, 0.2);
        border-radius: 12px; padding: 10px 14px;
    }
    .stButton > button { border-radius: 12px; text-align: left; }
    </style>
    """,
    unsafe_allow_html=True,
)

# =====================================================
# VÉRIFICATION D'OLLAMA
# =====================================================

def check_ollama():
    """Retourne (modèles installés, erreur)."""
    try:
        installed = [m.model for m in client.list().models]
        return installed, None
    except Exception as e:
        return [], str(e)


def is_installed(model, installed):
    return any(name == model or name.startswith(f"{model}:") for name in installed)


installed_models, ollama_error = check_ollama()

if ollama_error:
    st.error(
        f"Impossible de joindre Ollama sur `{OLLAMA_HOST}`.\n\n"
        "Lance le serveur avec `ollama serve` (ou ouvre l'application Ollama), puis recharge la page."
    )
    st.stop()

missing = [m for m in (EMBEDDING_MODEL, CHAT_MODEL) if not is_installed(m, installed_models)]
if missing:
    cmds = "\n".join(f"ollama pull {m}" for m in missing)
    st.error("Modèle(s) Ollama manquant(s). Installe-les puis recharge la page :")
    st.code(cmds, language="bash")
    st.stop()

# =====================================================
# DATABRICKS
# =====================================================

def read_reviews_from_databricks():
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

# =====================================================
# EMBEDDINGS (Ollama, local : pas de quota)
# =====================================================

def embed(texts, prefix=DOC_PREFIX):
    vectors = []

    for i in range(0, len(texts), BATCH_SIZE):
        batch = [prefix + t for t in texts[i:i + BATCH_SIZE]]
        response = client.embed(model=EMBEDDING_MODEL, input=batch)
        vectors.extend(response.embeddings)

    return vectors

# =====================================================
# LOAD REVIEWS
# =====================================================

@st.cache_data(show_spinner="Création du cache d'embeddings (première exécution)...")
def load_reviews():
    if os.path.exists(CACHE_FILE):
        return pd.read_parquet(CACHE_FILE)

    df = read_reviews_from_databricks()

    df["comment"] = df["comment"].fillna("").astype(str)
    df = df[df["comment"].str.strip() != ""].reset_index(drop=True)

    df["embedding"] = embed(df["comment"].tolist())

    df.to_parquet(CACHE_FILE, index=False)
    return df

# =====================================================
# SEARCH + LLM
# =====================================================

def find_similar_reviews(question, df, top_k):
    q = np.array(embed([question], prefix=QUERY_PREFIX)[0])
    matrix = np.vstack(df["embedding"].values)

    scores = matrix @ q / (np.linalg.norm(matrix, axis=1) * np.linalg.norm(q))

    df = df.copy()
    df["score"] = scores
    return df.nlargest(top_k, "score")


def stream_llm(question, top_reviews):
    """Générateur : renvoie la réponse morceau par morceau (affichage en direct)."""
    context = ""
    for _, row in top_reviews.iterrows():
        context += f"({row['city']}, {row['rating']} stars) {row['comment']}\n"

    system_prompt = (
        "Answer ONLY using the customer reviews provided. "
        "Be concise. If the reviews don't cover it, say so. "
        "Answer in the same language as the question."
    )
    user_prompt = f"Question: {question}\n\nReviews:\n{context}"

    stream = client.chat(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        options={
            "temperature": 0.2,
            "num_ctx": 2048
        },
        stream=True,
    )
    for chunk in stream:
        yield chunk["message"]["content"]

# =====================================================
# AFFICHAGE DES AVIS
# =====================================================

def stars(rating):
    try:
        r = max(0, min(5, int(round(float(rating)))))
    except (TypeError, ValueError):
        return ""
    return "★" * r + "☆" * (5 - r)


def render_sources(top_reviews):
    cards = ""
    for _, row in top_reviews.iterrows():
        pct = int(max(0, min(1, row["score"])) * 100)
        cards += f"""
        <div class="review-card">
            <div class="review-head">
                <span class="badge">📍 {html.escape(str(row['city']))}</span>
                <span class="stars">{stars(row['rating'])}
                    <span style="opacity:.7;font-size:.8rem;">({html.escape(str(row['rating']))})</span>
                </span>
            </div>
            <div class="review-text">{html.escape(str(row['comment']))}</div>
            <div class="score-row">
                <span>Pertinence</span>
                <div class="score-track"><div class="score-fill" style="width:{pct}%"></div></div>
                <span>{pct}%</span>
            </div>
        </div>
        """
    with st.expander(f"📚 {len(top_reviews)} avis utilisés pour construire cette réponse"):
        st.markdown(cards, unsafe_allow_html=True)

# =====================================================
# ÉTAT DE SESSION
# =====================================================

if "messages" not in st.session_state:
    st.session_state.messages = []

if "pending_question" not in st.session_state:
    st.session_state.pending_question = None


def set_pending(q):
    st.session_state.pending_question = q


def clear_chat():
    st.session_state.messages = []

# =====================================================
# DONNÉES
# =====================================================

reviews_df = load_reviews()
ratings = pd.to_numeric(reviews_df["rating"], errors="coerce")

# =====================================================
# SIDEBAR
# =====================================================

with st.sidebar:
    st.markdown("## 🍽️ FoodIsland")
    st.caption("Posez vos questions en langage naturel : l'IA locale répond à partir des avis clients.")

    st.markdown("### 📊 Aperçu des données")
    c1, c2 = st.columns(2)
    c1.metric("Avis", len(reviews_df))
    c2.metric("Villes", reviews_df["city"].nunique())
    st.metric("Note moyenne", f"{ratings.mean():.2f} ⭐" if ratings.notna().any() else "n/a")

    st.markdown("### ⚙️ Paramètres")
    top_k = st.slider("Nombre d'avis utilisés", 1, 15, DEFAULT_TOP_K)

    cities = sorted(reviews_df["city"].dropna().unique().tolist())
    selected_cities = st.multiselect("Filtrer par ville", cities, placeholder="Toutes les villes")

    st.button("🗑️ Effacer la conversation", on_click=clear_chat, use_container_width=True)

    st.divider()
    st.caption(
        f"🦙 Ollama : `{OLLAMA_HOST}`  \n"
        f"🔎 Embeddings : `{EMBEDDING_MODEL}`  \n"
        f"🤖 Réponses : `{CHAT_MODEL}`"
    )

# =====================================================
# EN-TÊTE
# =====================================================

st.markdown(
    """
    <div class="hero">
        <h1>🤖 FoodIsland AI Chatbot</h1>
        <p>100 % local avec Ollama : l'IA retrouve les avis les plus pertinents et synthétise la réponse.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# Suggestions de questions (uniquement tant que la conversation est vide)
if not st.session_state.messages:
    st.markdown("##### 💡 Essayez par exemple")
    cols = st.columns(2)
    for i, q in enumerate(EXAMPLE_QUESTIONS):
        cols[i % 2].button(q, key=f"ex_{i}", on_click=set_pending, args=(q,), use_container_width=True)

# =====================================================
# HISTORIQUE DU CHAT
# =====================================================

for msg in st.session_state.messages:
    with st.chat_message(msg["role"], avatar="🧑‍💻" if msg["role"] == "user" else "🤖"):
        st.markdown(msg["content"])
        if msg.get("reviews") is not None:
            render_sources(msg["reviews"])

# =====================================================
# NOUVELLE QUESTION
# =====================================================

question = st.chat_input("Posez une question sur vos avis...")

if st.session_state.pending_question:
    question = st.session_state.pending_question
    st.session_state.pending_question = None

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user", avatar="🧑‍💻"):
        st.markdown(question)

    with st.chat_message("assistant", avatar="🤖"):
        try:
            with st.spinner("Recherche des avis pertinents..."):
                search_df = reviews_df
                if selected_cities:
                    search_df = reviews_df[reviews_df["city"].isin(selected_cities)]

                top_reviews = find_similar_reviews(question, search_df, top_k)

            # affichage de la réponse en direct, au fur et à mesure de la génération
            answer = st.write_stream(stream_llm(question, top_reviews))
            render_sources(top_reviews)

            st.session_state.messages.append(
                {"role": "assistant", "content": answer, "reviews": top_reviews}
            )
        except Exception as e:
            st.error(f"Erreur Ollama : {e}")