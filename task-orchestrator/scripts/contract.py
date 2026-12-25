"""Small trusted acceptance contracts. Model output is data, never Python code to execute."""
import ast
import json
import operator
import re


BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
          ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
COMPARE = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
           ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")


def integer(value):
    return type(value) is int and value.bit_length() <= 63


def validate(spec):
    """The caller supplies trusted, complete acceptance criteria separately from the request."""
    if not isinstance(spec, dict):
        raise ValueError("Invalid checker.")
    kind = spec.get("type")
    if kind == "expression" and set(spec) == {"type", "variables", "tests"}:
        names, tests = spec["variables"], spec["tests"]
        if (not isinstance(names, list) or not 1 <= len(names) <= 8
                or any(not isinstance(n, str) or not NAME.fullmatch(n) or n in ("True", "False", "None") for n in names)
                or len(set(names)) != len(names) or not isinstance(tests, list) or not 3 <= len(tests) <= 256):
            raise ValueError("Expected distinct input names and 3 to 256 test vectors.")
        seen = set()
        for row in tests:
            if (not isinstance(row, list) or len(row) != 2 or not isinstance(row[0], list)
                    or len(row[0]) != len(names) or not all(integer(x) for x in row[0])
                    or not (integer(row[1]) or type(row[1]) is bool) or tuple(row[0]) in seen):
                raise ValueError("Malformed or repeated vector.")
            seen.add(tuple(row[0]))
        return "code"
    if kind == "evidence" and set(spec) == {"type", "fields"}:
        fields = spec["fields"]
        if (not isinstance(fields, dict) or not 1 <= len(fields) <= 64
                or any(not isinstance(k, str) or not NAME.fullmatch(k) or not isinstance(v, list)
                       or not 1 <= len(v) <= 32 or not all(isinstance(s, str) and 0 < len(s) <= 256 for s in v)
                       for k, v in fields.items())):
            raise ValueError("Expected named fields and allowed nonempty literal values.")
        return "extract"
    raise ValueError("Unsupported checker.")


def compute(node, inputs):
    if isinstance(node, ast.Name):
        return inputs[node.id]
    if isinstance(node, ast.Constant) and (integer(node.value) or type(node.value) is bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = compute(node.operand, inputs)
        if integer(value):
            return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in BINARY:
        left, right = compute(node.left, inputs), compute(node.right, inputs)
        if integer(left) and integer(right):
            result = BINARY[type(node.op)](left, right)
            if integer(result):
                return result
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in COMPARE:
        left, right = compute(node.left, inputs), compute(node.comparators[0], inputs)
        if integer(left) and integer(right):
            return COMPARE[type(node.ops[0])](left, right)
    if isinstance(node, ast.IfExp):
        cond = compute(node.test, inputs)
        if type(cond) is bool:
            return compute(node.body if cond else node.orelse, inputs)
    raise ValueError("Outside supported expression subset.")


def check(spec, answer, sources):
    """Require the exact answer type and every check, including all structural branches."""
    try:
        if len(answer) > 32768 or not answer.strip():
            return False
        if spec["type"] == "expression":
            text = answer.strip()
            if len(text) > 512 or not re.fullmatch(r"[a-zA-Z0-9_ ()%+\-*/<>=!]+", text):
                return False
            root = ast.parse(text, mode="eval").body
            nodes = list(ast.walk(root))
            allowed = (ast.Name, ast.Load, ast.Constant, ast.BinOp, ast.UnaryOp, ast.USub,
                       ast.UAdd, ast.Compare, ast.IfExp, *BINARY, *COMPARE)
            if (len(nodes) > 100 or any(type(n) not in allowed for n in nodes)
                    or any(isinstance(n, ast.Name) and n.id not in spec["variables"] for n in nodes)
                    or any(isinstance(n, ast.Constant) and not (integer(n.value) or type(n.value) is bool)
                           for n in nodes)):
                return False
            for values, expected in spec["tests"]:
                actual = compute(root, dict(zip(spec["variables"], values)))
                if type(actual) is not type(expected) or actual != expected:
                    return False
            return True
        if spec["type"] == "evidence":
            def pairs(items):
                if len(dict(items)) != len(items):
                    raise ValueError("Duplicate evidence key.")
                return dict(items)
            obj = json.loads(answer, object_pairs_hook=pairs)
            if not isinstance(obj, dict) or obj.keys() != spec["fields"].keys():
                return False
            for key, row in obj.items():
                if not isinstance(row, dict) or set(row) != {"value", "file", "line"}:
                    return False
                if row["value"] not in spec["fields"][key] or type(row["line"]) is not int or row["line"] < 1:
                    return False
                src = next(s for s in sources if s["name"] == row["file"])
                if row["value"] not in src["text"].splitlines()[row["line"] - 1]:
                    return False
            return True
    except (SyntaxError, ValueError, RecursionError, KeyError, IndexError, TypeError, ArithmeticError, StopIteration):
        return False
    return False
