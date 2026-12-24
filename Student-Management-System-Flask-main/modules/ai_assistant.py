import os
import requests

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")


def ask_groq_student_assistant(question: str, students: list[dict]) -> dict:
    """
    Query Groq Chat Completions (openai/gpt-oss-120b) with compact live student context.
    Reads GROQ_API_KEY from environment variables.
    """
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        return {
            "ok": False,
            "error": "GROQ_API_KEY is not configured. Set it in .env locally or in Render Environment Variables.",
        }

    # Build compact, privacy-safe summary of up to 60 student records for context
    lines = []
    for s in students[:60]:
        lines.append(
            f"- {s.get('name')} | USN: {s.get('usn')} | Class: {s.get('class_name') or '-'} | "
            f"Branch: {s.get('branch') or '-'} | Dept: {s.get('department')} | Sem: {s.get('semester')} | "
            f"Gender: {s.get('gender')} | City: {s.get('city')} | Academic: {s.get('academic_details') or '-'}"
        )
    context_block = "\n".join(lines) if lines else "No student records in database."

    payload = {
        "model": DEFAULT_GROQ_MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are the Smart AI Student Information Assistant. "
                    "Answer concisely and accurately using ONLY the provided student database records. "
                    "If the answer is not in the records, say so clearly.\n\n"
                    f"Total Students in Database: {len(students)}\n"
                    f"Student Records:\n{context_block}"
                ),
            },
            {"role": "user", "content": question.strip()},
        ],
        "temperature": 0.2,
        "max_tokens": 1500,
    }

    try:
        resp = requests.post(
            GROQ_API_URL,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            json=payload,
            timeout=25,
        )
        data = resp.json()
        if resp.status_code != 200:
            err_msg = data.get("error", {}).get("message", resp.text)
            return {"ok": False, "error": f"Groq API error ({resp.status_code}): {err_msg}"}

        msg = data["choices"][0]["message"]
        answer = (msg.get("content") or msg.get("reasoning") or "").strip()
        return {"ok": True, "answer": answer, "model": data.get("model", DEFAULT_GROQ_MODEL)}
    except Exception as exc:
        return {"ok": False, "error": f"Failed to reach Groq API: {str(exc)}"}
