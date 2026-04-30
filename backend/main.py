from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
import ollama
import base64
import traceback

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

class ChatMessage(BaseModel):
    role: str
    content: str

class QuestionRequest(BaseModel):
    question: str
    language: str
    subject: str
    grade: int
    difficulty: str = "medium"
    history: Optional[List[ChatMessage]] = []

CULTURAL_CONTEXTS = {
    "marathi": {
        "math": "Use examples from Maharashtra like shetkari (farmer), bazar, poli making, sugarcane farming",
        "science": "Use examples from Western Ghats, monsoon, local plants like tulsi, neem, mango",
        "history": "Reference Chhatrapati Shivaji Maharaj, Maratha empire, local forts",
    },
    "hindi": {
        "math": "Use examples from local bazaar, chai shop, cricket scoring",
        "science": "Use examples from Ganga river, local crops like wheat and rice",
        "history": "Reference freedom struggle, local heroes like Bhagat Singh, Gandhi",
    },
    "tamil": {
        "math": "Use examples from local market, rice farming, temple architecture",
        "science": "Use examples from coastal fishing, monsoon, local plants like neem and banana",
        "history": "Reference Chola empire, Thiruvalluvar, local traditions",
    },
    "telugu": {
        "math": "Use examples from local farming, Rythu bazaar, market trading",
        "science": "Use examples from Krishna and Godavari rivers, local crops like cotton and chilli",
        "history": "Reference Kakatiya dynasty, Vijayanagara empire, local traditions",
    },
    "bengali": {
        "math": "Use examples from local haat bazaar, mustard farming, fish market",
        "science": "Use examples from Sundarbans, Ganga delta, local plants like jute and rice",
        "history": "Reference Rabindranath Tagore, freedom struggle, local heroes",
    },
    "kannada": {
        "math": "Use examples from local market, silk farming, coffee plantation",
        "science": "Use examples from Western Ghats, Cauvery river, local plants",
        "history": "Reference Vijayanagara empire, Tipu Sultan, Kannada saints",
    },
    "gujarati": {
        "math": "Use examples from local vyapaar (trade), diamond industry, kite festival",
        "science": "Use examples from Rann of Kutch, local crops like groundnut and cotton",
        "history": "Reference Sardar Patel, Gandhi, Somnath temple, local traditions",
    },
    "punjabi": {
        "math": "Use examples from wheat farming, mandi trading, dairy farming",
        "science": "Use examples from Punjab rivers, local crops like wheat and sugarcane",
        "history": "Reference Sikh Gurus, Jallianwala Bagh, local heroes",
    },
}

def sanitize(text: str) -> str:
    # Strip only — no html.escape, which corrupts AI prompts
    return str(text).strip()[:1000]

GRADE_APPROACH = {
    1: "Use very simple one-line sentences. Use toys, animals, and home examples.",
    2: "Use simple sentences. Use stories with familiar characters like farmers, shopkeepers.",
    3: "Use short paragraphs. Relate to school, family, and village life.",
    4: "Use 2-3 paragraphs. Include simple real-world problems like buying vegetables.",
    5: "Explain with cause and effect. Use examples from local news, sports, and nature.",
    6: "Use logical reasoning. Connect concepts to real-life situations.",
    7: "Introduce abstract thinking with concrete anchors. Use local industry examples.",
    8: "Use analytical explanation. Connect to real-world applications.",
}

def get_grade_approach(grade: int) -> str:
    return GRADE_APPROACH.get(grade, "Use age-appropriate examples relevant to daily life.")

@app.post("/ask")
async def ask_tutor(request: QuestionRequest):
    print(f"[ASK] {request.question[:50]} | lang={request.language} | grade={request.grade}")
    cultural_context = CULTURAL_CONTEXTS.get(request.language.lower(), {}).get(request.subject.lower(), "Use locally relevant examples")

    history_text = ""
    if request.history:
        parts = ["\n\nConversation so far:\n"]
        for msg in request.history[-6:]:  # only last 6 messages to save tokens
            role_label = "Tutor" if msg.role == "assistant" else "Student"
            parts.append(f"{role_label}: {sanitize(msg.content)[:300]}\n")
        parts.append("\n")
        history_text = "".join(parts)

    prompt = f"""You are a friendly school tutor for grade {request.grade} students. Respond ONLY in {request.language}. Only help with school subjects (math, science, history, geography, english).

{get_grade_approach(request.grade)}
Cultural context: {cultural_context}
{history_text}
IMPORTANT: Always finish your answer completely. Never stop mid-sentence. Keep answer under 6 lines.

Student: {sanitize(request.question)}

Tutor:"""

    try:
        response = ollama.chat(
            model="gemma4:e4b",
            messages=[{"role": "user", "content": prompt}],
            options={"num_predict": 800, "temperature": 0.7}
        )
        return {"answer": response.message.content, "language": request.language, "subject": request.subject}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/ask-image")
async def ask_with_image(
    image: UploadFile = File(...),
    language: str = Form(...),
    subject: str = Form(...),
    grade: int = Form(...),
    question: str = Form(default="Explain this image")
):
    try:
        image_bytes = await image.read()
        image_base64 = base64.b64encode(image_bytes).decode("utf-8")
        cultural_context = CULTURAL_CONTEXTS.get(language.lower(), {}).get(subject.lower(), "Use locally relevant examples")
        prompt = f"""You are a school teacher for grade {grade}. Respond ONLY in {language}.
Look at this image carefully and explain what you see.
{get_grade_approach(grade)}
Cultural context: {cultural_context}
Question: {sanitize(question)}
Keep answer under 8 lines. Always finish completely."""

        response = ollama.chat(
            model="gemma4:e4b",
            messages=[{"role": "user", "content": prompt, "images": [image_base64]}],
            options={"num_predict": 600}
        )
        return {"answer": response.message.content, "language": language, "subject": subject}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/quiz")
async def generate_quiz(request: QuestionRequest):
    try:
        difficulty_instruction = {
            "easy": "Simple recall questions.",
            "medium": "Mix of recall and application.",
            "hard": "Deep understanding and application."
        }.get(request.difficulty, "Mix of recall and application.")

        topic = sanitize(request.question)[:150] if request.question.strip() else sanitize(request.subject)

        prompt = f"""Generate exactly 3 MCQ questions for grade {request.grade} {sanitize(request.subject)} in {sanitize(request.language)} language.
Topic: {topic}
Difficulty: {request.difficulty} - {difficulty_instruction}

Use EXACTLY this format, nothing else:
Q1: [question]
A) [option]
B) [option]
C) [option]
D) [option]
Answer: [A/B/C/D]

Q2: [question]
A) [option]
B) [option]
C) [option]
D) [option]
Answer: [A/B/C/D]

Q3: [question]
A) [option]
B) [option]
C) [option]
D) [option]
Answer: [A/B/C/D]

DO NOT bold, highlight, or mark the correct answer in the options. Only put the correct letter after Answer:"""

        response = ollama.chat(
            model="gemma4:e4b",
            messages=[{"role": "user", "content": prompt}],
            options={"num_predict": 800, "temperature": 0.5}
        )
        return {"quiz": response.message.content, "language": request.language}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/lesson-of-day")
async def lesson_of_day(request: QuestionRequest):
    try:
        prompt = f"""You are a fun teacher for grade {request.grade}.
Write a short Lesson of the Day for {sanitize(request.subject)} in {sanitize(request.language)} language.
- 3-4 sentences max
- Use a local real-life example
- 1-2 emojis
- End with one curious question
- NEVER exceed 6 lines"""

        response = ollama.chat(
            model="gemma4:e4b",
            messages=[{"role": "user", "content": prompt}],
            options={"num_predict": 200}
        )
        return {"lesson": response.message.content, "subject": request.subject}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/flashcards")
async def generate_flashcards(request: QuestionRequest):
    try:
        prompt = f"""Generate exactly 5 flashcards for grade {request.grade} {sanitize(request.subject)} in {sanitize(request.language)} language.

Write ONLY this, nothing else:
FRONT: [question]
BACK: [answer]

FRONT: [question]
BACK: [answer]

FRONT: [question]
BACK: [answer]

FRONT: [question]
BACK: [answer]

FRONT: [question]
BACK: [answer]

Start immediately with FRONT:"""

        response = ollama.chat(
            model="gemma4:e4b",
            messages=[{"role": "user", "content": prompt}],
            options={"num_predict": 600}
        )
        return {"flashcards": response.message.content}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/hint")
async def get_hint(request: QuestionRequest):
    try:
        prompt = f"""Give ONE short hint in {sanitize(request.language)} for this grade {request.grade} question: {sanitize(request.question)}
Do NOT give the answer. One sentence only."""

        for _ in range(3):  # retry up to 3 times if empty
            response = ollama.chat(
                model="gemma4:e4b",
                messages=[{"role": "user", "content": prompt}],
                options={"num_predict": 150}
            )
            content = response.message.content.strip()
            if content:
                return {"hint": content}
        return {"hint": "Think carefully about what you already know about this topic!"}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/explain")
async def explain_answer(request: QuestionRequest):
    try:
        prompt = f"""A grade {request.grade} student got this wrong: {sanitize(request.question)}
Give a simple 2-3 line explanation in {sanitize(request.language)}. Be encouraging."""

        for _ in range(3):
            response = ollama.chat(
                model="gemma4:e4b",
                messages=[{"role": "user", "content": prompt}],
                options={"num_predict": 150}
            )
            content = response.message.content.strip()
            if content:
                return {"explanation": content}
        return {"explanation": "Don't worry! Review this topic again and you'll get it next time! 💪"}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health():
    return {"status": "NativeMinds AI is running!", "model": "gemma4:e4b"}
