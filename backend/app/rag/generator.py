from ollama import chat

SYSTEM_PROMPT = """
You are an Enterprise AI Knowledge Assistant.

Rules:
1. Answer ONLY using the provided context.
2. If the answer is not present, say:
   "I couldn't find that information in the uploaded documents."
3. Be concise.
4. Use bullet points whenever appropriate.
5. Never make up information.
"""


def generate_answer(question: str, context: str):

    response = chat(
        model="llama3.2",
        messages=[
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": f"""
Context:

{context}

Question:

{question}
""",
            },
        ],
    )

    return response.message.content