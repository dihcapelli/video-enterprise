"""Exemplo de script para o hub de TI & IA.

O Studio executa scripts desta pasta quando iniciado com ALLOW_SCRIPT_AGENTS=1.
Recebe:
  - argumentos definidos no agente (com variáveis como {{canal}} já preenchidas)
  - o texto de entrada pelo stdin e em STUDIO_INPUT
  - o contexto completo (canal, plataformas, itens, tarefas, avisos, kpis) em STUDIO_CONTEXT (JSON)
O que for impresso vira a saída da execução. Código de saída diferente de 0 = erro.
"""
import json
import os
import sys

ctx = json.loads(os.environ.get("STUDIO_CONTEXT", "{}"))
print(f"Olá do script! Argumentos: {sys.argv[1:]}")
print(f"Canal: {ctx.get('canal')} | Plataformas: {ctx.get('plataformas') or '-'}")
print(f"Entrada: {sys.stdin.read().strip() or '(vazia)'}")
