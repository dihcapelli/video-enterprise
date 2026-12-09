"""Catálogo fechado de ferramentas que os agentes trabalhadores podem usar.

Só o que está registrado aqui pode ser chamado pelo modelo, e cada agente usa apenas o
subconjunto autorizado na sua definição. Todas as ferramentas iniciais são puras ou de
leitura: não escrevem no banco, não acessam a rede nem o sistema de arquivos.

Para adicionar uma ferramenta:

    class MeusArgs(BaseModel):
        texto: str = Field(description="...")

    @REGISTRY.register("minha_ferramenta", "O que faz, em uma frase.", MeusArgs)
    def minha_ferramenta(args: MeusArgs, ctx: ToolContext) -> str | dict:
        ...
"""
from __future__ import annotations

import ast
import csv
import difflib
import io
import json
import math
import operator
import re
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

MAX_RESULT = 4000


@dataclass
class ToolContext:
    """O que uma ferramenta pode ver: a entrada da execução e o contexto do escopo do agente."""

    input: str = ""
    data: dict = field(default_factory=dict)  # contexto de agents.build_context (canal, itens, avisos...)


@dataclass
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    func: Callable[[BaseModel, ToolContext], object]


class ToolError(Exception):
    """Erro de uso da ferramenta: vira observação para o modelo corrigir, não derruba a execução."""


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, name: str, description: str, args_model: type[BaseModel]):
        def deco(func):
            if name in self._tools:
                raise ValueError(f"Ferramenta duplicada: {name}")
            self._tools[name] = Tool(name, description, args_model, func)
            return func
        return deco

    def names(self) -> list[str]:
        return list(self._tools)

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def catalog(self) -> list[dict]:
        out = []
        for t in self._tools.values():
            schema = t.args_model.model_json_schema()
            required = set(schema.get("required", []))
            args = {}
            for k, p in schema.get("properties", {}).items():
                typ = p.get("type") or "/".join(x.get("type", "?") for x in p.get("anyOf", []) if x.get("type") != "null")
                if "enum" in p:
                    typ = "|".join(map(str, p["enum"]))
                args[k] = {"type": typ or "any", "description": p.get("description", ""), "required": k in required}
            out.append({"name": t.name, "description": t.description, "args": args})
        return out

    def describe(self, names: list[str]) -> str:
        """Descrição compacta para o prompt."""
        lines = []
        for item in self.catalog():
            if item["name"] not in names:
                continue
            args = ", ".join(f"{k}{'' if a['required'] else '?'}: {a['type']}" for k, a in item["args"].items())
            lines.append(f"- {item['name']}({args}): {item['description']}")
        return "\n".join(lines)

    def run(self, name: str, args: dict | None, ctx: ToolContext) -> str:
        tool = self._tools.get(name)
        if not tool:
            raise ToolError(f"ferramenta '{name}' não existe")
        try:
            parsed = tool.args_model.model_validate(args or {})
        except ValidationError as e:
            problems = "; ".join(f"{'.'.join(map(str, er['loc'])) or 'args'}: {er['msg']}" for er in e.errors())
            raise ToolError(f"argumentos inválidos para {name}: {problems}") from e
        result = tool.func(parsed, ctx)
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=1)
        return text if len(text) <= MAX_RESULT else text[:MAX_RESULT] + "\n...[resultado truncado]"


REGISTRY = ToolRegistry()


# ---------------------------------------------------------------- análise de texto
KV_RE = re.compile(r"^\s*[-*•]?\s*([A-Za-zÀ-ÿ0-9][\wÀ-ÿ /().-]{1,40}?)\s*[:=]\s*(.+?)\s*$")
DATE_RE = re.compile(r"\b(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2})\b")
MONEY_RE = re.compile(r"R\$\s?-?[\d.]+(?:,\d{2})?|US\$\s?-?[\d,]+(?:\.\d{2})?")
NUM_RE = re.compile(r"(?<![\w/])-?\d{1,3}(?:\.\d{3})+(?:,\d+)?(?![\w/])|(?<![\w/.,])-?\d+(?:[.,]\d+)?(?![\w/])")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def _to_number(raw: str) -> float | None:
    s = raw.replace("R$", "").replace("US$", "").strip()
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s) or ("," in s and "." not in s):
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def key_values(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = KV_RE.match(line)
        if m and not m.group(1).lower().startswith(("http", "https")):
            out.setdefault(m.group(1).strip().lower(), m.group(2).strip())
    return out


def _structure(text: str) -> dict | None:
    s = text.strip()
    if s[:1] in "[{":
        try:
            data = json.loads(s)
        except json.JSONDecodeError:
            return None
        if isinstance(data, list):
            keys = sorted({k for row in data if isinstance(row, dict) for k in row})[:30]
            return {"formato": "json (lista)", "registros": len(data), "campos": keys}
        return {"formato": "json (objeto)", "campos": list(data)[:30]}
    lines = [ln for ln in s.splitlines() if ln.strip()]
    if len(lines) >= 2:
        sample = "\n".join(lines[:20])
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            return None
        rows = list(csv.reader(io.StringIO(s), dialect))
        widths = {len(r) for r in rows if r}
        if len(widths) == 1 and widths.pop() >= 2:
            return {"formato": "tabela (csv)", "colunas": rows[0][:30], "linhas_de_dados": len(rows) - 1}
    return None


class AnalisarTextoArgs(BaseModel):
    texto: str = Field("", description="Texto a analisar. Vazio = usa a entrada da execução.")
    buscar: list[str] = Field(default_factory=list, description="Termos para localizar (com número da linha).")


@REGISTRY.register(
    "analisar_texto",
    "Analisa um texto/documento: estatísticas, seções, pares campo: valor, datas, valores, números, "
    "e-mails, estrutura JSON/CSV e busca de termos com linha.",
    AnalisarTextoArgs,
)
def analisar_texto(args: AnalisarTextoArgs, ctx: ToolContext) -> dict:
    text = args.texto or ctx.input
    if not text.strip():
        raise ToolError("não há texto: informe 'texto' ou execute o agente com uma entrada")
    lines = text.splitlines()
    headers = [ln.strip() for ln in lines if re.match(r"^\s*(#{1,6}\s+\S|\d+(\.\d+)*[.)]\s+[A-ZÀ-Ý]|[A-ZÀ-Ý0-9 ]{4,60}:?$)", ln)
               and len(ln.strip()) <= 80]
    found = {}
    for term in args.buscar[:10]:
        tl = term.lower()
        found[term] = [{"linha": i + 1, "trecho": ln.strip()[:160]} for i, ln in enumerate(lines) if tl in ln.lower()][:15]
    numbers = [n for n in (_to_number(x) for x in NUM_RE.findall(text)) if n is not None]
    return {
        "estatisticas": {"caracteres": len(text), "palavras": len(text.split()), "linhas": len(lines),
                         "paragrafos": len([p for p in re.split(r"\n\s*\n", text) if p.strip()])},
        "estrutura": _structure(text),
        "secoes": headers[:30],
        "campos": dict(list(key_values(text).items())[:50]),
        "datas": sorted(set(DATE_RE.findall(text)))[:30],
        "valores_monetarios": MONEY_RE.findall(text)[:30],
        "numeros": {"quantidade": len(numbers), "soma": round(sum(numbers), 4) if numbers else 0,
                    "amostra": numbers[:20]},
        "emails": sorted(set(EMAIL_RE.findall(text)))[:20],
        "busca": found,
    }


class CompararTextosArgs(BaseModel):
    texto_a: str = Field("", description="Primeiro documento. Vazio = parte 1 da entrada.")
    texto_b: str = Field("", description="Segundo documento. Vazio = parte 2 da entrada.")
    separador: str = Field("---", description="Linha que separa os documentos na entrada.")


@REGISTRY.register(
    "comparar_textos",
    "Compara dois documentos e lista divergências: similaridade, linhas alteradas/incluídas/removidas e "
    "campos (campo: valor) com valores diferentes. Sem textos, divide a entrada pela linha separadora.",
    CompararTextosArgs,
)
def comparar_textos(args: CompararTextosArgs, ctx: ToolContext) -> dict:
    a, b = args.texto_a, args.texto_b
    if not (a and b):
        parts = [p.strip() for p in re.split(rf"^\s*{re.escape(args.separador or '---')}\s*$", ctx.input, flags=re.MULTILINE) if p.strip()]
        if len(parts) < 2:
            raise ToolError(f"informe texto_a e texto_b, ou separe os dois documentos na entrada com uma linha '{args.separador}'")
        a, b = a or parts[0], b or parts[1]
    la, lb = a.splitlines(), b.splitlines()
    sm = difflib.SequenceMatcher(None, la, lb, autojunk=False)
    changes = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        changes.append({"tipo": {"replace": "alterado", "delete": "removido", "insert": "incluído"}[tag],
                        "linhas_a": f"{i1 + 1}-{i2}" if i2 > i1 else "", "linhas_b": f"{j1 + 1}-{j2}" if j2 > j1 else "",
                        "a": "\n".join(la[i1:i2])[:300], "b": "\n".join(lb[j1:j2])[:300]})
    kva, kvb = key_values(a), key_values(b)
    campos = [{"campo": k, "a": kva.get(k, "(ausente)"), "b": kvb.get(k, "(ausente)")}
              for k in sorted(kva.keys() | kvb.keys()) if kva.get(k) != kvb.get(k)]
    return {"similaridade": round(sm.ratio(), 3), "total_divergencias": len(changes),
            "campos_divergentes": campos[:40], "divergencias": changes[:40]}


# ---------------------------------------------------------------- cálculo / validação
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS: dict[str, Callable] = {
    "abs": abs, "round": round, "min": min, "max": max, "sum": sum, "sqrt": math.sqrt,
    "media": lambda *x: statistics.fmean(x[0] if len(x) == 1 and isinstance(x[0], list) else x),
    "pct": lambda parte, total: parte / total * 100,
}


def safe_eval(expr: str) -> float:
    """Avalia aritmética sem eval(): só números, + - * / // % **, parênteses, listas e funções da lista."""
    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ToolError("expoente grande demais")
            return _BIN[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](ev(node.operand))
        if isinstance(node, ast.List):
            return [ev(e) for e in node.elts]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise ToolError("expressão não permitida (use números, + - * / ( ) e abs, round, min, max, sum, sqrt, media, pct)")

    if len(expr) > 500:
        raise ToolError("expressão longa demais")
    try:
        tree = ast.parse(expr.replace(",", ".") if re.fullmatch(r"[\d\s+\-*/().,%]+", expr) else expr, mode="eval")
        return ev(tree)
    except ZeroDivisionError as e:
        raise ToolError("divisão por zero") from e
    except (SyntaxError, TypeError, ValueError) as e:
        raise ToolError(f"expressão inválida: {e}") from e


class CalcularArgs(BaseModel):
    expressao: str = Field("", description="Conta, ex.: (1500 - 320) * 0.15 ou pct(45, 300).")
    valores: list[float] = Field(default_factory=list, description="Lista de números para estatísticas.")
    esperado: float | None = Field(None, description="Valor esperado para validar o resultado da expressão.")
    tolerancia: float = Field(0.01, description="Diferença aceita na validação.")
    minimo: float | None = Field(None, description="Valida se todos os valores são >= mínimo.")
    maximo: float | None = Field(None, description="Valida se todos os valores são <= máximo.")


@REGISTRY.register(
    "calcular",
    "Calcula expressões com segurança, gera estatísticas de uma lista de valores (soma, média, mediana, "
    "desvio) e valida dados (resultado esperado, faixa mínima/máxima).",
    CalcularArgs,
)
def calcular(args: CalcularArgs, ctx: ToolContext) -> dict:
    if not args.expressao and not args.valores:
        raise ToolError("informe 'expressao' e/ou 'valores'")
    out: dict = {}
    if args.expressao:
        value = safe_eval(args.expressao)
        out["expressao"] = args.expressao
        out["resultado"] = round(value, 6) if isinstance(value, float) else value
        if args.esperado is not None and isinstance(value, (int, float)):
            diff = value - args.esperado
            out["validacao"] = {"esperado": args.esperado, "diferenca": round(diff, 6),
                                "confere": abs(diff) <= args.tolerancia}
    if args.valores:
        v = args.valores
        out["estatisticas"] = {"n": len(v), "soma": round(sum(v), 6), "media": round(statistics.fmean(v), 6),
                               "mediana": statistics.median(v), "min": min(v), "max": max(v),
                               "desvio_padrao": round(statistics.pstdev(v), 6) if len(v) > 1 else 0}
        fora = [x for x in v if (args.minimo is not None and x < args.minimo) or (args.maximo is not None and x > args.maximo)]
        if args.minimo is not None or args.maximo is not None:
            out["faixa"] = {"minimo": args.minimo, "maximo": args.maximo, "fora_da_faixa": fora[:50], "confere": not fora}
    return out


# ---------------------------------------------------------------- relatório
class Secao(BaseModel):
    titulo: str = Field(max_length=120)
    conteudo: str | list[str] = Field(description="Texto ou lista de itens.")


class RelatorioArgs(BaseModel):
    titulo: str = Field(max_length=160, description="Título do relatório.")
    resumo: str = Field("", description="Resumo executivo (opcional).")
    secoes: list[Secao] = Field(default_factory=list, description="Seções [{titulo, conteudo}].")
    conclusao: str = Field("", description="Conclusão / próximos passos (opcional).")


@REGISTRY.register(
    "gerar_relatorio",
    "Monta um relatório em Markdown padronizado (título, resumo, seções com listas, conclusão) para usar "
    "como resposta final.",
    RelatorioArgs,
)
def gerar_relatorio(args: RelatorioArgs, ctx: ToolContext) -> str:
    parts = [f"# {args.titulo}"]
    if ctx.data.get("data"):
        parts.append(f"_{ctx.data['data']} · {ctx.data.get('canal', '')}_")
    if args.resumo:
        parts.append(f"**Resumo:** {args.resumo}")
    for s in args.secoes[:20]:
        body = "\n".join(f"- {x}" for x in s.conteudo) if isinstance(s.conteudo, list) else s.conteudo
        parts.append(f"## {s.titulo}\n{body}")
    if args.conclusao:
        parts.append(f"## Conclusão\n{args.conclusao}")
    return "\n\n".join(parts)


# ---------------------------------------------------------------- dados do Studio (somente leitura)
class ConsultarArgs(BaseModel):
    assunto: Literal["producao", "tarefas", "avisos", "kpis", "time"] = Field(
        description="producao, tarefas, avisos, kpis (última Foto do Dia) ou time (canal, nicho, plataformas).")


@REGISTRY.register(
    "consultar_studio",
    "Lê (sem alterar) dados do Studio no escopo do agente: itens em produção, tarefas abertas, avisos, "
    "última Foto do Dia ou dados do time.",
    ConsultarArgs,
)
def consultar_studio(args: ConsultarArgs, ctx: ToolContext) -> str:
    d = ctx.data
    if args.assunto == "time":
        return (f"Time: {d.get('canal', '—')} · Nicho: {d.get('nicho') or '—'} · "
                f"Plataforma: {d.get('plataforma') or 'todas'} · Plataformas: {d.get('plataformas') or '—'} · Data: {d.get('data', '')}")
    key = {"producao": "itens", "tarefas": "tarefas", "avisos": "avisos", "kpis": "kpis"}[args.assunto]
    return d.get(key) or "(sem dados)"
