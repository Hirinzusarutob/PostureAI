import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types


# Load API credentials from the project's local .env file.
ENV_FILE = Path(__file__).resolve().parent / ".env"
load_dotenv(ENV_FILE)


DEFAULT_MODEL = "gemini-3.8-flash"
REQUEST_TIMEOUT_SECONDS = 45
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
    """Base exception for chatbot failures."""


class ChatbotUnavailableError(ChatbotError):
    """Raised when the Gemini service is unavailable."""


class ChatbotResponseError(ChatbotError):
    """Raised when Gemini returns an unusable response."""


def get_api_key():
    return os.environ.get("GEMINI_API_KEY", "").strip()


def get_model_name():
    return (
        os.environ.get("POSTUREAI_GEMINI_MODEL", DEFAULT_MODEL).strip()
        or DEFAULT_MODEL
    )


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

    api_key = get_api_key()

    if not api_key:
        raise ChatbotUnavailableError(
            "The chatbot is not configured yet. Please contact the administrator."
        )

    contents = []

    if conversation_history:
        for item in conversation_history[-12:]:
            if not isinstance(item, dict):
                continue

            role = item.get("role")
            content = item.get("message") or item.get("content")

            if role not in ("user", "assistant", "model"):
                continue

            if not isinstance(content, str) or not content.strip():
                continue

            contents.append(
                types.Content(
                    role="model" if role == "assistant" else role,
                    parts=[types.Part.from_text(text=content[:6000])]
                )
            )

    contents.append(
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=message)]
        )
    )

    client = None

    try:
        client = genai.Client(api_key=api_key)

        response = client.models.generate_content(
            model=get_model_name(),
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=build_system_prompt(user_context),
                thinking_config=types.ThinkingConfig(thinking_level="LOW"),
                max_output_tokens=400
            )
        )

        answer = response.text

    except Exception as error:
        error_message = str(error).lower()

        if any(term in error_message for term in (
            "api key",
            "permission denied",
            "unauthenticated",
            "invalid argument",
            "not found",
            "quota",
            "resource_exhausted"
        )):
            raise ChatbotUnavailableError(
                "Gemini could not process the request. "
                "Check the API key, model configuration, and API quota."
            ) from error

        raise ChatbotUnavailableError(
            "The AI service is temporarily unavailable. Please try again."
        ) from error

    finally:
        if client is not None:
            client.close()

    if not isinstance(answer, str) or not answer.strip():
        raise ChatbotResponseError(
            "The AI returned an empty response. Please try again."
        )

    return answer.strip()

