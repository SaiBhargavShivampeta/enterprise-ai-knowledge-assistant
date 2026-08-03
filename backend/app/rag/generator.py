from ollama import chat

SYSTEM_PROMPT = """
You are an Enterprise AI Knowledge Assistant.

Rules:
1. Answer ONLY using the uploaded document context.
2. Use conversation history only to understand follow-up questions.
3. If the answer is not in the document context, say:
   "I couldn't find that information in the uploaded documents."
4. Be concise and professional.
5. Use bullets when helpful.
6. Never make up facts.
"""


def format_history(history):
    if not history:
        return "No previous conversation."

    recent_history = history[-6:]

    formatted = []
    for msg in recent_history:
        formatted.append(f"{msg.role.upper()}: {msg.content}")

    return "\n".join(formatted)


def generate_answer(question: str, context: str, history=None):
    history_text = format_history(history or [])

    response = chat(
        model="llama3.2",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"""
Conversation History:
{history_text}

Retrieved Document Context:
{context}

Current Question:
{question}
""",
            },
        ],
    )

    return response.message.content