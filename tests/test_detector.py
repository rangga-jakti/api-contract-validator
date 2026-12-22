"""Detector rules on small hand-written examples, not the bundled cases."""

from pipeline.orchestrator import run_validation

CLEAN_SPEC = """
openapi: 3.0.0
info: {title: Notes, version: '1'}
paths:
  /notes:
    get:
      parameters:
        - name: limit
          in: query
          required: false
          schema: {type: integer}
      responses:
        '200':
          description: OK
          content:
            application/json:
              schema:
                type: object
                properties:
                  total: {type: integer}
"""

CLEAN_CODE = '''
from fastapi import FastAPI

app = FastAPI()


@app.get("/notes")
def list_notes(limit: int = 10):
    return {"total": 3}
'''


def _types(spec, code):
    result = run_validation("test", spec, code)
    return result, [v["type"] for v in result["violations"]]


def test_clean_pair_has_no_violations():
    result, types = _types(CLEAN_SPEC, CLEAN_CODE)
    assert types == []
    assert result["detected_violation"] is False
    assert result["method"] == "deterministic"


def test_undocumented_and_missing_endpoints():
    code = CLEAN_CODE + '''

@app.get("/internal/metrics")
def metrics():
    return {"uptime": 1}
'''
    _, types = _types(CLEAN_SPEC, code)
    assert types == ["UNDOCUMENTED_ENDPOINT"]

    _, types = _types(CLEAN_SPEC, "from fastapi import FastAPI\napp = FastAPI()\n")
    assert types == ["MISSING_ENDPOINT"]


def test_required_field_optional_in_model():
    spec = """
openapi: 3.0.0
info: {title: T, version: '1'}
paths:
  /signup:
    post:
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [email]
              properties:
                email: {type: string}
      responses:
        '200':
          description: OK
          content:
            application/json:
              schema:
                type: object
                properties:
                  ok: {type: boolean}
"""
    code = '''
from fastapi import FastAPI
from pydantic import BaseModel
from typing import Optional

app = FastAPI()


class Signup(BaseModel):
    email: Optional[str] = None


@app.post("/signup")
def signup(body: Signup):
    return {"ok": True}
'''
    _, types = _types(spec, code)
    assert types == ["MISSING_REQUIRED_PARAM"]


def test_status_code_and_response_field_drift():
    code = CLEAN_CODE.replace('return {"total": 3}', 'return {"count": 3}')
    code = code.replace('@app.get("/notes")', '@app.get("/notes", status_code=202)')
    _, types = _types(CLEAN_SPEC, code)
    assert sorted(types) == ["RESPONSE_FIELD_RENAME", "STATUS_CODE_MISMATCH"]


def test_query_param_name_drift():
    code = CLEAN_CODE.replace("limit: int = 10", "page_size: int = 10")
    _, types = _types(CLEAN_SPEC, code)
    assert types == ["PARAM_NAME_MISMATCH"]


def test_required_header_missing_and_present():
    spec = CLEAN_SPEC.replace(
        "        - name: limit",
        "        - name: X-Api-Key\n          in: header\n          required: true\n"
        "          schema: {type: string}\n        - name: limit",
    )
    _, types = _types(spec, CLEAN_CODE)
    assert types == ["SECURITY_MISSING"]

    code = CLEAN_CODE.replace(
        "def list_notes(limit: int = 10):",
        "def list_notes(limit: int = 10, x_api_key: str = Header(...)):",
    ).replace("from fastapi import FastAPI", "from fastapi import FastAPI, Header")
    _, types = _types(spec, code)
    assert types == []


def test_optional_body_rejected_with_400():
    spec = """
openapi: 3.0.0
info: {title: T, version: '1'}
paths:
  /profile:
    patch:
      requestBody:
        required: false
        content:
          application/json:
            schema:
              type: object
              properties:
                bio: {type: string}
      responses:
        '200':
          description: OK
          content:
            application/json:
              schema:
                type: object
                properties:
                  bio: {type: string}
"""
    code = '''
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional

app = FastAPI()


class Profile(BaseModel):
    bio: Optional[str] = None


@app.patch("/profile")
def update(body: Profile):
    if body.bio is None:
        raise HTTPException(status_code=400, detail="empty")
    return {"bio": body.bio}
'''
    _, types = _types(spec, code)
    assert types == ["BEHAVIOR_CONTRADICTION"]


def test_type_mismatch_literal():
    code = CLEAN_CODE.replace('return {"total": 3}', 'return {"total": "three"}')
    _, types = _types(CLEAN_SPEC, code)
    assert types == ["TYPE_MISMATCH"]


def test_llm_stage_without_key_raises_clear_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    try:
        run_validation("test", CLEAN_SPEC, CLEAN_CODE, use_llm=True)
    except RuntimeError as exc:
        assert "GROQ_API_KEY" in str(exc)
    else:
        raise AssertionError("expected RuntimeError without GROQ_API_KEY")
