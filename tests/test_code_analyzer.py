from tools.code_analyzer import analyze_code, format_code_summary

CODE = '''
from fastapi import APIRouter, FastAPI, Header, HTTPException, status
from pydantic import BaseModel
from typing import Annotated, Optional
from enum import Enum

app = FastAPI()
router = APIRouter(prefix="/api")


class CreateItem(BaseModel):
    name: str
    note: Optional[str] = None


class Level(str, Enum):
    LOW = "low"
    HIGH = "high"


def _check(payload):
    if not payload.name:
        raise HTTPException(status_code=400, detail="empty")


@app.post("/items", status_code=status.HTTP_201_CREATED)
async def create_item(body: CreateItem, x_token: Annotated[str, Header()] = ""):
    _check(body)
    return {"id": 1, "name": body.name, "level": Level.LOW.value}


@router.get("/things")
def list_things(limit: int = 10):
    return {"items": [{"label": "a"}]}
'''


def test_analyze_code_endpoints_and_status_constant():
    result = analyze_code(CODE)
    by_path = {e["path"]: e for e in result["endpoints"]}
    assert by_path["/items"]["declared_status_code"] == 201
    assert by_path["/items"]["method"] == "POST"


def test_analyze_code_router_prefix_applied():
    result = analyze_code(CODE)
    assert "GET /api/things" in result["endpoint_paths"]


def test_analyze_code_pydantic_model_fields():
    model = analyze_code(CODE)["models"]["CreateItem"]
    assert model["required_fields"] == ["name"]
    assert model["optional_fields"] == ["note"]


def test_analyze_code_header_and_body_params():
    endpoint = analyze_code(CODE)["endpoints"][0]
    assert endpoint["params"]["body_model"] == "CreateItem"
    assert endpoint["params"]["header_params"] == ["x_token"]


def test_analyze_code_helper_http_exceptions():
    endpoint = analyze_code(CODE)["endpoints"][0]
    codes = [e["status_code"] for e in endpoint["helper_http_exceptions"]]
    assert codes == [400]


def test_analyze_code_enum_values_and_fields():
    result = analyze_code(CODE)
    assert sorted(result["enum_string_values"]) == ["high", "low"]
    assert result["enum_value_fields"] == ["level"]
    assert result["return_literal_types"]["level"] == "str"
    assert result["return_literal_types"]["id"] == "int"


def test_analyze_code_nested_return_keys():
    result = analyze_code(CODE)
    assert "label" in result["all_return_keys"]
    assert "items" in result["all_return_keys"]


def test_analyze_code_syntax_error_shape():
    result = analyze_code("def broken(:\n")
    assert result["endpoints"] == []
    assert result["error"]
    assert result["endpoint_paths"] == []


def test_analyze_code_plain_str_class_is_not_enum():
    result = analyze_code('class Label(str):\n    value = "x"\n')
    assert result["enum_string_values"] == []


def test_format_code_summary_mentions_model():
    summary = format_code_summary(analyze_code(CODE))
    assert "CreateItem" in summary
    assert "POST /items" in summary
