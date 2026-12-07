"""Reading YAML for the method language: every scalar stays a string, as written.

The method language types values itself (§2.4), so the loader resolves no implicit types. A YAML 1.1 loader would
turn `yes`, `on` or a date into other types (docs/development/engineering-notes.md). A key that appears twice in one map is
reported, never silently overwritten: the first value is kept, so validation can go on and report everything else.
"""

from __future__ import annotations

import yaml


class YamlError(Exception):
    """The text is not YAML."""


class _StringLoader(yaml.BaseLoader):
    """PyYAML's BaseLoader resolves no implicit tags: every scalar is a str, every map a dict, every sequence a list."""

    def __init__(self, stream):
        super().__init__(stream)
        self.duplicate_nodes: list[yaml.Node] = []


def _construct_mapping(loader: _StringLoader, node, deep=False):
    if not isinstance(node, yaml.MappingNode):
        raise yaml.constructor.ConstructorError(None, None, "expected a map", node.start_mark)
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, str):
            raise yaml.constructor.ConstructorError(None, None, "a key must be a scalar", key_node.start_mark)
        if key in mapping:
            loader.duplicate_nodes.append(key_node)
            continue
        mapping[key] = loader.construct_object(value_node, deep=True)
    return mapping


_StringLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def load(text: str):
    """Parse YAML with every scalar kept as a string. Returns (data, duplicated key paths). Raises YamlError."""
    try:
        loader = _StringLoader(text)
        try:
            node = loader.get_single_node()
            if node is None:
                return None, []
            data = loader.construct_document(node)
            duplicates = [_path_to(node, dup) for dup in loader.duplicate_nodes]
            return data, duplicates
        finally:
            loader.dispose()
    except yaml.YAMLError as error:
        raise YamlError(" ".join(str(error).split())) from None


def _path_to(root, target) -> tuple[str, ...]:
    """The key path from root to the duplicated key node `target`, the key included."""

    def walk(node, path):
        if isinstance(node, yaml.MappingNode):
            for k, v in node.value:
                if k is target:
                    return path + (str(k.value),)
                found = walk(v, path + (str(k.value),))
                if found is not None:
                    return found
        elif isinstance(node, yaml.SequenceNode):
            for i, v in enumerate(node.value):
                found = walk(v, path + (f"[{i}]",))
                if found is not None:
                    return found
        return None

    return walk(root, ()) or ()
