# Studio 16-bit · Centro de operação

Sistema web local para operar canais e perfis próprios, com estética **16 bits**.
O foco é produtividade e gestão. A única coisa "de jogo" é **XP e Level**: concluir
tarefas e etapas de produção dá XP, e o level mostra o volume de entregas.

- **Escritório** como tela inicial: vista de cima com as salas dos diretores (trancadas por senha), o **Correio & Mural** (uma caixa de correio por diretor com os avisos não lidos e o mural com seus últimos avisos) e os times trabalhando no salão.
- **Correio / Quadro de avisos** (`#/mail`, ícone de carta no topo com contador): atualizações dos times sob sua responsabilidade ou em collab, o que foi atribuído a você e avisos gerais. Filtros por categoria, marcar como lido, limpar lidos. A aba **Tipos de aviso** lista os 37 gatilhos (o que dispara, quem recebe) e deixa ligar/desligar cada um: base para parametrizar os triggers.
- **Diretores sem limite (botão "Contratar diretor")**, cada um com **personagem customizável** (corpo, pele, cabelo e cor, olhos e cor, boca, barba, roupa superior/inferior e cores, calçado, acessório) e **Sala do Diretor**.
- **Enterprise (CRM comercial)**: ícone ao lado de Escritório/Sair abre um ambiente à parte com empresas Target, contatos e organograma do cliente.
- **Permissões**: todos veem tudo; só o diretor responsável pelo time (ou quem ele atribuiu a um item/tarefa) edita.
- **Collab**: o responsável convida outros diretores para editar o time junto (itens, tarefas, plataformas, pipeline, KPIs, agentes). Só o responsável exclui o time, passa a responsabilidade e muda a lista; o collab pode sair quando quiser.
- Datas e horas no padrão brasileiro: **DD/MM/AAAA** e **HH:mm** (24h), inclusive nos campos de data dos formulários.
- Funciona por **toque** no celular/tablet (botões grandes, modais em folha, mover cards sem arrastar).
- **Canais = times/departamentos**: cada canal é um departamento completo que opera em **várias plataformas** (YouTube, TikTok, Instagram...). A ficha do time mostra num único painel, separado por plataforma, a produção, as tarefas, os KPIs e os avisos, além dos agentes ligados ao time.
- **TI & IA › Orquestrador**: motor LLM híbrido (**Ollama local** ou **API compatível com OpenAI**), arquiteto que transforma uma demanda escrita num agente estruturado, e executor com loop de passos, ferramentas de um catálogo fechado e log de cada etapa.
- **TI & IA**: hub de robôs, agentes de IA (Claude), webhooks e scripts que os diretores criam, configuram, conectam a um time/plataforma, executam e acompanham pelo histórico.
- **Produção**: canais/perfis (nicho, status, responsável, prioridade, tags), um **pipeline padrão** compartilhado e **pipelines específicos** por canal, kanban e avisos de itens parados, atrasados ou bloqueados. Cada card tem **💬 comentários** (todo diretor comenta e o time é avisado no correio) e o **histórico** das etapas; ao finalizar, o item guarda o **link publicado** e a data em que foi ao ar. Os botões do card usam ícones pixel (IA, voltar, mover, editar, cortes, bloquear, comentários), com o nome da função ao passar o mouse.
- **Gerencial** (pela Sala do Diretor): Financeiro, Marketing, Dados/KPIs, Operações, Ajustes e **Ideias & Radar**.
- **Esteira com IA por etapa**: cada etapa do pipeline tem um agente (Pesquisa, Roteiro, Embalagem, Plano de animação, Edição, Revisão e Publicação) que gera versões para o diretor aprovar, com a API da Anthropic ou copiando o prompt para o claude.ai.
- **Aprovados (📦)**: tudo o que a esteira aprovou para cada vídeo, pronto para levar ao ElevenLabs, à IA de imagem/animação e ao YouTube (narração, prompts, cenas, legendas .srt, descrição e tags), com **remover etapa** e **limpar tudo** para refazer.
- **Resultados do YouTube**: cada vídeo publicado comparado com a mediana do próprio canal (2×, 5×, 10×), coleta diária automática.
- **Ideias & Radar**: banco de ideias, outliers e insights; o **Radar de Nichos** pesquisa o YouTube, dá notas aos canais, separa os outliers e agrupa **subnichos**, com medidor da cota diária.
- **Avisos no celular** (web push): os avisos do Correio chegam como notificação no Android e no iPhone.
- **Foto do Dia X**: registro manual e datado de métricas configuráveis, com histórico, variação e gráfico de evolução.

Arquitetura detalhada: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 1. Rodar (modo portátil, recomendado no Windows)

| Arquivo | O que faz |
|---|---|
| **`Gerar Portable.bat`** | Rode **uma vez** (precisa de internet). Baixa um Python portátil oficial (~30 MB) para `runtime\python`, instala as dependências e gera `dist\Studio16-Portable-win64.zip` |
| **`Iniciar Studio.bat`** | Abre o sistema: sobe o servidor e abre o navegador. Para encerrar, feche a janela preta |
| `Iniciar Studio (rede local).bat` | Igual, mas aceita acesso de outros aparelhos da rede (`http://IP-DA-MÁQUINA:8000`) |
| `iniciar.sh` / `Iniciar Studio.command` | Equivalentes para Linux e macOS (usam o Python instalado) |

Depois de rodar `Gerar Portable.bat`, a pasta inteira fica **portátil**: copie para um pendrive ou outro
computador com Windows 10/11 64-bit e use `Iniciar Studio.bat`, sem instalar nada. Seus dados
(`data\studio.db`) vão junto com a pasta. O zip em `dist\` é uma cópia **limpa** (sem dados), boa para
instalar em outra máquina do zero.

Sem o modo portátil, `Iniciar Studio.bat` usa o Python 3.11+ instalado no sistema: na primeira vez cria
uma `.venv` dentro da pasta e instala as dependências.

Se a porta 8000 estiver ocupada, o Studio usa a próxima livre. Se ele já estiver aberto, o lançador só
abre o navegador, sem subir um segundo servidor sobre o mesmo banco.

## 1b. Rodar manualmente em localhost (qualquer sistema)

Requisito: **Python 3.11+**.

```bash
git clone <este-repo> && cd video-enterprise
```

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```

```bash
pip install -r requirements.txt
```

```bash
python run.py
```

Abra **http://localhost:8000**.

1. No **Escritório**, toque numa sala vazia (**+ Contratar diretor**), defina nome, senha e monte o personagem.
2. Você cai na **Sala do Diretor**. Para trocar de diretor, use **Sair** (trava a sala) e toque na sala do outro, que pede a senha dele. O menu leva a Produção, Canais, Pipelines, Financeiro, Marketing, Dados/KPIs, Operações e Ajustes.
3. Na primeira execução são criados o pipeline padrão, as métricas da Foto do Dia e alguns canais e itens de exemplo (para desligar: `SEED_DEMO=0`).

O banco fica em `data/studio.db`. Para começar do zero, apague esse arquivo.
A documentação interativa da API fica em **http://localhost:8000/api/docs**.

### Variáveis de ambiente
| Variável | Padrão | Uso |
|---|---|---|
| `DATABASE_URL` | `sqlite:///data/studio.db` | Ex.: `postgresql+psycopg://user:pass@host/db` |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | Use `HOST=0.0.0.0` para acessar de outros aparelhos na rede |
| `RELOAD` | `0` | `1` = recarrega ao editar o código |
| `SEED_DEMO` | `1` | Dados de exemplo na primeira execução |
| `CORS_ORIGINS` | `capacitor://localhost,http://localhost` | Origens liberadas para um frontend separado |
| `SERVE_FRONTEND` | `1` | `0` = só a API (frontend hospedado em outro lugar) |
| `ANTHROPIC_API_KEY` | — | Chave para os agentes de IA. Alternativa sem chave: `ant auth login` no computador que roda o Studio. Cada agente pode usar outra variável (campo "Variável da chave de API") |
| `RADAR_DAILY_QUOTA` | `10000` | Teto diário de cota que o Radar se permite gastar (a cota do Google é de 10.000 por dia e zera às 5h de Brasília). Diminua para sempre sobrar cota para Resultados e outliers |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` | — | Chaves dos avisos no celular (web push). Gere uma vez com `python tools/gerar_chaves_push.py` e coloque no `.env` e nas variáveis do Render. Nunca vão para o banco |
| `VAPID_SUBJECT` | — | E-mail de contato dos avisos no celular (`mailto:voce@exemplo.com`) |
| `YOUTUBE_API_KEY` | — | Chave da YouTube Data API v3 para Resultados, outliers e Radar. No servidor, deixe a chave **sem** a restrição "HTTP referrers" no Google Cloud. Sem ela, as páginas explicam como configurar |
| `AGENT_SCHEDULER` | `1` | `0` = desliga a execução automática de agentes com intervalo (e a coleta diária do YouTube) |
| `LLM_MODE`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `LLM_API_BASE_URL`, `LLM_API_MODEL`, `LLM_API_KEY`... | ver `.env.example` | Motor LLM do orquestrador (também ajustável na tela) |
| `STUDIO_SECRET` | gerado e guardado no banco | Chave que assina os tokens de login. Defina no `.env` em produção (texto longo e aleatório) |
| `SESSION_DAYS` | `30` | Validade do login em cada aparelho |
| `ALLOW_SCRIPT_AGENTS` | `0` | `1` = permite agentes do tipo Script (só arquivos da pasta `agents/scripts`) |
| `WEBHOOK_ALLOW_PRIVATE` | `0` | `1` = deixa agentes Webhook chamarem `localhost` e a rede interna (ex.: n8n ou Ollama no mesmo computador). Desligado, só endereços públicos; `169.254.x` (metadados da nuvem) fica sempre bloqueado. Deixe `0` no Render |
| `LLM_ENV_ALLOW` | — | O campo "variável da chave" do Motor LLM só aceita nomes com prefixo `LLM_` (ou o `LLM_API_KEY_ENV`). Outros nomes, só se listados aqui, separados por vírgula |
| `LLM_ALLOWED_HOSTS` | — | Domínios extras que podem receber a chave da API do Motor LLM, separados por vírgula. A chave só é enviada ao domínio de `LLM_API_BASE_URL` e aos listados aqui; se alguém trocar a URL na tela por outro domínio, o Studio recusa e não envia a chave. As URLs do Motor LLM também passam pela mesma proteção dos webhooks (rede interna só com `WEBHOOK_ALLOW_PRIVATE=1`; o `OLLAMA_BASE_URL` do `.env` é sempre aceito) |
| `PUSH_ALLOWED_HOSTS` | — | Domínios extras aceitos como serviço de push. Por padrão só os dos navegadores (Google/Chrome, Mozilla/Firefox, Apple/Safari e Microsoft/Edge) |

**Login:** 5 senhas erradas seguidas para o mesmo diretor trancam o login dele por 15 minutos (resposta 429). Cabeçalhos de segurança (CSP, `X-Frame-Options`, `nosniff`, HSTS atrás de HTTPS) são enviados em todas as respostas, exceto na documentação `/docs`. Webhooks e o Motor LLM conectam no mesmo IP que foi conferido (proteção contra DNS rebinding) e não usam proxy do sistema; avisos no celular só são enviados para os serviços de push dos navegadores.

### TI & IA (agentes)
Menu **TI & IA** → **+ Novo agente** → escolha um modelo pronto (gerador de pautas, roteirista, analista, relatório de KPIs, resumo de avisos, backup, webhook, script, checklist) e ajuste.

| Execução | O que faz |
|---|---|
| IA (Claude) | Chama a API da Anthropic com instruções de sistema e um modelo de prompt com variáveis (`{{canal}}`, `{{plataforma}}`, `{{itens}}`, `{{kpis}}`, `{{input}}`...) |
| Ação interna | Roda offline: relatório de KPIs, resumo de avisos, resumo de produção, backup do banco (`data/backups`) |
| Webhook | Envia o contexto para uma URL (n8n, Make, Zapier, outro provedor de IA). Tokens via `${WEBHOOK_NOME}` de ambiente (só variáveis com o prefixo `WEBHOOK_` ou listadas em `WEBHOOK_ENV_ALLOW`) |
| Script | Executa um arquivo de `agents/scripts` (Python ou outro), recebendo a entrada no stdin e o contexto em `STUDIO_CONTEXT` |
| Manual | Procedimento/checklist registrado como execução |

> ⚠️ **Webhook para o próprio computador ou rede interna.** Por segurança, agentes Webhook só chamam endereços públicos. URLs como `http://localhost:5678` (n8n), `http://127.0.0.1:11434` (Ollama) ou `http://192.168.x.x` são recusadas com o aviso "Webhook bloqueado: … é um endereço interno". Em instalação local, para liberar, coloque `WEBHOOK_ALLOW_PRIVATE=1` no `.env` e reinicie o Studio. **No Render, não ative**: deixe a variável ausente ou `0`. O endereço `169.254.x.x` (metadados da nuvem) fica bloqueado sempre.

| Trabalhador (Ollama/API) | Agente do orquestrador: plano, ferramentas autorizadas e loop de execução (ver abaixo) |

O resultado pode virar **nota** ou **tarefa** num módulo. Agentes com intervalo rodam sozinhos enquanto o Studio estiver aberto. Chaves e tokens **nunca** são gravados no banco: só o nome da variável de ambiente.

### Calendário editorial (`#/calendar`)
Atalho na Produção e no Menu da Diretoria. Visão de **mês** ou **semana**, com filtros por time, plataforma e responsável:

- ✅ **publicado** (data em que foi ao ar; se o item foi concluído sem essa data, o dia em que foi concluído);
- 📅 **planejado** pelo campo **"Publicar em"** do item, com cor de risco: em risco (vai ao ar em até N dias e não chegou à última etapa, ou está bloqueado) e atrasado (a data passou e não foi publicado);
- ⏳ prazo de produção, opcional ("Prazo" é até quando fica pronto; "Publicar em" é quando vai ao ar).

Clicar num item abre a edição; clicar num dia vazio cria um item já com a data. No celular a grade vira uma lista de dias.

**Constância:** em cada plataforma do time dá para definir a **meta de publicações por semana** (Canais → time → ✎ na plataforma). O calendário mostra, semana a semana, publicados + planejados contra a meta e marca os buracos.

**Avisos (1 vez por dia, enquanto o servidor está acordado):**
- **Canal sem publicar:** a plataforma passou da meta (dias entre publicações + 1 de folga) ou, sem meta, dos dias definidos em Ajustes (padrão 7). Plataformas que nunca publicaram e não têm meta não avisam. Repete no máximo 1 vez por semana.
- **Publicação em risco:** item planejado para os próximos dias (padrão 2, em Ajustes) fora da última etapa ou bloqueado. Avisa 1 vez por data planejada.

### Cortes: do vídeo longo para Shorts, Reels e TikTok
No card do item longo (e na edição dele), o botão **✂** abre os cortes:

1. Escolha quantos (1 a 5), a duração (30, 45, 60 ou 90 s), as plataformas e as datas (1º corte em tal dia, os seguintes a cada N dias).
2. A IA lê o **Roteiro aprovado** na esteira e o briefing do canal e propõe cada corte com título, gancho dos 3 primeiros segundos, roteiro curto, trecho de origem, texto na tela e chamada para o longo. Motores, em ordem: API do Claude (`ANTHROPIC_API_KEY`) → Motor LLM (ex.: Groq) → manual (copiar o prompt para o claude.ai e colar a resposta). O prompt fica em `backend/app/prompts/salas/cortes.md`.
3. Revise, edite ou desmarque e clique em **Criar**. Cada corte vira um item do mesmo time, formato Short, com o roteiro no briefing, a data "Publicar em" (aparece no Calendário) e começando na **etapa seguinte ao Roteiro**.

O card do longo mostra quantos cortes tem (✂ 2) e cada corte mostra "corte de: …". Excluir o longo não apaga os cortes (só tira a ligação). Criar cortes é de quem edita o time; gerar a proposta também pode o responsável pelo item.

### Salas da esteira (Esteira Animação 2D)
| Etapa | Sala | O que entrega | Aprovação |
|---|---|---|---|
| 1. Pesquisa | `pesquisa.md` | ideias de vídeo com pergunta central, gancho, thumb e fontes | escolher 1 ideia |
| 2. Roteiro | `roteiro.md` | roteiro longo e Short com `[VISUAL]`, `[DIRETOR]`, contas e fontes | ângulo autoral e fontes |
| 3. Embalagem | `embalagem.md` | títulos e conceitos de thumb + prompt da imagem | escolher título e thumb |
| 4. Plano de animação | `producao.md` | biblioteca de assets (com prompts) e lista de cenas com narração, tempo e movimento | revisar as cenas |
| 5. Animação / Edição | `edicao.md` | narração por cena para gravar/TTS, timeline, trilha e efeitos livres, exportação e pontos para a Revisão; as **legendas .srt** o Studio monta sozinho (até 2 linhas de 42 caracteres, quebrando em fim de frase e vírgula) | conferir o pacote |
| 6. Revisão | `revisao.md` | veredito, checagem de fatos, promessa do título, ângulo autoral na fala, riscos e roteiro de conferência | conferir depois de assistir |
| 7. Publicação | `publicacao.md` | descrição, capítulos, tags e pendências (recebe o veredito da Revisão) | checklist |

A Esteira já instalada antes das salas de Edição e Revisão recebe essas salas sozinha no primeiro start (só se a etapa estiver sem agente; uma vez por sala, marcada em `app_settings`).

### Aprovados (`#/package`)
Botão **Aprovados** na Produção (ao lado de Calendário e Pipelines). Escolha o time e o vídeo: cada etapa aprovada aparece em ordem, mesmo depois de o card avançar ou ser publicado, com botões para levar o material para fora do Studio:

- **Roteiro:** copiar o roteiro. **Embalagem:** copiar título e prompt da thumb (IA de imagem).
- **Plano de animação:** copiar os prompts dos assets (gere cada um uma vez e reaproveite) e as cenas (tempo, cena, movimento, texto na tela) para a IA de animação.
- **Edição:** quadro **Narração para o ElevenLabs**, por cena ou inteira, no formato do **modelo de voz** escolhido: *Multilingual v2 / Flash* (`[pausa]` vira `<break time="0.5s" />`) ou *Eleven v3 / v4* (audio tags `[pause]`, ênfase em maiúsculas). **Baixar .srt** do longo e do Short.
- **Revisão:** copiar o roteiro de conferência. **Publicação:** copiar descrição, capítulos e tags. Toda etapa tem **Copiar JSON**.

**Remover etapa / Limpar tudo** (dono do time ou collab, com confirmação): a versão aprovada daquela etapa sai dos Aprovados e deixa de ir para as salas seguintes; as etapas **anteriores** continuam aprovadas. Se o item já passou da etapa (ou foi publicado), ele **volta para ela** para ser refeita (o checklist zera). Limpar tudo faz isso com todas e volta o item para a primeira. Nada é apagado do banco: a versão fica como **REMOVIDA** no histórico da etapa e a ação vai para o histórico do item. API: `GET /api/package`, `GET /api/items/{id}/package`, `POST /api/items/{id}/package/remove`.

### Checklist antes de publicar
Ligado por padrão (**Ajustes → Checklist antes de publicar**). Ao clicar em **Concluir** na **última etapa** (quando o item conta como publicado), abre uma janela com as perguntas; o item só publica quando todas estiverem marcadas como **ok** ou **não se aplica**. Quem confirmou fica no histórico (💬) do item.

- Perguntas padrão: originalidade, variedade entre vídeos, músicas e trechos de terceiros, personagens protegidos, fatos conferidos, declaração de conteúdo sintético e título/miniatura honestos. Dá para editar a lista em Ajustes (uma por linha, até 15).
- Se a esteira com IA marcou `declarar_ia` (Embalagem, Plano de animação ou Publicação), a janela mostra o alerta para marcar "conteúdo alterado ou sintético" no upload.
- A regra vale no servidor: concluir a última etapa ou aprovar a IA nela sem o checklist responde 409 (`code: checklist_required`), inclusive por integrações.
- Se o item voltar para retrabalho (ou for reaberto), confirma de novo na próxima publicação.
- Desligado, o Concluir funciona direto, como antes; a lista de perguntas fica guardada.

### Integrações (n8n, Make, Zapier) → Studio
O caminho **Studio → n8n** é o agente Webhook (acima). Para o **n8n criar coisas no Studio**, use uma chave de integração:

1. **Ajustes → Integrações (n8n, Make...) → + Nova chave**: dê um nome e marque o que ela pode fazer (ler canais, criar tarefas, ideias, itens de produção, mandar avisos para o Correio).
2. Copie o token `stk_...`: ele **só aparece uma vez**. No banco fica apenas o hash.
3. No n8n, nó **HTTP Request** com **Header Auth**: `Authorization` = `Bearer stk_...`.

| Escopo | Rota |
|---|---|
| (qualquer chave) | `GET /api/integrations/me` (testar a chave) |
| Ler canais | `GET /api/channels` e `GET /api/channels/{id}` |
| Criar tarefas | `POST /api/tasks` |
| Criar ideias | `POST /api/ideas` |
| Criar itens de produção | `POST /api/items` |
| Avisos | `POST /api/integrations/notify` com `{"title", "body", "channel_id"?, "director_id"?, "link"?}` (sem destino: vai para o dono da chave) |

A chave age como o diretor que a criou (mesmas regras de edição) e só nas rotas dos escopos: qualquer outra responde 403, inclusive criar ou revogar chaves. Limite de 60 chamadas por minuto por chave (429). O que a integração faz aparece no Correio com "· via nome-da-chave" e chega também ao dono. Revogar em Ajustes corta o acesso na hora.

### Esteira com IA, Resultados, Ideias & Radar e avisos no celular
- **Esteira com IA por etapa:** em **Pipelines**, "🤖 Instalar Esteira Animação 2D" cria o pipeline Pesquisa → Roteiro → Embalagem → Plano de animação → Animação/Edição → Revisão → Publicação com os agentes das salas (prompts em `backend/app/prompts/salas`). No quadro, o botão **IA** (robô) do card gera versões (API da Anthropic) ou monta o prompt para colar no claude.ai; aprovar conclui a etapa e dá o XP. O **🤖 Briefing da IA** do canal diz aos agentes idioma, tom e estilo visual. Cada sala recebe só o que as etapas **anteriores** aprovaram (a escolha feita, não as opções descartadas).
- **Resultados** (botão em Dados e no canal): com `YOUTUBE_API_KEY`, cada vídeo publicado é comparado com a mediana do próprio canal (mesmo formato, 7 dias ou mais). Coleta 1 vez por dia; inscritos e views entram na Foto do Dia.
- **Radar de Nichos** (Sala do Diretor → Menu da Diretoria → Ideias & Radar → 📡 Radar · Outliers), fases 1 e 2: pesquisas no YouTube (Rápido ~370 unidades, Profundo ~1.130 com uma 2ª rodada de termos tirados dos títulos achados, Personalizado com termos e links, Atualizar favoritos). Cada canal achado ganha notas de 0 a 100 (crescimento, desempenho, recorrência, maturidade, como no hub) e cada vídeo que passa do corte escolhido (ex.: 5× a mediana do próprio canal nos longos, 10× nos Shorts; no máximo 3 por canal; só categorias do YouTube compatíveis com o tema) **vira outlier sozinho**, depois de a **IA conferir o tema** dos títulos (com `ANTHROPIC_API_KEY` é automático; sem ela, a pesquisa espera com "Copiar prompt / Colar resposta"). A pesquisa roda em segundo plano e retoma de onde parou; o Radar tem teto próprio de cota (`RADAR_DAILY_QUOTA`, padrão 10.000) e o medidor mostra o gasto do dia.
- **Subnichos** (Radar, fase 2; Ideias & Radar → Ver subnichos): no fim de cada pesquisa o Radar junta vídeos de canais diferentes que repetem o mesmo par de palavras no título (pelo menos 3 vídeos de 2 canais; sem IA). A IA dá um nome legível, os padrões de título e 3 temas novos (com `ANTHROPIC_API_KEY` sozinha; sem ela, "Copiar prompt / Colar resposta"). Cada tema vira ideia com os vídeos de exemplo como referência. Não gasta cota.
- **Cota do YouTube hoje**: o painel do Radar mostra o gasto do dia (Radar, Resultados e outliers), o teto e a hora em que zera. Uma busca custa 100 unidades; ler canais e vídeos custa 1 a cada 50.
- **Avisos no celular** (Ajustes → Avisos no celular): cada diretor ativa nos aparelhos dele ("Ativar neste aparelho", "Enviar teste") e escolhe os tipos (por padrão: atribuições, mensagem direta, comentário, versão da IA pronta, vídeo em destaque, item bloqueado). Respeita o liga/desliga do Correio. Precisa de HTTPS (o endereço do Render serve) e das chaves `VAPID_*`; no iPhone (iOS 16.4+), primeiro "Adicionar à Tela de Início". No plano grátis do Render o servidor dorme após 15 min sem uso: os avisos de ações de vocês chegam, mas os do agendador (coleta diária, vídeo em destaque, Radar) só rodam com ele acordado.
- **Ideias & Radar** (no Menu da Diretoria, na Sala do Diretor): banco de ideias ("virar item" cria o card), **outliers** (com a chave do YouTube, basta o link: o Studio calcula o multiplicador) e **insights** dos diretores. A Sala de Pesquisa recebe os outliers do canal, do nicho e os gerais; Pesquisa e Embalagem recebem os insights marcados com 🤖. As ideias que a Pesquisa sugere e vocês não escolhem ficam guardadas no banco.

### Orquestrador de agentes (Ollama local ou API)
Abas **Motor LLM · Criador · Executor** dentro de TI & IA.

1. **Motor LLM**: escolha *Local (Ollama)* ou *API externa* (qualquer endpoint compatível com OpenAI: `base_url`, modelo, chave). A tela mostra se o Ollama está online, lista os modelos instalados (`/api/tags`), permite trocar o modelo ativo, ajustar temperatura/máx. tokens/tempo limite, ligar o **fallback** para o outro modo e testar a conexão.
   - No notebook: instale o [Ollama](https://ollama.com), depois `ollama pull qwen2.5:3b` (ou `llama3.2:3b`). Com mais RAM: `qwen2.5:7b` ou um modelo próprio importado no Ollama.
   - Padrões vêm do `.env` (copie `.env.example` para `.env`); o que for ajustado na tela vale por cima ("Voltar ao .env" desfaz). A chave da API fica só no `.env` (`LLM_API_KEY`), nunca no banco.
2. **Criador**: descreva o trabalho (ex.: "revisar documentos e extrair divergências") e clique **Gerar Agente**. O modelo devolve um JSON validado (nome, papel, system_prompt, ferramentas, passos, critério de conclusão, máx. de passos); JSON inválido ou ferramenta fora do catálogo geram nova tentativa automática. Revise, edite e **Salve** (vira um agente do hub, reutilizável, com escopo de time e agendamento).
3. **Executor**: escolha o agente, cole o texto ou carregue um arquivo (txt, md, csv, json...) e execute. Cada passo mostra pensamento, ferramenta chamada, argumentos, resultado e a resposta final; tudo fica no histórico.

Ferramentas do catálogo (somente leitura/cálculo, sem rede e sem arquivos): `analisar_texto`, `comparar_textos` (separe dois documentos com uma linha `---`), `calcular` (expressões seguras, estatísticas, validação de faixa), `gerar_relatorio` e `consultar_studio`. Para criar novas, registre em `backend/app/services/worker_tools.py`.

### Banco na nuvem (Supabase / PostgreSQL)
Útil para os 3 diretores usarem os mesmos dados de computadores diferentes.

1. No Supabase: **Connect → Connection string → Shared pooler** e copie a URL (porta 5432).
2. Na pasta do Studio, copie `.env.example` para `.env` e preencha:
   ```
   DATABASE_URL=postgresql://postgres.SEU_PROJETO:SUA_SENHA@aws-1-us-west-2.pooler.supabase.com:5432/postgres
   SEED_DEMO=0
   ```
   Pode colar a senha como está: caracteres especiais (`@ : / # ?`) são codificados automaticamente. `postgres://`, `postgresql://` e `postgresql+psycopg://` são aceitos.
3. Para levar os dados que já estão no seu SQLite local, rode **uma vez** `Copiar dados para o banco do .env.bat` (ou `python tools/migrar_banco.py`). O destino precisa estar vazio; `--substituir` apaga e copia de novo.
4. Inicie o Studio normalmente. As tabelas são criadas na primeira execução.

O arquivo `.env` fica fora do git (`.gitignore`): nunca publique a senha. O agente "Backup do banco" só faz cópias de SQLite; no Supabase use os backups do próprio painel.

**Segurança no Supabase:** ao subir com Postgres, o Studio liga o RLS (Row Level Security) em toda tabela do schema `public` que ainda não tem. O Studio entra como dono das tabelas e não é afetado; a API do Supabase (chave anon) fica sem acesso. Se algum dia um app precisar ler pela API, crie uma regra (policy) para ele.

**Desempenho do banco:** os índices dos filtros mais usados (Correio, Produção, Tarefas, Radar e chaves estrangeiras) ficam declarados em `backend/app/models.py` (`PERFORMANCE_INDEXES`) e o `db.migrate` cria os que faltam em bancos que já existem, sem apagar nada. As listas carregam o que precisam de uma vez (sem uma consulta por time ou por item) e leituras repetidas no mesmo pedido (permissões, configurações) usam um cache que se apaga a cada gravação (`services/request_cache.py`). O teste `backend/tests/test_performance_paths.py` garante que as listas não fazem mais consultas quando os dados crescem.

### Testes
```bash
pip install -r requirements-dev.txt
```

```bash
python -m pytest backend/tests -q
```

Para rodar a mesma suíte num PostgreSQL descartável (nunca no banco de produção, ela apaga as tabelas):

```bash
TEST_DATABASE_URL=postgresql://postgres@localhost:5432/studio_test python -m pytest backend/tests -q
```

### Acesso pela rede local (3 diretores em máquinas diferentes)
```bash
HOST=0.0.0.0 python run.py
```
Cada diretor abre `http://IP-DA-MÁQUINA:8000`, toca na própria sala e digita a senha. O login fica salvo naquele navegador até sair ou trocar a senha.

---

## 2. Como funciona o XP
- **Tarefa concluída** → XP da tarefa (ou o padrão de Ajustes, 20).
- **Etapa de produção concluída** (botão "▶ Concluir" no quadro) → XP da etapa, definido no pipeline. Vale **uma vez por item e etapa**: voltar uma etapa e avançar de novo não duplica o XP. Arrastar o card só reposiciona e não dá XP.
- **Reabrir uma tarefa** estorna o XP (o histórico continua registrado).
- **Curva de level**: o level 1→2 custa 100 XP e cada level seguinte custa 25% a mais. Os dois valores são configuráveis em Ajustes, que também mostra a tabela da curva.

---

## 3. Deploy no Render (plano grátis) + Supabase

É assim que o Studio está no ar hoje.

1. **Render → New → Web Service** e escolha este repositório e a branch publicada.
2. Language **Docker** (usa o `Dockerfile`), região **Oregon (US West)** (perto do Supabase us-west-2), instância **Free** e, em Advanced, **Health Check Path** `/api/health`. A porta é a que o Render informa.
3. **Environment**: `DATABASE_URL` (Supabase → Connect → Session pooler, com a senha), `SEED_DEMO=0`, `YOUTUBE_API_KEY`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`, `STUDIO_SECRET` e, quando houver, `ANTHROPIC_API_KEY`. `STUDIO_SECRET` é recomendado (texto longo e aleatório, ex.: `python -c "import secrets; print(secrets.token_urlsafe(48))"`): sem ele, a chave que assina os logins fica guardada no banco, e quem lê o banco poderia criar logins. Ao definir, todos entram de novo uma vez.
4. **Deploy**. Na primeira subida o Studio cria as tabelas e os índices que faltam e liga o RLS; nada é apagado. Cada push na branch publica sozinho.

Cuidados:
- **Um servidor por banco.** Dois serviços ligados no mesmo `DATABASE_URL` rodam a coleta diária e as pesquisas do Radar em dobro. Ao trocar de serviço, suspenda o antigo.
- **Plano grátis do Render**: o servidor dorme após 15 min sem uso e o primeiro acesso depois disso pode levar 50 s ou mais. Enquanto dorme, o agendador (coleta diária, vídeo em destaque, Radar) fica parado.
- A conta grátis do Render tem um membro só: quem é dono do serviço é quem edita as variáveis.

## 3b. Deploy em domínio próprio

A aplicação é um único processo (API + frontend estático). Caminho recomendado:

1. **Banco**: crie um PostgreSQL gerenciado, instale o driver (`pip install "psycopg[binary]"`) e defina `DATABASE_URL=postgresql+psycopg://...`. As tabelas são criadas na inicialização. Para evoluções de schema em produção, adote **Alembic** (os modelos já estão prontos para isso).
2. **Container**: o `Dockerfile` incluso gera a imagem:
   ```bash
   docker build -t studio16 .
   ```
   ```bash
   docker run -p 8000:8000 -e DATABASE_URL=... studio16
   ```
   Serve em Fly.io, Render, Railway, uma VPS com Docker etc.
3. **HTTPS + domínio**: aponte o DNS (`studio.seudominio.com`) e coloque um proxy com TLS na frente (Caddy, Nginx + Let's Encrypt, ou o TLS da própria plataforma). Exemplo com Caddy:
   ```
   studio.seudominio.com {
       reverse_proxy 127.0.0.1:8000
   }
   ```
4. **Autenticação**: cada diretor entra com senha (PBKDF2) e recebe um token assinado (`Authorization: Bearer`). Online, defina `STUDIO_SECRET` e sirva só por HTTPS. O escritório (nomes e contagens) é público; todo o resto exige login. Trocar a senha derruba as sessões antigas.
5. **Backups**: snapshots diários do PostgreSQL. Em SQLite, basta copiar `data/studio.db`.

---

## 4. Port para iOS e Android

O frontend não tem build e só fala com o backend por `frontend/js/api.js`. A URL base da API vem de `window.STUDIO_API_BASE`, da tela **Ajustes → Conexão** ou da mesma origem. A interface já é responsiva (navegação inferior no celular, áreas seguras, alvos de toque grandes).

**Fase 1 — PWA (sem loja):** com o sistema no domínio em HTTPS, abra no celular e use "Adicionar à tela inicial". O `manifest.webmanifest` e o `sw.js` já estão prontos: o app abre em tela cheia e o "shell" fica em cache.

**Fase 2 — Lojas com Capacitor:**
```bash
npm i @capacitor/core @capacitor/cli @capacitor/ios @capacitor/android
```

```bash
npx cap init Studio16 com.seudominio.studio16 --web-dir=frontend
```

```bash
npx cap add ios && npx cap add android
```
- Em `frontend/index.html`, defina `<script>window.STUDIO_API_BASE="https://studio.seudominio.com"</script>` antes do `app.js` (ou configure na tela Ajustes).
- Mantenha `capacitor://localhost` (iOS) e `http://localhost` (Android) em `CORS_ORIGINS`.
- Os ícones PNG de 192 e 512 px (e o `apple-touch-icon`) já estão em `frontend/icons`; para as lojas, gere os de 1024 px a partir de `frontend/icons/icon.svg` com `@capacitor/assets`.
- `npx cap open ios` (Xcode) / `npx cap open android` (Android Studio) para compilar e publicar.

**Avisos no celular:** já funcionam pelo navegador (web push, ver "Avisos no celular" acima), sem loja. Num app de loja com Capacitor, o caminho seria `@capacitor/push-notifications` usando o mesmo envio do Correio.

**Fase 3 (opcional):** cache offline de leitura.

---

## Estrutura
```
backend/app/        API FastAPI (rotas → serviços → repositórios → modelos)
backend/app/prompts/salas/   prompts dos agentes da esteira (pesquisa, roteiro, embalagem, producao, edicao, revisao, publicacao, cortes)
backend/tests/      testes pytest
frontend/           SPA 16-bit (HTML/CSS/JS), PWA
docs/               arquitetura
agents/scripts/     scripts executáveis por agentes (opt-in)
run.py              inicia o servidor (--open abre o navegador)
*.bat, iniciar.sh   lançadores; tools/build_portable.ps1 gera o modo portátil
tools/              gerar_chaves_push.py (chaves VAPID), migrar_banco.py (SQLite → Supabase)
Dockerfile          imagem de produção
```
