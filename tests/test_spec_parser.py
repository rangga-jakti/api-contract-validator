from tools.spec_parser import format_contract_summary, parse_spec

SPEC = """
openapi: 3.0.0
info:
  title: Users API
  version: 1.0.0
paths:
  /users/{user_id}:
    parameters:
      - name: user_id
        in: path
        required: true
        schema:
          type: integer
    get:
      parameters:
        - name: verbose
          in: query
          required: false
          schema:
            type: boolean
        - name: X-Trace-Id
          in: header
          required: true
          schema:
            type: string
      responses:
        '200':
          description: OK
          content:
            application/json:
              schema:
                type: object
                properties:
                  id:
                    type: integer
                  profile:
                    type: object
                    properties:
                      display_name:
                        type: string
                  tags:
                    type: array
                    items:
                      type: object
                      properties:
                        label:
                          type: string
"""


def test_parse_spec_extracts_params_and_nested_fields():
    result = parse_spec(SPEC)
    assert result["endpoint_paths"] == ["GET /users/{user_id}"]
    endpoint = result["endpoints"][0]
    assert endpoint["path_params"][0]["name"] == "user_id"
    assert endpoint["query_params"][0]["name"] == "verbose"
    assert endpoint["header_params"][0]["required"] is True
    fields = endpoint["responses"]["200"]["fields"]
    assert fields["profile.display_name"]["type"] == "string"
    assert fields["tags[].label"]["type"] == "string"


def test_parse_spec_request_body_required_and_optional():
    spec = """
openapi: 3.0.0
info: {title: T, version: '1'}
paths:
  /items:
    post:
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              required: [name]
              properties:
                name: {type: string}
                note: {type: string}
      responses:
        '201': {description: Created}
"""
    endpoint = parse_spec(spec)["endpoints"][0]
    assert endpoint["request_body"]["required"] is True
    assert endpoint["request_body"]["required_fields"] == ["name"]
    assert endpoint["request_body"]["optional_fields"] == ["note"]


def test_parse_spec_resolves_local_refs():
    spec = """
openapi: 3.0.0
info: {title: T, version: '1'}
paths:
  /items:
    post:
      requestBody:
        required: true
        content:
          application/json:
            schema:
              $ref: '#/components/schemas/ItemIn'
      responses:
        '200':
          description: OK
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/ItemOut'
components:
  schemas:
    ItemIn:
      type: object
      required: [name]
      properties:
        name: {type: string}
    ItemOut:
      type: object
      properties:
        name: {type: string}
"""
    endpoint = parse_spec(spec)["endpoints"][0]
    assert endpoint["request_body"]["required_fields"] == ["name"]
    assert "name" in endpoint["responses"]["200"]["fields"]


def test_parse_spec_empty_and_wrong_shape_do_not_crash():
    for content in ("", "- just\n- a list\n", "paths:\n  /x:\n"):
        result = parse_spec(content)
        assert result["endpoints"] == [] or result["endpoint_paths"] == []
        assert "endpoint_paths" in result


def test_parse_spec_invalid_yaml_reports_error():
    result = parse_spec("paths:\n  /users: [unclosed")
    assert result["endpoints"] == []
    assert result["error"]


def test_format_contract_summary_mentions_endpoint():
    summary = format_contract_summary(parse_spec(SPEC))
    assert "GET /users/{user_id}" in summary
    assert "X-Trace-Id" in summary
