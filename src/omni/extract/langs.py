import importlib
from dataclasses import dataclass, field
from functools import cache

from tree_sitter import Language, Parser


@dataclass(frozen=True)
class LangSpec:
    name: str
    module: str
    suffixes: tuple[str, ...]
    containers: dict[str, str]
    callables: frozenset[str]
    calls: frozenset[str]
    imports: frozenset[str]
    scopes: frozenset[str] = frozenset()
    bases: frozenset[str] = frozenset()
    annotations: frozenset[str] = frozenset()
    fields: frozenset[str] = frozenset()
    assign: str = r"(?P<type>[\w.]+)(?:<[^>]*>)?\??\s+(?P<name>\w+)\s*[=;]"
    owners: dict[str, tuple[str, str]] = field(default_factory=dict)


SPECS = [
    LangSpec("go", "tree_sitter_go", (".go",), containers={"type_spec": "class"},
             callables=frozenset({"function_declaration", "method_declaration"}), calls=frozenset({"call_expression"}),
             imports=frozenset({"import_spec"}), scopes=frozenset({"type_declaration"}), bases=frozenset({"field_declaration"}),
             fields=frozenset({"field_declaration"}), assign=r"^(?P<name>\w+)\s+\*?(?P<type>[\w.]+)"),
    LangSpec("java", "tree_sitter_java", (".java",),
             containers={"class_declaration": "class", "interface_declaration": "interface", "record_declaration": "class", "enum_declaration": "type"},
             callables=frozenset({"method_declaration", "constructor_declaration"}),
             calls=frozenset({"method_invocation", "object_creation_expression"}), imports=frozenset({"import_declaration"}),
             scopes=frozenset({"class_body", "interface_body", "enum_body", "enum_body_declarations"}),
             bases=frozenset({"superclass", "super_interfaces"}), annotations=frozenset({"annotation", "marker_annotation"}),
             fields=frozenset({"field_declaration"})),
    LangSpec("kotlin", "tree_sitter_kotlin", (".kt", ".kts"), containers={"class_declaration": "class", "object_declaration": "object"},
             callables=frozenset({"function_declaration"}), calls=frozenset({"call_expression"}),
             imports=frozenset({"import", "import_header"}), scopes=frozenset({"class_body", "companion_object"}),
             bases=frozenset({"delegation_specifiers"}),
             annotations=frozenset({"annotation"}), fields=frozenset({"property_declaration", "class_parameter"}),
             assign=r"(?:val|var)\s+(?P<name>\w+)\s*:\s*(?P<type>[\w.]+)"),
    LangSpec("csharp", "tree_sitter_c_sharp", (".cs",),
             containers={"class_declaration": "class", "struct_declaration": "class", "record_declaration": "class",
                         "interface_declaration": "interface", "enum_declaration": "type"},
             callables=frozenset({"method_declaration", "constructor_declaration", "property_declaration"}),
             calls=frozenset({"invocation_expression", "object_creation_expression"}), imports=frozenset({"using_directive"}),
             scopes=frozenset({"namespace_declaration", "declaration_list"}), bases=frozenset({"base_list"}),
             annotations=frozenset({"attribute_list"}), fields=frozenset({"field_declaration"})),
    LangSpec("cpp", "tree_sitter_cpp", (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx", ".h"),
             containers={"class_specifier": "class", "struct_specifier": "class"}, callables=frozenset({"function_definition"}),
             calls=frozenset({"call_expression"}), imports=frozenset({"preproc_include"}),
             scopes=frozenset({"namespace_definition", "declaration_list", "field_declaration_list", "linkage_specification",
                               "template_declaration"}), bases=frozenset({"base_class_clause"})),
    LangSpec("rust", "tree_sitter_rust", (".rs",), containers={"struct_item": "class", "enum_item": "type", "trait_item": "interface"},
             callables=frozenset({"function_item", "function_signature_item"}), calls=frozenset({"call_expression"}),
             imports=frozenset({"use_declaration", "mod_item"}), scopes=frozenset({"mod_item", "declaration_list"}),
             annotations=frozenset({"attribute_item"}), owners={"impl_item": ("type", "trait")}),
]
BY_SUFFIX = {suffix: spec for spec in SPECS for suffix in spec.suffixes}


@cache
def parser(name: str) -> Parser | None:
    spec = next(s for s in SPECS if s.name == name)
    try:
        return Parser(Language(importlib.import_module(spec.module).language()))
    except (ImportError, ValueError, AttributeError):
        return None


def spec_for(suffix: str) -> LangSpec | None:
    spec = BY_SUFFIX.get(suffix)
    return spec if spec is not None and parser(spec.name) is not None else None


def grammars() -> dict[str, bool]:
    return {spec.name: parser(spec.name) is not None for spec in SPECS}
