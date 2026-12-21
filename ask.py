"""Ask the assistant a question, answered from the File Search store."""

import os
import sys
from dataclasses import dataclass

from dotenv import load_dotenv
from google import genai
from google.genai import types

from uploader import STORE_NAME, make_client

MODEL = "gemini-3.5-flash-lite"
MAX_SOURCES = 3
SYSTEM_PROMPT = """You are OptiBot, the customer-support bot for OptiSigns.com.
• Tone: helpful, factual, concise.
• Only answer using the uploaded docs.
• Max 5 bullet points; else link to the doc.
• Cite up to 3 "Article URL:" lines per reply."""


@dataclass
class Answer:
    text: str
    sources: list[str]  # URLs of the articles the answer was retrieved from


def ask(client: genai.Client, question: str) -> Answer:
    search = types.FileSearch(file_search_store_names=[_find_store(client)])
    response = client.models.generate_content(
        model=MODEL,
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT, tools=[types.Tool(file_search=search)]
        ),
    )
    return Answer(response.text or "", _source_urls(response))


def _find_store(client: genai.Client) -> str:
    for store in client.file_search_stores.list():
        if store.display_name == STORE_NAME:
            return store.name
    raise RuntimeError(f"Store '{STORE_NAME}' not found. Run main.py first.")


def _source_urls(response: types.GenerateContentResponse) -> list[str]:
    """Read the article URLs that uploader.py saved as document metadata."""
    grounding = response.candidates[0].grounding_metadata if response.candidates else None
    urls = []
    for chunk in (grounding.grounding_chunks if grounding else None) or []:
        context = chunk.retrieved_context
        for item in (context.custom_metadata if context else None) or []:
            if item.key == "url" and item.string_value not in urls:
                urls.append(item.string_value)
    return urls[:MAX_SOURCES]


if __name__ == "__main__":
    load_dotenv()
    answer = ask(make_client(os.environ["API_KEY"]), " ".join(sys.argv[1:]))
    print(answer.text, *[f"Source: {url}" for url in answer.sources], sep="\n")
