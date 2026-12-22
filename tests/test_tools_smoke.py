from tools.code_analyzer import analyze_code
from tools.spec_parser import parse_spec

SPEC = """
openapi: 3.0.0
info:
  title: Users API
  version: 1.0.0
paths:
  /users:
    post:
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required:
                - email
              properties:
                email:
                  type: string
      responses:
        '201':
          description: Created
"""

CODE = '''
from fastapi import FastAPI

app = FastAPI()


@app.post("/users", status_code=201)
def create_user(payload: dict):
    return {"email": payload["email"]}
'''


def test_parse_spec_extracts_endpoint():
    result = parse_spec(SPEC)
    assert len(result["endpoints"]) == 1
    endpoint = result["endpoints"][0]
    assert endpoint["method"] == "POST"
    assert endpoint["path"] == "/users"
    assert endpoint["request_body"]["required_fields"] == ["email"]


def test_analyze_code_extracts_endpoint():
    result = analyze_code(CODE)
    endpoint_paths = {(e["method"], e["path"]) for e in result["endpoints"]}
    assert ("POST", "/users") in endpoint_paths


def test_parse_spec_invalid_yaml():
    result = parse_spec("paths:\n  /users: [unclosed")
    assert result["endpoints"] == []
