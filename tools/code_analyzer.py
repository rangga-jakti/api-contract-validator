"""
Code analyzer.

Uses the Python ``ast`` module to extract endpoint definitions from
FastAPI-style service code. The code is never executed; this is pure
static analysis, so it is safe to run on untrusted source files.
"""

import ast
import re


HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head"}

# Names that are framework plumbing, never request body models.
NON_BODY_TYPES = {
    "int", "str", "float", "bool", "dict", "list", "Any", "unknown",
    "Request", "Response", "BackgroundTasks", "UploadFile",
}

STATUS_CONSTANTS = {
    "HTTP_200_OK": 200,
    "HTTP_201_CREATED": 201,
    "HTTP_202_ACCEPTED": 202,
    "HTTP_204_NO_CONTENT": 204,
    "HTTP_400_BAD_REQUEST": 400,
    "HTTP_401_UNAUTHORIZED": 401,
    "HTTP_403_FORBIDDEN": 403,
    "HTTP_404_NOT_FOUND": 404,
    "HTTP_409_CONFLICT": 409,
    "HTTP_422_UNPROCESSABLE_ENTITY": 422,
    "HTTP_500_INTERNAL_SERVER_ERROR": 500,
}


def analyze_code(code_content: str) -> dict:
    """
    Parse FastAPI-style Python code and extract structured facts:
    endpoints, Pydantic models, return fields, raised HTTP exceptions
    (including one level of helper-function calls), and string enum
    values. On a syntax error the result carries an ``error`` message
    and empty collections, in the same shape as a successful result.
    """
    try:
        tree = ast.parse(code_content)
    except SyntaxError as exc:
        return {
            "error": f"Syntax error in code: {exc}",
            "endpoints": [],
            "models": {},
            "module_variables": {},
            "all_return_keys": [],
            "all_http_exceptions": [],
            "enum_string_values": [],
            "enum_value_fields": [],
            "return_literal_types": {},
            "endpoint_paths": [],
        }

    analyzer = _FastAPIAnalyzer(_router_prefixes(tree))
    analyzer.visit(tree)

    module_vars = _extract_module_variables(tree)
    all_return_keys = _extract_all_return_dict_keys(tree)
    function_exceptions = _function_http_exceptions(tree)

    for ep in analyzer.endpoints:
        ep["module_var_fields"] = (
            _all_module_var_fields(module_vars) if not ep["return_fields"] else []
        )
        ep["all_module_return_keys"] = sorted(all_return_keys)
        helper_codes = []
        for called in ep["called_functions"]:
            helper_codes.extend(function_exceptions.get(called, []))
        ep["helper_http_exceptions"] = helper_codes

    return {
        "endpoints": analyzer.endpoints,
        "models": analyzer.models,
        "module_variables": module_vars,
        "all_return_keys": sorted(all_return_keys),
        "all_http_exceptions": _extract_all_http_exceptions(tree),
        "enum_string_values": _extract_enum_string_values(tree),
        "enum_value_fields": sorted(_extract_enum_value_fields(tree)),
        "return_literal_types": _extract_return_literal_types(tree),
        "endpoint_paths": [
            f"{e['method']} {e['path']}" for e in analyzer.endpoints
        ],
    }


def _router_prefixes(tree) -> dict:
    """Map variable names to APIRouter prefixes, e.g. router -> /api."""
    prefixes = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            func = node.value.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if name != "APIRouter":
                continue
            prefix = ""
            for kw in node.value.keywords:
                if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                    prefix = str(kw.value.value)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    prefixes[target.id] = prefix
    return prefixes


def _dict_keys(node) -> set:
    """All string keys in a dict literal, including nested dicts."""
    keys = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Dict):
            for key in child.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    keys.add(key.value)
    return keys


def _extract_all_return_dict_keys(tree) -> set:
    """Dict keys returned anywhere in the module, helpers included."""
    keys = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict):
            keys.update(_dict_keys(node.value))
    return keys


def _status_code_from_call(call) -> int | None:
    for kw in call.keywords:
        if kw.arg == "status_code":
            return _status_code_value(kw.value)
    if call.args:
        return _status_code_value(call.args[0])
    return None


def _status_code_value(node) -> int | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    if isinstance(node, ast.Attribute):
        return STATUS_CONSTANTS.get(node.attr)
    if isinstance(node, ast.Name):
        return STATUS_CONSTANTS.get(node.id)
    return None


def _http_exceptions_in(node) -> list:
    exceptions = []
    for child in ast.walk(node):
        if isinstance(child, ast.Raise) and isinstance(child.exc, ast.Call):
            func = child.exc.func
            func_name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if func_name == "HTTPException":
                exceptions.append(
                    {"type": func_name, "status_code": _status_code_from_call(child.exc)}
                )
    return exceptions


def _extract_all_http_exceptions(tree) -> list:
    return _http_exceptions_in(tree)


def _function_http_exceptions(tree) -> dict:
    """Map each top-level function name to the HTTPExceptions it raises."""
    result = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            result[node.name] = _http_exceptions_in(node)
    return result


def _extract_enum_string_values(tree) -> list:
    """String values from Enum classes (a plain ``str`` subclass is not one)."""
    values = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        bases = [
            b.id if isinstance(b, ast.Name) else getattr(b, "attr", "")
            for b in node.bases
        ]
        if "Enum" not in bases:
            continue
        for item in node.body:
            if isinstance(item, ast.Assign) and isinstance(item.value, ast.Constant):
                if isinstance(item.value.value, str):
                    values.append(item.value.value)
    return values


def _extract_enum_value_fields(tree) -> set:
    """
    Dict keys whose value is ``something.value``, the usual way a string
    enum member is serialized into a response dict.
    """
    fields = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if (
                    isinstance(key, ast.Constant)
                    and isinstance(key.value, str)
                    and isinstance(value, ast.Attribute)
                    and value.attr == "value"
                ):
                    fields.add(key.value)
    return fields


def _extract_return_literal_types(tree) -> dict:
    """Map returned dict keys to the type of a literal value, when known."""
    literal_types = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict):
            for key, value in zip(node.value.keys, node.value.values):
                if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                    continue
                if isinstance(value, ast.Constant) and value.value is not None:
                    literal_types[key.value] = type(value.value).__name__
                elif isinstance(value, ast.Attribute) and value.attr == "value":
                    literal_types[key.value] = "str"
    return literal_types


def _extract_module_variables(tree) -> dict:
    """Module-level list/dict constants and the keys they carry."""
    vars_found = {}
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    fields = _keys_from_value(node.value)
                    if fields:
                        vars_found[target.id] = sorted(fields)
    return vars_found


def _keys_from_value(node) -> set:
    if isinstance(node, ast.Dict):
        return _dict_keys(node)
    if isinstance(node, (ast.List, ast.Tuple)) and node.elts:
        keys = set()
        for elt in node.elts:
            if isinstance(elt, ast.Dict):
                keys.update(_dict_keys(elt))
        return keys
    if isinstance(node, ast.ListComp) and isinstance(node.elt, ast.Dict):
        return _dict_keys(node.elt)
    return set()


def _all_module_var_fields(module_vars: dict) -> list:
    fields = set()
    for var_fields in module_vars.values():
        fields.update(var_fields)
    return sorted(fields)


class _FastAPIAnalyzer(ast.NodeVisitor):
    """AST visitor that extracts FastAPI endpoints and Pydantic models."""

    def __init__(self, router_prefixes=None):
        self.endpoints = []
        self.models = {}
        self.router_prefixes = router_prefixes or {}

    def visit_ClassDef(self, node):
        base_names = [
            b.id if isinstance(b, ast.Name) else getattr(b, "attr", "")
            for b in node.bases
        ]
        if "BaseModel" in base_names:
            fields = {}
            for item in node.body:
                if not isinstance(item, ast.AnnAssign):
                    continue
                if not isinstance(item.target, ast.Name):
                    continue
                field_name = item.target.id
                type_str = _ast_type_to_str(item.annotation)
                has_default = item.value is not None
                is_optional = (
                    "Optional" in type_str or "None" in type_str or has_default
                )
                fields[field_name] = {
                    "type": type_str,
                    "required": not is_optional,
                    "has_default": has_default,
                    "default": _ast_value_to_str(item.value) if has_default else None,
                }
            self.models[node.name] = {
                "fields": fields,
                "required_fields": [n for n, f in fields.items() if f["required"]],
                "optional_fields": [n for n, f in fields.items() if not f["required"]],
            }
        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        self._maybe_endpoint(node)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node):
        self._maybe_endpoint(node)
        self.generic_visit(node)

    def _maybe_endpoint(self, node):
        for decorator in node.decorator_list:
            info = self._extract_route(decorator, node)
            if info:
                self.endpoints.append(info)

    def _extract_route(self, decorator, func_node):
        if not isinstance(decorator, ast.Call):
            return None
        func = decorator.func
        if not isinstance(func, ast.Attribute) or func.attr not in HTTP_METHODS:
            return None
        if not decorator.args or not isinstance(decorator.args[0], ast.Constant):
            return None
        path = decorator.args[0].value
        if not isinstance(path, str):
            return None

        owner = func.value.id if isinstance(func.value, ast.Name) else ""
        prefix = self.router_prefixes.get(owner, "")
        if prefix and not path.startswith(prefix):
            path = prefix.rstrip("/") + "/" + path.lstrip("/")

        declared_status = None
        for kw in decorator.keywords:
            if kw.arg == "status_code":
                declared_status = _status_code_value(kw.value)
        if declared_status is None:
            declared_status = 200  # FastAPI default for every method

        return {
            "method": func.attr.upper(),
            "path": path,
            "function_name": func_node.name,
            "declared_status_code": declared_status,
            "params": _extract_function_params(func_node, path),
            "return_fields": sorted(_return_fields(func_node)),
            "http_exceptions": _http_exceptions_in(func_node),
            "called_functions": _called_function_names(func_node),
        }


def _called_function_names(func_node) -> list:
    names = []
    for node in ast.walk(func_node):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id != func_node.name and node.func.id not in names:
                names.append(node.func.id)
    return names


def _return_fields(func_node) -> set:
    fields = set()
    for node in ast.walk(func_node):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict):
            fields.update(_dict_keys(node.value))
    return fields


def _extract_function_params(func_node, path: str) -> dict:
    """Extract handler parameters: path, query, header, and body model."""
    path_param_names = set(re.findall(r"\{(\w+)\}", path))
    defaults = {}
    args = func_node.args.args
    default_values = func_node.args.defaults
    for arg, default in zip(args[len(args) - len(default_values):], default_values):
        defaults[arg.arg] = default

    params = {
        "path_params": [],
        "query_params": [],
        "body_model": None,
        "header_params": [],
        "all_args": [],
    }
    for arg in args:
        if arg.arg in ("self", "cls"):
            continue
        type_str = _ast_type_to_str(arg.annotation) if arg.annotation else "unknown"
        params["all_args"].append({"name": arg.arg, "type": type_str})

        if arg.arg in path_param_names:
            params["path_params"].append(arg.arg)
            continue
        if _is_header_param(arg, defaults.get(arg.arg)):
            params["header_params"].append(arg.arg)
            continue
        base_type = type_str.split("[")[0].split("|")[0].strip()
        if base_type not in NON_BODY_TYPES and "Optional" not in type_str:
            if params["body_model"] is None:
                params["body_model"] = base_type
            continue
        if base_type in ("int", "str", "float", "bool"):
            params["query_params"].append(arg.arg)

    return params


def _is_header_param(arg, default) -> bool:
    """True for ``x: str = Header(...)`` and ``Annotated[str, Header()]``."""
    if isinstance(default, ast.Call):
        func = default.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if name == "Header":
            return True
    annotation = arg.annotation
    if isinstance(annotation, ast.Subscript):
        for node in ast.walk(annotation):
            if isinstance(node, ast.Call):
                func = node.func
                name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                if name == "Header":
                    return True
    return False


def _ast_type_to_str(annotation) -> str:
    if annotation is None:
        return "unknown"
    if isinstance(annotation, ast.Name):
        return annotation.id
    if isinstance(annotation, ast.Constant):
        return str(annotation.value)
    if isinstance(annotation, ast.Attribute):
        return f"{_ast_type_to_str(annotation.value)}.{annotation.attr}"
    if isinstance(annotation, ast.Subscript):
        return f"{_ast_type_to_str(annotation.value)}[{_ast_type_to_str(annotation.slice)}]"
    if isinstance(annotation, ast.Tuple):
        return ", ".join(_ast_type_to_str(e) for e in annotation.elts)
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        return f"{_ast_type_to_str(annotation.left)} | {_ast_type_to_str(annotation.right)}"
    return "unknown"


def _ast_value_to_str(value_node) -> str:
    if isinstance(value_node, ast.Constant):
        return repr(value_node.value)
    if isinstance(value_node, ast.Name):
        return value_node.id
    return "..."


def format_code_summary(analyzed: dict) -> str:
    """Format analyzed code as plain text for reports and prompts."""
    if analyzed.get("error"):
        return f"Code error: {analyzed['error']}"
    lines = []
    for ep in analyzed["endpoints"]:
        lines.append(f"\nENDPOINT: {ep['method']} {ep['path']}")
        lines.append(f"  Function: {ep['function_name']}")
        lines.append(f"  Declared status code: {ep['declared_status_code']}")
        params = ep["params"]
        if params["body_model"]:
            lines.append(f"  Body model: {params['body_model']}")
        if params["all_args"]:
            arg_strs = [f"{a['name']}:{a['type']}" for a in params["all_args"]]
            lines.append(f"  Args: {', '.join(arg_strs)}")
        if params["header_params"]:
            lines.append(f"  Header params: {params['header_params']}")
        if ep["return_fields"]:
            lines.append(f"  Return fields: {ep['return_fields']}")
        elif ep.get("module_var_fields"):
            lines.append(f"  Return fields (from module vars): {ep['module_var_fields']}")
        if ep.get("all_module_return_keys"):
            lines.append(f"  All dict keys returned in module: {ep['all_module_return_keys']}")
        for exc in ep["http_exceptions"] + ep.get("helper_http_exceptions", []):
            lines.append(f"  Raises: {exc['type']}(status={exc['status_code']})")

    if analyzed.get("enum_string_values"):
        lines.append(f"\nString enum values: {analyzed['enum_string_values']}")
    if analyzed.get("enum_value_fields"):
        lines.append(f"Fields serialized from enum values: {analyzed['enum_value_fields']}")

    if analyzed["models"]:
        lines.append("\nPYDANTIC MODELS:")
        for model_name, model_info in analyzed["models"].items():
            lines.append(f"  {model_name}:")
            lines.append(f"    Required: {model_info['required_fields']}")
            lines.append(f"    Optional: {model_info['optional_fields']}")
            for fname, finfo in model_info["fields"].items():
                lines.append(
                    f"    Field '{fname}': type={finfo['type']}, "
                    f"required={finfo['required']}, default={finfo['default']}"
                )
    return "\n".join(lines)
