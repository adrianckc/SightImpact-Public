"""Bounded YAML reader shared with MissedSignal v1.0."""

import re
import yaml


def _value(node, depth=0):
    if depth > 8:
        raise ValueError("YAML nesting exceeds eight levels")
    if isinstance(node, yaml.MappingNode):
        result = {}
        for key, val in node.value:
            k = _value(key, depth + 1)
            if not isinstance(k, str) or not k.strip() or k != k.strip() or k in result or k == "<<":
                raise ValueError(f"Use unique, trimmed YAML string keys at line {key.start_mark.line + 1}")
            result[k] = _value(val, depth + 1)
        return result
    if isinstance(node, yaml.SequenceNode):
        return [_value(item, depth + 1) for item in node.value]
    # Read scalar text from the representation graph. Never construct tagged objects.
    kind = node.tag.removeprefix("tag:yaml.org,2002:")
    if kind == "str" or (kind == "timestamp" and re.fullmatch(r"\d{4}-\d\d-\d\d", node.value)):
        node.value.encode("utf8")
        return node.value
    if kind == "int" and re.fullmatch(r"-?(0|[1-9][0-9]{0,18})", node.value):
        return int(node.value)
    raise ValueError(
        f"Use strings or decimal integers at line {node.start_mark.line + 1}. "
        "Quote ambiguous values such as yes, no, on and off"
    )


def read_yaml(source):
    if not isinstance(source, str) or not 0 < len(source) <= 32768:
        raise ValueError("Supply one YAML document up to 32,768 characters")
    try:
        for i, token in enumerate(yaml.scan(source, Loader=yaml.SafeLoader)):
            if isinstance(
                token,
                (
                    yaml.tokens.TagToken,
                    yaml.tokens.AnchorToken,
                    yaml.tokens.AliasToken,
                    yaml.tokens.DirectiveToken,
                ),
            ):
                raise ValueError("YAML tags, anchors, aliases and directives are unsupported")
            if i >= 2048:
                raise ValueError("Too many YAML tokens")
        root = yaml.compose(source, Loader=yaml.SafeLoader)
        if not isinstance(root, yaml.MappingNode):
            raise ValueError("Supply one YAML rule mapping")
        return _value(root)
    except (yaml.YAMLError, RecursionError, UnicodeError) as exc:
        mark = getattr(exc, "problem_mark", None)
        location = f" near line {mark.line + 1}" if mark else ""
        raise ValueError("Invalid or overly nested single-document YAML" + location) from None
