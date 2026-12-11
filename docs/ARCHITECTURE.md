# Arquitetura — Studio 16-bit

## Stack
| Camada | Escolha | Motivo |
|---|---|---|
| API | **FastAPI** + Uvicorn | Leve, tipada, docs automáticas (`/api/docs`), fácil de subir em qualquer host |
| Persistência | **SQLAlchemy 2** + SQLite | Um arquivo local; trocar para PostgreSQL = mudar `DATABASE_URL` |
| Interface | HTML + CSS + **JS puro (ES modules)**, sem build | Roda em qualquer navegador/WebView; empacotável como PWA ou Capacitor |
| Gráficos / pixel art | Canvas e SVG gerados por código | Zero assets binários, nítido em qualquer densidade de tela |

## Camadas
```
frontend (SPA)  ──HTTP/JSON──▶  api/ (rotas FastAPI, só tradução HTTP)
                                   │
                                   ▼
                               services/ (regras de negócio: XP, pipelines, alertas, KPIs)
                                   │
                                   ▼
                               repositories/ (único ponto que fala com o ORM)
                                   │
                                   ▼
                               models.py (SQLAlchemy) → SQLite | PostgreSQL
```
- **Serviços não conhecem HTTP**: recebem uma `Session` e levantam `DomainError` (`NotFound`, `Conflict`, `Invalid`, `Unauthorized`, `Forbidden`), que a API traduz em 404/409/422/401/403.
- **Schemas Pydantic** (`schemas.py`) são o contrato da API, independentes do ORM.
- **Identidade**: `services/auth.py` guarda senhas com PBKDF2-SHA256 e emite tokens `id.expiração.hmac` (segredo em `STUDIO_SECRET` ou gerado no banco; o hash da senha entra na assinatura, então trocar a senha invalida tokens). `api/deps.py` lê `Authorization: Bearer`: `Actor` (opcional) e `Me` (exige login). Rotas públicas: `/office`, `/auth/*`, `GET/POST /directors`, `GET /settings`, `/health`, `/xp/curve`, `/me`; os demais routers são montados com `require_login`. Tentativas de senha erradas são limitadas por diretor.
- **Permissões** (`services/permissions.py`): todos veem tudo; edita quem for responsável pelo time (`channel.director_id`; time sem responsável é livre) ou collab dele (tabela `channel_collaborators`; `Access.ok`). Excluir o time, trocar o responsável e mudar a lista de collabs exigem o responsável (`require_channel_owner`; `PUT /channels/{id}/collaborators`, `DELETE /channels/{id}/collaborators/{diretor}` — o próprio collab pode sair). Canais trazem `collaborators`, `can_manage` e `is_collab`. O diretor atribuído a um item/tarefa pode trabalhar nele, mas não reatribuir, trocar de time nem excluir. Registros sem time pertencem a quem criou (`tasks.created_by`, lançamento, nota) ou ao atribuído. Globais (métricas, ajustes, motor LLM, pipeline padrão) são de qualquer diretor logado. A API devolve `can_edit` em times, itens, tarefas e agentes para a interface esconder os controles; `Forbidden` (403) diz quem pode editar.

## Estrutura de pastas
```
backend/app/
  main.py            app FastAPI, CORS, seed, montagem do frontend
  config.py          variáveis de ambiente
  db.py              engine/sessão
  models.py          modelo de dados
  schemas.py         contratos da API
  repositories/      acesso a dados
  services/          xp, directors, pipelines, channels, production, tasks,
                     alerts, finance (+notas), kpis (Foto do Dia X), room, settings, seed,
                     platforms (plataformas do time), agents (hub TI & IA),
                     llm_provider (motor Ollama/API), worker_tools (catálogo), workers (arquiteto + executor)
  api/               core.py (diretores, sala, ajustes, alertas)
                     production.py (canais, pipelines, itens)
                     management.py (tarefas, financeiro, notas, KPIs, snapshots)
                     agents.py (agentes, modelos, execuções)
                     llm.py (motor LLM, arquiteto, catálogo de ferramentas)
backend/tests/       pytest (regras de XP, pipelines, alertas, snapshots)
frontend/
  index.html, manifest.webmanifest, sw.js, icons/
  css/app.css        tema 16-bit responsivo
  js/app.js          roteador por hash + HUD
  js/api.js          cliente HTTP (base configurável p/ app mobile)
  js/ui.js           modal, toast, formulários, formatação
  js/sprites.js      personagens e ícones pixel art (SVG)
  js/pixelchart.js   gráficos em canvas
  js/views/          select, room, production, channels, pipelines, module, data, ai, ai_workers, settings, shared
```

## Modelo de dados
| Tabela | Papel |
|---|---|
| `directors` | até 3; `slot` 1..3 = Sala do Diretor; cor e visual do personagem |
| `xp_events` | livro-razão de XP (ganhos e estornos). Total/level são derivados daqui |
| `pipelines` / `pipeline_stages` | um `is_default` + específicos; etapa tem `sla_days` e `xp_reward` |
| `channels` | canal/perfil: plataforma, nicho, status, prioridade, tags, responsável; `pipeline_id` nulo = usa o padrão |
| `channel_platforms` | plataformas de um time (youtube, tiktok...): handle, URL, status, ordem |
| `production_items` | conteúdo percorrendo o pipeline: etapa atual, prazo, bloqueio, `stage_entered_at`, `published_url` e `published_at` (preenchida sozinha ao finalizar) |
| `tasks` | tarefas por módulo (produção, financeiro, marketing, dados, operações) com XP próprio ou padrão |
| `finance_entries` | receitas/despesas por data, categoria e canal |
| `notes` | quadro de notas por módulo |
| `metric_definitions` | campos configuráveis da Foto do Dia X |
| `snapshots` / `snapshot_values` | Foto do Dia X: (data, escopo) único; escopo = global, time ou time+plataforma |
| `agents` | robôs/agentes: tipo, execução (llm, builtin, webhook, script, manual), config JSON (sem segredos), gatilho manual/intervalo, destino do resultado, escopo time/plataforma |
| `agent_runs` | histórico de execuções (entrada, saída, erro, duração, `steps` = log JSON dos passos do trabalhador); mantém as 200 últimas por agente |
| `item_comments` | conversa de um item de produção (autor, texto até 1000 caracteres); some junto com o item |
| `item_history` | linha do tempo do item: criado, etapa concluída, retrabalho, movido, finalizado, reaberto (guarda os nomes das etapas) |
| `notifications` | correio do diretor: tipo, categoria (`times`/`voce`/`geral`), título, corpo, link, autor, `ref` + `count` (agrupamento), `read_at`; guarda os 400 mais recentes por diretor |
| `notification_prefs` | (diretor, tipo) → ligado/desligado |
| `app_settings` | XP padrão, curva de level, limites de alerta, moeda |

## Banco de dados
- `DATABASE_URL` escolhe o banco: SQLite (padrão, arquivo em `data/`) ou PostgreSQL via psycopg 3 (`postgresql+psycopg://`). `db.normalize_url` aceita `postgres://`/`postgresql://` e codifica senhas com caracteres especiais.
- No PostgreSQL o engine usa `pool_pre_ping` e `pool_recycle=300` (poolers como o do Supabase encerram conexões ociosas).
- `tools/migrar_banco.py` copia todas as tabelas entre bancos mantendo os ids e ajusta as sequências do PostgreSQL.
- A suíte de testes roda em SQLite em memória, ou em PostgreSQL com `TEST_DATABASE_URL`.

## Regras principais
- **XP / Level**: concluir tarefa → XP da tarefa (ou padrão). Concluir etapa de um item → `xp_reward` da etapa, **uma vez por item+etapa** (voltar e reavançar não duplica). Reabrir tarefa gera estorno. Curva: o level L→L+1 custa `base × growth^(L-1)` (padrão 100 e 1.25).
- **Pipelines**: criar específico para um canal copia o pipeline efetivo atual. Ao trocar o pipeline de um canal, os itens são remapeados para a etapa de mesma posição. Remover etapa move os itens para a anterior. O padrão não pode ser excluído.
- **Alertas** (calculados, não armazenados): bloqueado e prazo vencido = crítico; prazo próximo, SLA da etapa estourado e item parado = atenção; canal ativo sem produção e tarefa vencendo = info.
- **Plataformas**: itens, tarefas e fotos do dia podem ter `platform_id` (sempre de uma plataforma do próprio time). Remover uma plataforma torna seus itens/tarefas gerais do time. Bancos antigos ganham as colunas por `db.migrate()`.
- **Agentes**: executar sempre grava um `agent_run`; erros ficam no histórico, não derrubam a API. O agendador (thread a cada 30 s) roda agentes ativos com intervalo vencido. Scripts só com `ALLOW_SCRIPT_AGENTS=1` e confinados a `agents/scripts`.
- **Orquestrador**: `llm_provider` fala o protocolo OpenAI (`/chat/completions`) com urllib, servindo Ollama e APIs externas; config = `.env` + ajustes `llm_*` em `app_settings`; servidor fora do ar → 503 com mensagem amigável e fallback opcional para o outro modo. O arquiteto valida a resposta com `WorkerSpec` (Pydantic) e repete com o erro explicado. O executor usa um protocolo JSON por passo (`pensamento`, `acao`, `ferramenta`, `argumentos`, `resposta_final`), limita a `max_steps`, só despacha ferramentas autorizadas do `ToolRegistry` e grava cada passo, inclusive em caso de erro.
- **Avisos (correio)**: `services/notifications.py` tem o catálogo `TYPES` (chave → rótulo, categoria, público `time`/`pessoa`/`todos`, padrão ligado/desligado, texto do gatilho) e `emit()`. As rotas chamam `services/events.py` depois de cada ação (itens, tarefas, times, collab, plataformas, pipeline, financeiro, Foto do Dia, agentes, novo diretor, level up, notas). Regras: quem fez a ação não recebe; `time` = responsável + collabs do time; `pessoa` = quem recebeu a atribuição; repetição do mesmo tipo+`ref` ainda não lida em 15 min soma `count` em vez de criar outro aviso; preferências do diretor filtram os destinatários; falha ao avisar nunca derruba a ação. API: `GET /notifications`, `/notifications/summary`, `POST /notifications/read`, `DELETE /notifications/read`, `GET /notifications/types`, `PUT /notifications/prefs` (sempre do diretor logado). O escritório só expõe o **número** de não lidos de cada caixa.
- **Foto do Dia X**: salvar para uma data+escopo já existente substitui o registro; deltas são calculados contra a foto anterior do mesmo escopo.

## Telas / rotas
| Rota | Tela |
|---|---|
| `#/office` | Tela inicial: escritório visto de cima (salas trancadas por senha, correio & mural, salão com os times, painel do dia, atividade) |
| `#/mail` | Correio / quadro de avisos: filtros, lidos/não lidos, aba "Tipos de aviso" com os gatilhos liga/desliga |
| `#/room` | Sala do Diretor: nível, menu transversal, avisos, minhas tarefas/itens, histórico de XP |
| `#/production/:canal` | Kanban do canal no pipeline efetivo |
| `#/channels`, `#/channels/:id` | Times com filtro por plataforma; painel do departamento com um bloco por plataforma (produção, tarefas, KPIs) |
| `#/ai/motor`, `#/ai/criar`, `#/ai/executar` | Orquestrador: motor LLM (Ollama/API), criador de agentes, executor com log de passos |
| `#/ai`, `#/ai/:id` | Hub TI & IA: agentes, conexões, execuções; editor por tipo de execução, executar e histórico |
| `#/pipelines`, `#/pipelines/:id` | Pipelines; editor de etapas (nome, SLA, XP, ordem) |
| `#/module/finance` · `marketing` · `ops` | Módulos transversais (tarefas + notas; financeiro com lançamentos e resumo) |
| `#/data` | KPIs, Foto do Dia X, evolução, registros e métricas |
| `#/settings` | XP, curva de level, alertas, URL da API |

## Personagens e toque
- `frontend/js/avatar.js` monta o personagem (16x24 pixels, SVG) em camadas: cabelo de trás, cabeça, corpo/roupa, rosto, barba, cabelo da frente, acessório. A aparência é um JSON em `directors.appearance`, validado no servidor (`directors.clean_appearance`: chaves conhecidas, opções `[a-z0-9_]`, cores `#rrggbb`). Diretores antigos sem aparência são convertidos do visual clássico.
- Toque: hover só em `@media (hover: hover)`; alvos ≥ 38px em `pointer: coarse`; modais viram folha no rodapé em telas estreitas; avisos não bloqueiam toques; o kanban arrasta só com mouse e no toque usa o botão ⇄ (mover sem XP).
- Datas: a interface mostra DD/MM/AAAA e HH:mm (`ui.js::fmtDate`, `fmtDateTime`, `fmtMonth`; timestamps UTC do servidor viram hora local). Cada `<input type="date">` ganha um campo DD/MM/AAAA com máscara e botão de calendário (`enhanceDates`); o campo nativo continua guardando o valor ISO. Textos gerados no servidor usam `services/fmt.py`.
