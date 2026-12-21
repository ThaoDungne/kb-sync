"""Small local web page for asking the assistant. Run: uvicorn web:app"""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ask import Answer, ask
from uploader import make_client

load_dotenv()
app = FastAPI()


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(Path(__file__).with_name("index.html"))


@app.post("/ask")
def ask_question(body: Question) -> Answer:
    try:
        return ask(make_client(os.environ["API_KEY"]), body.question)
    except Exception:
        logging.exception("Question failed")  # details stay in the server log
        raise HTTPException(502, "The assistant is unavailable. Please try again.")
