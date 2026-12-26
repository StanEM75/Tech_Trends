from ollama import Client

from tech_trends.storage.settings import OLLAMA_URL

LLM_MODEL = "llama3.2"


def generate_answer(query: str, context: str):
    prompt = f"""
Tu réponds uniquement à partir du contexte ci-dessous.
Si l'information n'est pas présente, dis-le clairement.

Contexte :
{context}

Question :
{query}
"""

    response = Client(host=OLLAMA_URL).chat(
        model=LLM_MODEL,
        options={"num_predict": 300},
        messages=[{"role": "user", "content": prompt}],
    )

    return response["message"]["content"]
