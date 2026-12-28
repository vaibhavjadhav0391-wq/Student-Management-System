import os
from collections import Counter
import requests

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
DEFAULT_GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")


def _build_student_context(students: list[dict]) -> str:
    """Build compact live aggregate stats + sample student rows for LLM context."""
    dept_counts = dict(Counter((s.get("department") or "Unknown") for s in students))
    class_counts = dict(Counter((s.get("class_name") or "Unknown") for s in students))
    gender_counts = dict(Counter((s.get("gender") or "Unknown") for s in students))

    lines = []
    for s in students[:80]:
        lines.append(
            f"- {s.get('name')} | Enrol: {s.get('usn')} | Class: {s.get('class_name') or '-'} | "
            f"Dept: {s.get('department')} | Sem: {s.get('semester')} | Sec: {s.get('section')} | "
            f"Gender: {s.get('gender')} | Mobile: {s.get('phone') or '-'} | Email: {s.get('email') or '-'}"
        )

    return (
        "You are the Smart AI Student Information Assistant for Shreeyash Polytechnic. "
        "Answer clearly and concisely using ONLY the live student database summary and records below. "
        "Format your response neatly using short headings, bullet points, or a markdown table when helpful.\n\n"
        f"Total Students: {len(students)}\n"
        f"By Department: {dept_counts}\n"
        f"By Class/Year: {class_counts}\n"
        f"By Gender: {gender_counts}\n\n"
        f"Sample Student Records (first 80 of {len(students)}):\n" + "\n".join(lines)
    )


def _ask_groq(question: str, system_prompt: str) -> dict:
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        return {"ok": False, "error": "GROQ_API_KEY not set"}

    payload = {
        "model": DEFAULT_GROQ_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": question},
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
            timeout=20,
        )
        data = resp.json()
        if resp.status_code != 200:
            err_msg = data.get("error", {}).get("message", resp.text)
            return {"ok": False, "error": f"Groq ({resp.status_code}): {err_msg}"}

        msg = data["choices"][0]["message"]
        answer = (msg.get("content") or msg.get("reasoning") or "").strip()
        if not answer:
            return {"ok": False, "error": "Groq returned an empty response"}
        return {"ok": True, "answer": answer, "model": f"Groq ({data.get('model', DEFAULT_GROQ_MODEL)})"}
    except Exception as exc:
        return {"ok": False, "error": f"Groq error: {str(exc)}"}


def _ask_gemini(question: str, system_prompt: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {"ok": False, "error": "GEMINI_API_KEY not set"}

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{DEFAULT_GEMINI_MODEL}:generateContent?key={api_key}"
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": question}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 1024},
    }
    try:
        resp = requests.post(url, json=payload, timeout=20)
        data = resp.json()
        if resp.status_code != 200:
            err_msg = data.get("error", {}).get("message", resp.text)
            return {"ok": False, "error": f"Gemini ({resp.status_code}): {err_msg}"}

        candidates = data.get("candidates") or []
        parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
        answer = "".join(p.get("text", "") for p in parts).strip()
        if not answer:
            return {"ok": False, "error": "Gemini returned an empty response"}
        return {"ok": True, "answer": answer, "model": f"Gemini ({DEFAULT_GEMINI_MODEL})"}
    except Exception as exc:
        return {"ok": False, "error": f"Gemini error: {str(exc)}"}


def ask_groq_student_assistant(question: str, students: list[dict]) -> dict:
    """
    Query Groq first; if Groq quota/rate-limit/key fails, automatically fall back to Gemini.
    """
    system_prompt = _build_student_context(students)
    clean_q = question.strip()

    groq_res = _ask_groq(clean_q, system_prompt)
    if groq_res.get("ok"):
        return groq_res

    gemini_res = _ask_gemini(clean_q, system_prompt)
    if gemini_res.get("ok"):
        return gemini_res

    return {
        "ok": False,
        "error": f"{groq_res.get('error')} | Fallback: {gemini_res.get('error')}",
    }
