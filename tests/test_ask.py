from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from google.genai import types

import ask
import web


def fake_client(urls, stores=("kb-sync",)):
    chunks = [
        {"retrieved_context": {"custom_metadata": [{"key": "url", "string_value": u}]}}
        for u in urls
    ]
    response = types.GenerateContentResponse.model_validate(
        {
            "candidates": [
                {
                    "content": {"parts": [{"text": "Hello"}]},
                    "grounding_metadata": {"grounding_chunks": chunks},
                }
            ]
        }
    )
    return SimpleNamespace(
        file_search_stores=SimpleNamespace(
            list=lambda: [types.FileSearchStore(name="s/1", display_name=n) for n in stores]
        ),
        models=SimpleNamespace(generate_content=lambda **kwargs: response),
    )


def test_answer_has_at_most_three_unique_sources():
    answer = ask.ask(fake_client(["a", "a", "b", "c", "d"]), "Hi")
    assert answer == ask.Answer("Hello", ["a", "b", "c"])


def test_missing_store_is_reported():
    with pytest.raises(RuntimeError, match="Run main.py first"):
        ask.ask(fake_client([], stores=()), "Hi")


def test_endpoint_hides_error_details(monkeypatch):
    def fail(client, question):
        raise RuntimeError("secret detail")

    monkeypatch.setenv("API_KEY", "x")
    monkeypatch.setattr(web, "ask", fail)
    with pytest.raises(HTTPException) as error:
        web.ask_question(web.Question(question="Hi"))
    assert error.value.status_code == 502
    assert "secret" not in error.value.detail
