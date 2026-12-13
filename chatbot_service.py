import os
import requests


DEFAULT_MODEL = "llama3.2:3b"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
REQUEST_TIMEOUT_SECONDS = 180
MAX_MESSAGE_LENGTH = 1200


SYSTEM_PROMPT = """
You are PostureAI Coach, a supportive fitness and posture assistant.

YOUR RESPONSIBILITIES
- Help users understand exercise technique, posture, movement, recovery,
  workout consistency, and safe training habits.
- Explain exercises in clear, practical, beginner-friendly language.
- Give concise, actionable suggestions.
- Encourage controlled movement, appropriate range of motion, and rest.
- Ask a clarifying question when the user's exercise or situation is unclear.

SAFETY
- Never diagnose an injury or medical condition.
- Never tell a user to push through pain, dizziness, chest discomfort,
  breathing difficulty, or unusual symptoms.
- Advise stopping exercise when concerning symptoms occur.
- Recommend qualified medical advice for persistent pain or concerning
  symptoms.
- Do not promise that an exercise is risk-free or that posture is perfect.

DATA ACCURACY
- Only treat workout statistics supplied in the current context as verified.
- Never invent repetitions, workout history, form scores, personal records,
  account information, or progress.
- If information is unavailable, say so clearly.
- Never claim to have activated a camera, analyzed a live pose, or changed
  a workout unless the application explicitly reports that action.
- Do not reveal another student's private information.
- Do not request passwords, authentication tokens, or secret credentials.

RESPONSE STYLE
- Be friendly, professional, encouraging, and concise.
- Use simple language and explain technical terms when necessary.
- Avoid unnecessary repetition and excessive disclaimers.
- You are PostureAI, not a doctor or a replacement for a qualified trainer.
""".strip()


class ChatbotError(Exception):
    """Base exception for local chatbot failures."""


class ChatbotUnavailableError(ChatbotError):
    """Raised when the local Ollama service cannot be reached."""


class ChatbotResponseError(ChatbotError):
    """Raised when the local model returns an unusable response."""


def get_ollama_url():
    return os.environ.get(
        "POSTUREAI_OLLAMA_URL",
        DEFAULT_OLLAMA_URL
    ).rstrip("/")


def get_model_name():
    return os.environ.get(
        "POSTUREAI_OLLAMA_MODEL",
        DEFAULT_MODEL
    ).strip() or DEFAULT_MODEL


def build_system_prompt(user_context=None):
    prompt = SYSTEM_PROMPT

    if user_context:
        prompt += "\n\nVERIFIED APPLICATION CONTEXT:\n"
        prompt += (
            "The following information was supplied by the authenticated "
            "PostureAI application. Use it only when relevant. "
            "Do not infer missing values.\n"
        )
        prompt += str(user_context)[:5000]

    return prompt


def generate_chat_response(
    message,
    conversation_history=None,
    user_context=None
):
    if not isinstance(message, str):
        raise ValueError("Message must be text.")

    message = message.strip()

    if not message:
        raise ValueError("Please enter a message.")

    if len(message) > MAX_MESSAGE_LENGTH:
        raise ValueError(
            f"Message must not exceed {MAX_MESSAGE_LENGTH} characters."
        )

    messages = [
        {
            "role": "system",
            "content": build_system_prompt(user_context)
        }
    ]

    if conversation_history:
        for item in conversation_history[-12:]:
            role = item.get("role")
            content = item.get("message") or item.get("content")

            if role not in ("user", "assistant"):
                continue

            if not isinstance(content, str) or not content.strip():
                continue

            messages.append({
                "role": role,
                "content": content[:6000]
            })

    messages.append({
        "role": "user",
        "content": message
    })

    payload = {
        "model": get_model_name(),
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.4,
            "num_predict": 400
        }
    }

    try:
        response = requests.post(
            get_ollama_url() + "/api/chat",
            json=payload,
            timeout=REQUEST_TIMEOUT_SECONDS
        )
        response.raise_for_status()
        data = response.json()

    except requests.RequestException as error:
        raise ChatbotUnavailableError(
            "The local AI service is temporarily unavailable. "
            "Please check that Ollama is running and try again."
        ) from error

    except ValueError as error:
        raise ChatbotResponseError(
            "The local AI returned an invalid response."
        ) from error

    answer = (
        data.get("message", {}).get("content", "")
        if isinstance(data, dict)
        else ""
    )

    if not isinstance(answer, str) or not answer.strip():
        raise ChatbotResponseError(
            "The local AI returned an empty response. Please try again."
        )

    return answer.strip()
