# ROTAV3 — sistema de roteirização

Sistema de roteirização de entregas e coletas da ROTAV3 Systems: pedidos a partir das notas
fiscais, mapa, rotas pelo peso e pela capacidade de cada veículo, histórico das rotas,
motoristas e assistente de IA.

## Estrutura

| Pasta / arquivo | O que é | Onde roda |
|---|---|---|
| `index.html` | A tela do sistema (um arquivo só: HTML, CSS e JavaScript) | GitHub Pages |
| `motorista.html` | A página do motorista (abre pelo link da rota, sem senha) | GitHub Pages |
| `assets/` | Logo, ícone do site e ícones 3D (Fluent Emoji, licença MIT) | GitHub Pages |
| `assets/veic/` | Desenho dos cinco veículos da frota (SVG próprio) | GitHub Pages |
| `backend/` | Servidor de rotas em Python (FastAPI + OR-Tools + IA) | Railway |
| `tests/` | Testes: `tests/tela` (Playwright) e `tests/notas` (notas de exemplo) | Só no computador |
| `firebase/database.rules.json` | Regras de acesso do banco (Realtime Database) | Console do Firebase |

Banco e login: Firebase, projeto `slog-pedidos` (Realtime Database + Authentication).

## Como o acesso funciona

1. A pessoa entra com **e-mail e senha** (Firebase Authentication).
2. O sistema confere se o usuário está **liberado** em `acesso/<código do usuário>` = `true`.
   Quem entra sem estar liberado vê a tela "Acesso aguardando liberação" com o código para
   mandar ao administrador.
3. As **regras do banco** (`firebase/database.rules.json`) só deixam ler e gravar quem está
   liberado. Ninguém consegue se liberar sozinho: `acesso/` só é alterado pelo console.
4. O **servidor** confere o mesmo login em toda chamada (menos `/status` e `/health`), perguntando ao
   próprio Firebase se aquele token pode ler `acesso/<código>` (`backend/auth_firebase.py`).

## Entregas e coletas

- Cada pedido é uma **entrega** (do centro de distribuição para o destinatário) ou uma
  **coleta** (do remetente para o centro de distribuição). Pedido antigo, sem tipo, é entrega.
- **Importar** (página Pedidos): escolha "Estas notas são: Entregas | Coletas" e selecione um ou
  vários arquivos (XML da NF-e, Excel, CSV ou PDF).
  - XML: entrega usa o endereço do **destinatário** (ou o grupo `entrega`, se a nota tiver);
    coleta usa o endereço do **emitente** (ou o grupo `retirada`). Peso = soma do peso bruto dos
    volumes (`transp/vol/pesoB`). CT-e e eventos são recusados com aviso.
  - Excel/CSV: uma coluna `tipo` com "coleta" ou "entrega" vale linha a linha; vazia = o que foi
    escolhido na tela.
  - PDF do DANFE: lê nome, endereço, bairro, CEP, município, UF, volumes e peso pela posição na
    página (ver "O PDF da nota passou a ser lido de verdade"). É experimental e pede confirmação;
    nota sem CEP e sem município não entra.
  - Nota que já saiu para rota (despachada/entregue) não é alterada se for importada de novo.
- **Chave no banco** (`pedidos_rota/<chave>`): entrega = chave de acesso da NF-e (44 dígitos) ou o
  número da nota (planilha); coleta = `C_` + o mesmo. Assim a coleta e a entrega da mesma nota
  convivem, e notas de mesmo número de emitentes diferentes não se sobrescrevem (no XML).
- **Filtro** Todos / Entregas / Coletas nas páginas Pedidos e Mapa.
- **Roteirização**: escolha Entregas, Coletas ou Entregas e coletas. Na viagem mista, o veículo
  sai com as entregas, faz todas elas e só depois as coletas: a carga a bordo nunca passa da
  capacidade (peso das entregas na saída; peso das coletas no fim). Se esse modelo falhar por
  qualquer motivo, o servidor refaz somando entregas + coletas na capacidade (mais conservador) e
  avisa na tela (`regra_carga` na resposta do `/solve`).

## Pedido à mão e local no mapa

- **Novo pedido** (página Pedidos): entrega ou coleta, nota/nº do pedido, cliente, CEP, rua e
  número, bairro, cidade, UF, peso, volumes e urgente. O CEP completa rua, bairro, cidade e UF
  (ViaCEP) sem apagar o que já foi digitado. Grava em `pedidos_rota/<chave>` com
  `origem: "manual"` e `criadoEm`.
- **Editar**: toque no pedido (na lista da região ou no pino da página Mapa). Trocar entrega ↔
  coleta muda a chave (`C_`), copiando os outros campos da nota (chave da NF-e, remetente…).
  Pedido que já saiu em rota abre só para leitura ("devolva a rota para mudar").
- **Excluir**: só pedidos pendentes, com confirmação.
- **Local no mapa**: "Buscar pelo endereço" usa a mesma ordem da importação (veja "Como o
  sistema acha o endereço" abaixo) e diz o que achou: o número, só a rua, só o bairro ou só a
  cidade. O pino pode ser arrastado ou colocado com um toque no mapa (`geoManual: true`). Mudar só
  o cliente ou o peso mantém o local salvo; mudar o endereço sem marcar o ponto volta para o
  centro da cidade e o endereço é localizado em segundo plano.
- A página Pedidos avisa quantos pendentes estão sem local exato (sem ponto, ou só com o bairro
  ou a cidade) e marca cada um.
- Número repetido: pergunta antes de trocar; se a nota com esse número já saiu em rota, não deixa.
- Nos dados de exemplo (conta de demonstração sem notas próprias) e na demonstração com as regras
  antigas, as mudanças ficam só na tela. Cadastrar o primeiro pedido de verdade tira os pedidos de
  exemplo, como a importação.
- **Empresa de verdade sem nenhuma nota (21/11/2026)**: tela vazia ("Nenhum pedido pendente"), as
  rotas confirmadas dela e a frota do banco. Antes entravam os 86 pedidos fictícios, que para um
  cliente pareciam a operação dele (por exemplo, depois de apagar todas as notas no Firebase para
  subir de novo). Teste: `t_vazio`.
- O Nominatim recebe no máximo 1 consulta por segundo (a política dele pede isso).

## Como o sistema acha o endereço (versão 3.7)

Para cada pedido, nesta ordem:

1. **Ponto já corrigido à mão para o mesmo endereço** (a empresa marcou o pino uma vez):
   usa direto, sem consultar o mapa.
2. **Endereço já localizado antes** (até 90 dias): usa direto.
3. **Rua + número** no Nominatim (OpenStreetMap), com o nome oficial da rua que o CEP dá
   (ViaCEP), a cidade e o estado. Só vale se o mapa devolver aquele número e se ele ficar a até
   6 km da rua do CEP (mais longe é provavelmente outra rua com o mesmo nome).
4. **CEP**: rua do CEP; sem a rua, o bairro; sem o bairro, a cidade.
5. **Sem CEP** (planilha ou pedido à mão): a rua na cidade; sem achar, a cidade.

O pedido guarda de onde veio o ponto em `geoPrec`: `numero`, `rua`, `bairro`, `cidade`,
`manual` (pino marcado no pedido), `lembrado` (ponto marcado antes para o endereço) ou
`endereco` (busca de antes da 3.7). `bairro` e `cidade` aparecem como "local aproximado" na lista,
no mapa e na rota.

- **Lembrar o ponto**: ao salvar um pedido com o pino marcado à mão, o ponto fica guardado em
  `empresas/<id>/config/locais/<chave>` (`{lat, lng, p: "manual", em}`) e os outros pedidos
  pendentes do mesmo endereço recebem o mesmo ponto. Notas novas do mesmo endereço já entram no
  ponto certo. Marcar de novo troca o ponto guardado.
- **Chave do endereço**: CEP (ou a cidade, sem CEP) + número + nome da rua sem acento, sem
  "Rua/Av." e com abreviações por extenso ("R. Dr. João Silva, 12" = "Rua Doutor João Silva, 12").
  Complemento ("- sala 2", "fundos") não entra. Sem o nome da rua, nada é guardado.
- O cache geral `geo_cache/<cep>` guarda só o resultado do CEP (dado público, sem número nem
  cliente); agora com a rua oficial e a precisão (`prec`). CEP gravado antes da 3.7 é procurado
  de novo uma vez para saber a precisão.
- Pedidos localizados só pelo CEP antes da 3.7 que têm número são procurados de novo uma vez: o
  ponto só muda se o número for achado (ou houver ponto marcado à mão para o endereço).
- Planilha: além de `tipo`, lê as colunas `endereço` (ou `logradouro`/`rua`), `número`
  (ou `nº`/`nro`), `bairro` e `uf`/`estado`.
- **Limite real**: o OpenStreetMap não tem o número de toda rua (em Guarulhos, muitas ruas não
  têm). Nesses casos o ponto fica na rua do CEP, e o jeito de acertar é marcar o pino uma vez.
- **Limite de uso**: o Nominatim público aceita no máximo 1 consulta por segundo e não é feito
  para uso pesado. Com muitas empresas importando muitas notas, trocar por um serviço pago de
  endereços ou um Nominatim próprio.
- Nenhuma regra nova no banco: `config` já pode ser gravado pela empresa.

## Entrada automática de pedidos (versão 3.7)

Para quem recebe pedido o dia todo e não quer ficar subindo arquivo. Fica na página
Pedidos, em **"Receber pedidos automaticamente"** (fechado por padrão). Dois caminhos,
que podem ser usados juntos:

**1. Por e-mail.** A empresa ganha dois endereços só dela, criados no botão
"Criar endereço de e-mail":

    pedidos.rotav3+<código>@gmail.com          → entregas
    pedidos.rotav3+<código>-coleta@gmail.com   → coletas

O cliente manda (ou a transportadora encaminha) o XML da NF-e para lá; aceita vários
anexos e .zip. O servidor lê a caixa a cada 1 minuto (IMAP, com senha de app) e grava
os pedidos. O código fica em `integracao_email/<código>` → `{eid}`; trocar o endereço
apaga o antigo na hora.

**2. Pelo sistema da empresa (API).** O botão "Gerar chave da API" devolve uma chave
`rv3_…` que **aparece uma vez só** (o banco guarda apenas o sha256, em
`integracao_chaves/<hash>`). Com ela:

    POST /entrada/xml       Authorization: Bearer <chave>   (XML no corpo, ou vários em multipart; ?tipo=coleta)
    POST /entrada/pedidos   Authorization: Bearer <chave>   {"tipo":"entrega","pedidos":[{nf,cidade,peso,...}]}

Regras das duas entradas:
- Os pedidos entram em `empresas/<id>/pedidos_rota` com `origem: "email"|"api"`, lidos
  com as mesmas regras da tela (mesma chave de pedido, mesma leitura da NF-e).
- **Pedido que já existe não é alterado**: reenviar a mesma nota não apaga edição nem
  local corrigido. Para mudar, use a tela.
- XML de cancelamento tira a nota dos pendentes; se já está em rota, fica e o aviso
  aparece nos recebimentos.
- Cada recebimento fica em `empresas/<id>/entrada_log` (últimos 100) e aparece em
  "Últimos recebimentos".
- Limite de 600 envios por hora por empresa; até 500 pedidos por envio; 20 MB por envio
  na API e 5 MB por XML no e-mail.
- Com a tela aberta, o pedido que chega aparece na hora, avisa no rodapé e é localizado
  no mapa sem recarregar.

Para ligar no servidor (Railway → Variables): `FIREBASE_SECRET` (já existe),
`ENTRADA_EMAIL_USUARIO`, `ENTRADA_EMAIL_SENHA` (senha de app do Google, 16 letras) e,
se quiser, `ENTRADA_EMAIL_IMAP` (padrão `imap.gmail.com`) e `ENTRADA_EMAIL_INTERVALO`
(padrão 60 s). Sem essas duas, só a entrada por API funciona, e `/status` mostra o que
está ligado em `entrada_automatica`.

## Buscar e excluir notas (nota cancelada, importada por engano…)

- **Buscar notas** (página Pedidos, também no celular): por NF, cliente, cidade, bairro ou
  endereço (sem acento), e por parte da chave de acesso ou do CEP. Vários números separados por
  espaço ou vírgula buscam uma lista de notas (NF com ou sem zeros à esquerda) e mostram as que
  não foram encontradas. A busca do topo (computador) usa a mesma busca.
- Marque as notas (ou "Selecionar todas") e toque em **Excluir notas**: confirmação, exclusão de
  uma vez no banco e **Desfazer** por 30 segundos (volta a cópia completa de cada nota).
  Nota **em rota** aparece, mas não pode ser marcada: devolva a rota na página Rotas antes.
- **XML de cancelamento**: importar o XML do evento de cancelamento da NF-e (tipo 110111 ou
  110112) acha a nota pela chave de acesso e pergunta se tira dos pendentes (com Desfazer). Se a
  nota já está em rota, avisa para devolver a rota; se não está no sistema, avisa. Carta de
  correção (110110) é recusada com mensagem.
- Excluir um pedido enquanto ele é localizado no mapa não o recria (a fila confere se ele ainda
  existe antes de gravar o local).

## Ajuste manual da rota (antes de confirmar a saída)

- Depois de gerar a rota, **Ajustar a rota** mostra, em cada parada: subir, descer, tirar da
  rota e (com mais de uma viagem) mover para outra viagem. Embaixo, **Adicionar parada** lista os
  pendentes desta viagem (mesmo tipo e data), com busca. Parada tirada continua pendente.
- A cada mudança, a tela estima na hora (linha reta) e pede ao servidor a medida da ordem nova
  (`POST /avaliar`: km e chegada em cada parada, pelo OSRM, com 15 min por parada e
  espera pela janela). Mudanças seguidas geram uma medição só. Sem resposta do servidor, fica a
  estimativa em linha reta, com aviso.
- **Otimizar a ordem**: o motor reordena só as paradas que estão na rota (todas continuam nela).
  **Desfazer ajustes** volta todas as viagens ao que o sistema montou.
- Avisos na rota: passa da capacidade (carga máxima a bordo), mais paradas que o limite, parada
  que chega depois do horário marcado. Ao confirmar com algum aviso,
  o sistema pergunta antes.
- Ao confirmar, espera a medição terminar e confere se todos os pedidos ainda estão pendentes
  (excluídos ou despachados em outra aba bloqueiam). A rota vai para `rotas_confirmadas` na ordem
  ajustada, com `ajustada: true`, e o link do motorista sai nessa ordem.
- Rota já confirmada não é editada (as baixas do motorista são guardadas pela posição da parada).
  Para mudar, use **Devolver** na página Rotas e gere de novo.
- Trocar de tela **não descarta** a rota em montagem (desde 23/11/2026): da escolha do veículo em
  diante, voltar à Roteirização mostra tudo como estava (rota gerada, ajustes, montagem no mapa).
  Só "Gerar outra rota" começa do zero. Fechar ou recarregar a página com rota gerada e não
  confirmada pede confirmação do navegador. Depois de confirmar a saída, a próxima visita começa
  uma rota nova. A rota fica na memória da página: recarregar a página ainda perde. Teste:
  `t_rota_rascunho`.

## Km rodado, tempo real e pinos aprendidos (versão 3.12)

O sistema passou a comparar o planejado com o que aconteceu na rua. Tudo depende do link do
motorista; sem ele, a rota continua só com o planejado.

- **Km do painel — saiu da tela do motorista em 18/11/2026.** O link pedia o odômetro na saída
  e na chegada, com foto, e gravava em `entregador/<código>/hodometro/{ini,fim}` e
  `fotos_hod/{ini,fim}`. Esse cartão foi removido: o motorista não digita mais nada. O escritório
  continua **lendo** `hodometro` e copiando para `rotas_confirmadas/<id>/km_painel`, e as rotas
  antigas continuam mostrando o número e as fotos; para rota nova, a coluna "Km painel" fica
  vazia e o km rodado vem só do caminho pelo GPS, abaixo.
- **Caminho pelo GPS.** Com a localização ao vivo ligada, o celular grava um ponto a cada 20 s ou
  75 m, só com precisão de até 50 m, em `entregador/<código>/trilha` (só acrescenta: `lat`, `lng`,
  `t`, `acc`, `v`). Quando todas as paradas têm baixa, o escritório manda para `POST /km-rastro`
  os pontos do caminho **e a posição de cada baixa** (com a hora da baixa), e guarda a resposta em
  `rotas_confirmadas/<id>/km_gps`. O botão "calcular pelo GPS" faz o mesmo à mão.
- **Limite que não tem como contornar numa página web:** nenhum navegador manda a posição de
  página escondida (especificação W3C de Geolocalização). Com a tela apagada ou com o Waze/Maps na
  frente, o caminho para; por isso a resposta separa o medido do estimado. Para diminuir o buraco:
  com a localização ligada, a página pede para a tela ficar acesa (Screen Wake Lock; o navegador
  solta quando a página sai da frente) e, quando o motorista volta para ela, lê a posição na hora.
  Sem caminho nenhum, mas com a posição das baixas, o km sai **estimado entre as baixas** pelas ruas
  (`km_gps.so_baixas: true`; não entra no "Km GPS" do relatório). Caminho contínuo só com app
  instalado (Capacitor com plugin de localização em segundo plano, com declaração e vídeo na Play
  Store): não feito.
- **`POST /km-rastro`** (`backend/km_rastro.py`). Limpa o rastro (precisão pior que 50 m, salto
  acima de ~160 km/h, ponto a menos de 15 m do anterior, que é o veículo parado tremendo), divide
  onde o sinal sumiu (mais de 3 min ou 3 km entre dois pontos), casa cada trecho com as ruas pelo
  OSRM `/match` em blocos de 100 pontos (**km medido**) e liga as lacunas pelo `/route` (**km
  estimado**). O raio mandado ao `/match` é a precisão ÷ 2, entre 5 e 25 m: o navegador dá o raio
  de 95% e o OSRM quer o desvio padrão. Quando o `/match` devolve o trecho em pedaços (parada de
  entrega, ponto ruim), o espaço entre eles também entra: até 200 m como medido, acima disso como
  estimado (pelo `/route` se passar de 300 m). Pedaço casado mais longo que 1,5 × o caminho dos
  próprios pontos + 500 m é volta inventada pelo casamento e entra como estimado. Devolve
  `km_total`, `km_medido`, `km_estimado`, `cobertura` (medido ÷ total) e `casado` (`false` =
  servidor de rotas fora, km em linha reta entre os pontos). Até 6.000 pontos por pedido. Segue o
  limite de 1 consulta por segundo do servidor público.
- **Planejado × realizado.** Na página Rotas, cada rota com link mostra: km planejado, do painel
  (alerta "confira as fotos" quando foge mais de 50% do planejado) e pelo GPS (com o % medido);
  o tempo entre duas baixas seguidas dividido pelo previsto (tira os 15 min de atendimento dos
  dois lados; mediana dos trechos); e quantas paradas foram feitas fora da ordem planejada. Os
  Relatórios trazem o mesmo bloco para o período, quatro colunas novas na tabela de rotas e cinco
  na planilha (km painel, km GPS, % casado com as ruas, tempo real ÷ planejado, fora da ordem).
  A impressão do relatório sai em paisagem.
- **Ajuste de tempo por empresa (`config/fator_tempo`).** O OSRM calcula o tempo sem trânsito.
  O administrador define, em Acessos → "Tempo de viagem de cada empresa", um número de 0,5 a 3
  que multiplica os tempos do OSRM no motor (`fator_tempo` em `/solve` e `/avaliar`). A sugestão
  vem das baixas dos últimos 60 dias (tempo real ÷ planejado × ajuste usado na rota, mediana) e
  só aparece com 20 trechos em 3 rotas medidas pelas ruas. A rota confirmada guarda o
  `fator_tempo` usado. O cliente vê o ajuste na confirmação e não pode mudar; a mudança vale na
  hora, mesmo com a página dele aberta. Demonstrações ficam de fora.
- **Custo da rota (`CUSTO_METRO_S`).** O motor passou a escolher a ordem pelo tempo de viagem
  mais 0,02 s por metro (antes, só a distância). Isso evita trocar uma avenida rápida por um atalho
  lento só porque é mais curto. Muda na variável `CUSTO_METRO_S` (0 = só tempo).
- **Pino aprendido nas entregas.** A baixa grava a posição com a precisão em
  `entregador/<código>/gps/<n>`. Quando duas rotas diferentes dão baixa "feito" no mesmo endereço
  com GPS de até 30 m, a menos de 50 m uma da outra, a mediana vira o ponto do endereço
  (`config/locais/<chave>`, `p: "aprendido"`, com o ponto que estava antes em `antes`). Ponto
  marcado à mão manda; baixa a mais de 5 km do pino (30 km se o pedido só tinha bairro ou cidade)
  é ignorada. Os pendentes do mesmo endereço passam para o ponto aprendido e as próximas notas já
  entram nele. O aprendizado é de cada empresa: um cliente não vê o ponto aprendido de outro.
- **Sem o número.** Pedido que o mapa achou só na rua (sem o número) ganha a etiqueta "sem o
  número" em Pedidos e no resultado da rota, um aviso na lista e uma linha na confirmação.

**Privacidade (LGPD).** O caminho pelo GPS é dado de localização do motorista. Só é gravado com a
localização ligada por ele, enquanto a página está aberta, e fica no nó do link. A página do
motorista tem "O que esta página grava" (o quê, quem vê, para quê). Falta, e depende de decisão
da ROTAV3 com orientação jurídica: o contrato de tratamento de dados com cada transportadora (ela
é a controladora; a ROTAV3, a operadora), o aviso completo ao motorista e o prazo para apagar os
pontos do caminho (a pesquisa de 14/11 sugere 90 a 180 dias para os pontos e o prazo do cliente
para o resumo e as fotos).

**Regras do banco:** esta versão grava nós novos no link do motorista (`hodometro`, `fotos_hod`,
`trilha`, `gps`). Enquanto as regras novas não forem publicadas, essas gravações são recusadas e o
resto funciona como antes (o motorista vê "Não deu para salvar o km").

## O tempo saiu da tela (16/11/2026)

A tela mostrava quanto a rota ia demorar, e o número confundia: três entregas apareciam como
"8h" porque a **espera de um pedido com hora marcada** entra na conta (o veículo fica parado até
abrir a janela do cliente). O motor continua calculando tempo — precisa dele para respeitar o
horário marcado e a jornada de 8 h, e o servidor continua devolvendo `mins` —, mas a tela não
mostra mais:

- o tempo total da viagem (resultado da roteirização, montagem no mapa, página Rotas, relatório
  e o KPI do painel, que virou "Km das rotas");
- os avisos "a viagem passa de 8 horas" e "perto das 8 horas de jornada";
- a previsão de chegada em paradas **sem hora marcada**, no escritório e na página do motorista.

O que ficou: **km, peso e quantidade de paradas**; a previsão de chegada **só nas paradas com
hora marcada**, junto da janela do cliente; e o aviso de parada que chega depois do horário
marcado. No relatório, "Tempo real ÷ planejado" e "Tempo entre as paradas" continuam, porque
medem o que **aconteceu** na rua, não uma previsão — e alimentam o ajuste de tempo por empresa.

## Teste de N dias com o sistema inteiro (17/11/2026)

Até aqui havia dois estados: **demonstração** (dados fictícios, com prazo) e **acesso
completo** (tudo real, para sempre). Faltava o do meio, que é o que o cliente pede:
*"me dá o sistema de verdade por três dias"*.

Demonstração não serve para isso, e de propósito — na conta de demonstração o sistema
**não cria link real de motorista** (usa o de exemplo e simula o veículo andando no mapa),
**não calcula km por GPS** e **desliga a entrada automática por e-mail**. Um teste com
essas três coisas fora não é teste.

Agora o prazo em `demos/<uid>.expira` vale para os **dois** papéis. Com acesso completo e
prazo gravado, a pessoa usa o sistema inteiro e a conta fecha sozinha no dia marcado; sem
prazo gravado, não vence (cliente pagante). Nada mudou no nó nem nas regras do banco.

Na tela **Acessos**:

- "Liberar completo" agora pergunta a empresa **e por quantos dias** (0 = sem prazo);
- a lista "Acesso completo" mostra `teste até 20/11` ou `venceu em 20/11`, com botão
  **Pôr prazo / Mudar prazo** ao lado de "Trocar empresa" e "Tirar acesso";
- "Virar cliente" pergunta o prazo novo em vez de herdar o vencimento da demonstração —
  sem isso, promover alguém no último dia da demonstração trancaria a conta na hora;
- quem tem acesso completo sai da lista "Acessos de demonstração", para não aparecer duas
  vezes.

A tela de vencimento passou a dizer "Seu acesso de teste terminou", que serve para os dois.

Testes: `tests/tela/t_prazo.js`.

## O mapa presta contas do que não mostra (17/11/2026)

"Os pedidos de coleta não aparecem no mapa." Os dois mapas desenham coleta certo — azul-
marinho com borda dourada no mapa geral, `pino coleta` no mapa de montar rota; há teste
para os dois. O que acontecia é que o mapa **esconde duas coisas e não dizia**:

- pedido **sem endereço exato** não vira pino: entra na bolha cinza da cidade;
- pedido **agendado para outro dia** some do mapa até o dia chegar.

Quem tem poucas coletas, e todas em endereço industrial sem número na rua, vê um mapa só
com os pinos verdes das entregas e conclui que a coleta sumiu do sistema. O contador em
cima ainda dizia "Coletas 10", o que piorava: dez existem, nenhuma aparece.

Agora, embaixo do mapa, uma linha fecha a conta de todo pedido do filtro:

> 94 pedidos têm pino próprio no mapa. 116 pedidos estão sem endereço exato (106 entregas
> e 10 coletas) e aparecem na bolha da cidade, sem pino próprio — toque no pedido e use
> **corrigir** para marcar o ponto. 7 estão agendados para outros dias e só aparecem no dia.

A quebra por tipo só aparece com o filtro em "Todos" (com o filtro em Coletas seria
repetir o que já está escrito no filtro), e a linha some quando não há nada escondido.

Achado de brinde: `lista.filter(_agendadoFuturo)` passa o índice do array como segundo
argumento, que em `_agendadoFuturo(o, dia)` é o dia — a partir do segundo item a conta
dava errado. Vale para `_saiHoje` também. As duas são as únicas funções de dois
argumentos usadas assim no arquivo; as outras (`_aprox`, `_semNumero`, `_idDe`,
`_manNoMapa`) recebem um só e estão seguras.

Testes: `tests/tela/t_mapa_coletas.js`.

## Km rodado: sem caminho gravado não existe km rodado (16/11/2026)

Duas rotas iguais, dirigidas por caminhos diferentes — uma dando várias voltas —, davam
**o mesmo km**. A conta estava certa; o problema era de onde vinha o número.

O km pelo GPS tem dois caminhos no `/km-rastro`:

1. **com a trilha gravada** pelo celular: casa os pontos com as ruas no OSRM `/match` e soma.
   Testado em `backend/tests/test_km_rastro.py`: 40 pontos em linha reta dão 2,9 km; os mesmos
   extremos dando 3 voltas num quarteirão dão 5,0 km. Ou seja, **com a trilha o km enxerga as
   voltas**;
2. **sem trilha nenhuma**, sobram as posições das baixas. Elas ficam longe no tempo, viram
   trechos de um ponto só e o km vira a ligação entre elas pelo `/route` — **o menor caminho
   entre as paradas**. Esse número sai igual por qualquer trajeto: não mede nada.

O caso 2 aparecia na mesma linha dos outros km, como `entre as baixas 31,2 km`, com a ressalva
em letra pequena. Lido de relance, parecia km rodado.

**Na tela do motorista** (`motorista.html`) o estado do caminho agora fica à vista durante a
rota, embaixo de "Localização ao vivo", porque falhar calado era o pior dos mundos:

- `Caminho: N pontos gravados.` — está indo;
- `⚠️ … este link não tem permissão para gravar` — o banco recusou. Acontece quando as regras
  do `firebase/database.rules.json` (nó `trilha`, versão 3.12) **não foram publicadas**: a
  localização ao vivo e as baixas continuam funcionando, só o caminho é recusado. Antes, três
  recusas e a página desistia sem avisar ninguém;
- `⚠️ O GPS está impreciso demais (±N m)` — nenhum ponto passa do limite de 50 m;
- `⚠️ O caminho parou de ser gravado (sem internet?)` — continua tentando e volta sozinho.

**No escritório**, a estimativa entre as baixas saiu da linha de km e virou aviso: "Sem km pelo
GPS nesta rota … esse número sai igual por qualquer trajeto — não mede o que foi rodado". O km
pelo GPS de verdade passa a mostrar também **quantos pontos** sustentam a medida. Uma rota cujo
km_gps ficou marcado `so_baixas` é recalculada uma vez por sessão, caso a trilha tenha chegado
depois. O relatório já ignorava o `so_baixas` e continua ignorando.

Testes: `tests/tela/t_trilha.js` e `TesteCaminhoImporta` em `backend/tests/test_km_rastro.py`.
O `push` do Firebase simulado passou a recusar caminho sem permissão, como o SDK de verdade.

## Faixa de demonstração retirada com os dados de exemplo (19/11/2026)

A pedido do Henrique (atrapalhava a apresentação), a faixa do topo "Conta de demonstração: dados
fictícios… Falar com a ROTAV3 · Saída das rotas…" **não aparece mais** enquanto a demonstração
mostra os pedidos de exemplo. Ela só aparece quando a pessoa importa as próprias notas, porque aí
diz onde elas ficam salvas e tem o botão "Voltar aos dados de exemplo". Os nomes do exemplo
continuam fictícios (e os motoristas "(exemplo)"); **na apresentação, dizer que os pedidos são de
demonstração**. Testes: `t_demo` (sem faixa no exemplo; com as notas, a faixa volta) e `t_prazo`.

## Sem a palavra "demonstração" na conta de demonstração; prazo conferido com a aba aberta (19/11/2026)

- A pedido do Henrique, para a apresentação: a conta de demonstração não mostra mais "demonstração"
  em lugar nenhum (tela, celular, link do motorista de exemplo). Onde é preciso deixar claro que os
  dados não são reais, ficou **"exemplo"**: "pedidos de exemplo" no card de pedidos, aviso nos
  Relatórios e na planilha, "Exemplo: o link abre a tela do motorista…" na página Rotas, posição
  "(simulada)" e "Rota de exemplo" na tela do motorista. O selo do topo "Pedidos de exemplo"
  ficou para quando a tela cai no exemplo por erro de leitura do banco (desde 21/11/2026, conta de
  verdade com o banco vazio vê a tela vazia). O alerta
  "Modo demonstração ativo" do painel saiu. Página Acessos (só o administrador) não mudou.
- **Revisão dos acessos:**
  - O prazo (demonstração e acesso completo com prazo, como o teste de 3 dias) era conferido só ao
    entrar. Com a aba aberta, o cliente seguia usando depois de vencer. Agora a tela confere de novo
    a cada 5 minutos e quando a aba volta para a frente, e mostra "Seu acesso de teste terminou"
    (`_vigiarPrazo`). As regras do banco continuam barrando a gravação só da **demonstração** vencida;
    o acesso completo vencido é barrado pela tela (para barrar no banco também, as regras teriam de
    olhar o prazo em `demos/` — fica para quando houver mais clientes em teste).
  - A mensagem pronta do acesso de demonstração pedia ao cliente para "informar o CEP do centro de
    distribuição em Roteirização", o que não existe desde a 3.11 (só o administrador define o CD).
    Agora pede o endereço para o Henrique configurar.
- Teste: `t_prazo` (prazo vencendo com a aba aberta), `t_login` (selo "Pedidos de exemplo").

## Ponto no mapa conferido: mesma cidade e mesma rua (19/11/2026)

Henrique viu, nas rotas de teste, pedido "de Guarulhos" com o ponto em outro lugar. A leitura das
notas estava certa (o XML é lido campo a campo); o erro vinha de **transformar o endereço em ponto**.
O Nominatim (OpenStreetMap) devolve o resultado **mais parecido**, não o certo, e o sistema aceitava
qualquer resposta. Conferido ao vivo: o CEP 07224-010 (Rua Umbuzeiro, Cidade Industrial Satélite)
voltava como "Rua São Sebastião do Umbuzeiro", em Vila Rio, a ~5 km, marcado como "rua" (exato).

Agora toda resposta do Nominatim é conferida (`_mesmaCidade`, `_mesmaRua`):

- **Mesma cidade** (e mesmo estado) que o CEP ou a nota dizem, pelos campos `city`/`town`/
  `municipality` do endereço que ele devolve.
- **Mesma rua**, quando se procurou uma rua (nome comparado sem acento, sem "Rua/Av." e com as
  abreviações por extenso). "São Sebastião do Umbuzeiro" ≠ "Umbuzeiro".
- A rua do CEP passou a ser procurada pela busca estruturada (rua + cidade + estado), como o número.
- O que não passa cai para o passo seguinte (bairro, depois cidade) e aparece como **"local
  aproximado · corrigir"**. Aproximado e dito é melhor do que errado com cara de certo; o ponto
  marcado à mão uma vez fica guardado para as próximas notas do endereço.
- **O que já estava gravado** (`GEO_VERSAO = 2`): CEPs do cache geral, pontos automáticos guardados
  por endereço e pedidos **pendentes** localizados antes disso são procurados de novo, uma vez. Se a
  busca conferida acha o número, vale o novo. Se só acha o bairro ou a cidade, o ponto antigo fica
  quando está na mesma região (até 4 km do bairro, 15 km da cidade), mas passa a aparecer como
  aproximado; longe disso, troca. Ponto marcado à mão, lembrado, aprendido nas baixas, pedido em
  rota e a conta de demonstração com dados de exemplo não são mexidos. O pedido conferido grava
  `geoV: 2`.
- Na primeira vez que uma conta com pedidos pendentes abrir depois disso, a barra "Localizando
  pedidos no mapa" aparece por alguns minutos (1 consulta por segundo ao Nominatim).
- **Serviço de endereços fora do ar** (ViaCEP ou Nominatim sem resposta; erro marcado com `rede`):
  o ponto antigo fica como estava e não é marcado como conferido; a conferência para até a tela
  abrir de novo (não repete consulta a cada mudança nos pedidos); o aviso diz "fica para depois", e
  não "sem localização". Pedido novo usa o CEP guardado no cache para não ficar sem ponto, marcado
  como não conferido (`nv`), sem gravar `geoV` nem guardar o ponto por endereço. Quando a busca
  responde mas não acha nada na cidade, o cache antigo do CEP **não** é usado (pode ser o errado).
- **Limite que continua:** o OpenStreetMap não tem o número nem o nome de muitas ruas de Guarulhos.
  Esses pedidos ficam aproximados até alguém marcar o pino uma vez. O servidor de rotas próprio
  (OSRM) **não** resolve isso: ele mede o caminho entre os pontos, não acha os pontos.
- Teste: `t_geo` (rua de outro nome recusada, rua de outra cidade recusada, ponto antigo em outra
  cidade refeito, ponto antigo da região mantido como aproximado, lembrado e em rota intactos,
  versão gravada no cache e no pedido). Os simuladores do Nominatim em `t_geo`, `t_ajuste` e
  `t_notas_teste` passaram a devolver a cidade e o estado, como o de verdade.

## Km pelas ruas já na montagem (18/11/2026)

Na montagem no mapa, o km era a soma em **linha reta** entre as paradas, e o km pelas ruas só
aparecia depois de "Usar esta rota". Em Guarulhos a diferença passa do dobro (10 km na montagem
viravam 25 km). Agora:

- Quando a pessoa para de tocar por 1,2 s, a tela chama o **`POST /avaliar`** com as paradas na
  ordem dos toques — a **mesma conta** que mede a rota depois de "Usar esta rota". Volta o km pelas
  ruas e o traçado de uma vez. A tela mostra "**24,8 km** pelas ruas, na ordem escolhida".
- **Enquanto mede**, mostra "Medindo o km pelas ruas…" e **nenhum número**: o de linha reta
  enganava justamente nesse momento.
- **Sem resposta do servidor de rotas** (fora do ar, sem login, mais de 100 paradas, OSRM só em
  linha reta), volta a "≈ X km em linha reta", com o motivo ao lado. Nunca apresenta linha reta
  como km de estrada.
- Sequência já medida (desfazer e refazer) volta da memória da tela, sem nova consulta. Ao usar
  a rota, o km medido entra direto no resultado (não pisca o de linha reta) e o `/avaliar` de
  sempre confirma o km e calcula os horários com as janelas.
- A medição da montagem manda as janelas como `null`: janela muda horário, não km.
- Custo: cada pausa vira uma tabela e uma rota no OSRM (antes, só a rota). Com o servidor público
  (1 consulta por segundo), a resposta leva uns 2 s. Mais um motivo para o OSRM próprio.
- Testes: `t_manual` (medindo sem número, km medido igual ao de usar a rota, ordem dos toques,
  volta à linha reta sem servidor) e `t_tracado` (uma medição por pausa, sem volta, traçado e km
  da tela, sequência guardada).

## Ver o pedido inteiro pelo pino (18/11/2026)

Na montagem da rota no mapa, o toque simples continua colocando e tirando o ponto da rota. Para
**ver o pedido inteiro** sem mexer na rota:

- **celular:** segurar o dedo no ponto (~0,5 s; um tremido de mais de 10 px cancela);
- **computador:** botão direito no ponto;
- **teclado:** Tab até o ponto e tecla **V**.

Abre uma janela só de leitura (`#modal-ver`, `verPedidoGrupo`) com: peso bruto e líquido,
volumes com a espécie (caixa, palete…), **quanto da capacidade do veículo escolhido o pedido
ocupa** (barra verde, âmbar a partir de 90 %, vermelha acima de 100 %), cliente, remetente (ou
onde coletar e o destinatário, na coleta), endereço, como o ponto foi achado, telefone (link de
ligar), agendamento e horário, emissão, valor da nota, **lista de produtos** e a observação da
nota. Pino com várias notas no mesmo endereço mostra todas e a soma. Um botão coloca ou tira da
rota; Esc, ✕, "Fechar" ou tocar fora fecham e o foco volta ao pino. O CD não abre nada.

- **De onde vêm os produtos:** do XML da NF-e (`det/prod`: `xProd`, `qCom`, `uCom`). A importação
  pela tela (`_detalhesNota` no `index.html`) e a entrada automática (`_detalhes_nota` no
  `backend/entrada.py`) gravam os mesmos campos no pedido: `produtos` (até 30, `{d, q, u}`),
  `produtosTotal` (só quando a nota tem mais de 30), `volumes` (só os que têm espécie,
  `{q, esp}`), `pesoLiq`, `valor` (`total/ICMSTot/vNF`), `obsNota` (`infAdic/infCpl`, até 500
  letras) e `emissao` (AAAA-MM-DD). Campo sem valor não é gravado. O mesmo arquivo
  (`backend/tests/nfe_produtos.xml`) é lido nos dois testes para os dois lados darem igual.
- **Não tem produtos:** pedido de planilha, de PDF, digitado à mão, da conta de demonstração ou de
  XML importado antes desta versão. A janela diz isso. **Não reimporte** para ganhar a lista: a
  reimportação substitui o pedido pendente e perde o ponto e o agendamento já acertados.
- **"Se é muito grande":** a NF-e não tem campo de medida (altura, largura, cubagem). O tamanho
  aparece pelo peso, pelos volumes, pela espécie e pela parte do veículo; a janela avisa isso.
- O que a janela lê além do que a tela carrega (telefone, produtos…) vem de `pedidosCrus`, o
  pedido como está no banco. A rota confirmada e o link do motorista **não** levam os produtos
  (as paradas continuam gravadas só com os campos de sempre).
- Teste: `tests/tela/t_ver_pedido.js` (botão direito, tecla V, dedo segurado com e sem o menu
  de contexto do Android, toque curto, notas juntas, pedido maior que o veículo, texto da nota
  que tenta virar HTML, e a importação do XML gravando igual ao backend).

## Km pelas ruas acima de 100 pedidos (18/11/2026)

O servidor público do OSRM recusa matriz com mais de 100 × 100 = **10.000 células**. O motor
desistia cedo: passou de 100 pontos, media **tudo em linha reta a 40 km/h** — não só o km da
rota, mas a escolha de quais pedidos entram e em que ordem. Com 200 notas pendentes, *toda*
rota saía assim, e o relatório marcava "linha reta (mais de 100 paradas)" em vermelho.

Duas mudanças, uma no motor e uma na tela.

**1. Matriz em blocos (`vrp_solver.py`).** Acima de `OSRM_LIMIT` pontos, a matriz passa a ser
pedida em pedaços com os parâmetros `sources`/`destinations` do `/table`: cada consulta leva
algumas linhas contra todos os destinos, respeitando o teto de células, e as respostas são
emendadas aqui. Para 200 pontos são 4 consultas de 50 × 200; para 400, 16. O teto é
`OSRM_MAX_BLOCOS` (padrão 20, ou seja ~450 pedidos): acima dele a rota demoraria demais e o km
volta a sair em linha reta, avisado como antes. Qualquer falha no meio — servidor fora,
resposta de tamanho inesperado — cai para a linha reta sem quebrar a rota. Num OSRM próprio não
há espera de 1 s entre consultas, então os blocos saem quase de imediato.

**2. Roteirizar por cidade (`index.html`).** Na tela de roteirização, abaixo de "O que entra
nesta viagem", um campo **"De qual cidade"** lista as cidades com pedido pendente do tipo e do
dia escolhidos, da que tem mais para a que tem menos, com a contagem. Escolhendo uma, só os
pedidos dela entram no cálculo — que é como a operação planeja de verdade, e deixa a viagem
bem abaixo do limite. A nota embaixo do campo diz quantos pedidos entram e, acima de 450,
avisa que o km vai sair em linha reta. A cidade escolhida some da lista quando muda o tipo ou
o dia: nesse caso a escolha volta para "todas" em vez de deixar a viagem vazia.

Testes: `TesteMatrizEmBlocos` em `backend/tests/test_vrp_coletas.py` (confere o número de
consultas, o tamanho de cada bloco, a emenda posição a posição e os três caminhos de falha) e
`tests/tela/t_cidade_rota.js`.

## O agendado voltava verde ao sair da rota (18/11/2026)

Na montagem manual, o pedido agendado para o dia da viagem é vermelho. Tocando nele ele entra
na rota; tocando de novo ele sai — e voltava **verde**, como se fosse um pedido comum. Quem
estava montando a rota perdia de vista o que tem hora marcada.

`_manIcone` desenha o pino com as classes `pino coleta hoje sel`. Mas `_manPintar`, que repinta
**só o pino tocado** sem redesenhar o mapa inteiro, remontava a classe sem o `hoje`. O primeiro
toque não mostrava o erro (o vermelho sai de baixo do `sel` mesmo), e o segundo deixava o
pino verde. As duas funções agora montam a classe igual.

Teste: `tests/tela/t_agendado.js` — toca, confere `sel` e `hoje` juntos, toca de novo e confere
que o `hoje` continua lá.

## O PDF da nota passou a ser lido de verdade (18/11/2026)

A leitura de PDF criava **um pedido para cada número de 5 a 9 dígitos** que achasse no texto
(valor, CNPJ, código de produto — qualquer um), sem endereço nenhum, com "Sem cidade" e um
ponto **sorteado a até 1 km do CD**. No mapa o pedido caía na bolha da cidade, mas na rota
aquele ponto inventado entrava como se fosse o endereço do cliente.

Agora o DANFE é lido **pela posição na página**, não pela ordem do texto. O DANFE é desenhado
em caixas: o rótulo em letra miúda em cima, o valor em letra maior embaixo. Cada emissor
escreve o texto do PDF numa ordem diferente, então o leitor agrupa os pedaços em linhas pelo Y,
acha o rótulo e pega o que está logo abaixo dele, na mesma coluna — o próximo texto miúdo da
mesma linha fecha a coluna à direita. Sai disso:

| Campo | De onde vem |
|---|---|
| Nome do cliente | `NOME/RAZÃO SOCIAL` da seção **DESTINATÁRIO/REMETENTE** |
| Endereço e bairro | `ENDEREÇO` e `BAIRRO/DISTRITO` da mesma seção |
| CEP, município, UF | `CEP`, `MUNICÍPIO`, `UF` (também separa "SÃO PAULO - SP" numa só caixa) |
| Volumes e peso | `QUANTIDADE` e `PESO BRUTO` (ou líquido) da seção **TRANSPORTADOR / VOLUMES** |
| Número da nota | das posições 26 a 34 da **chave de acesso**, ou do rótulo `Nº` |

A seção importa: o DANFE repete `NOME`, `ENDEREÇO`, `MUNICÍPIO` e `UF` na parte do
transportador, e sem limitar a faixa de Y o endereço da transportadora entrava no lugar do
endereço do cliente. Na **coleta** o ponto é o do emitente, que no DANFE é um bloco de texto
solto ao lado do título "DANFE" — daí a coluna ser cortada pelo X.

O que mudou no resultado:

- **ponto inventado, nunca mais.** O pedido entra como o do XML: `geoStatus: pendente` com CEP,
  `sem_cep` sem ele, e é o geocodificador que acha o ponto. Sem pino exato até achar;
- **nota sem CEP e sem município não é importada.** Aparece na mensagem: "1 nota do PDF ficou
  de fora: sem CEP e sem município legíveis — use o XML dela";
- **2ª via e 2ª folha da mesma nota** caem no mesmo pedido (a chave de acesso é o id);
- a folha sem número e sem chave (continuação) é ignorada em vez de virar pedido;
- o arquivo sem nenhuma nota legível é recusado com o motivo, em vez de importar lixo.

O aviso de "leitura experimental" continua, porque continua sendo: cada emissor desenha o DANFE
de um jeito. **XML segue sendo o caminho certo** — de lá sai tudo isso sem adivinhação.

Testes: `tests/tela/t_pdf.js`, com DANFEs gerados por `tests/tela/pdf/gerar_danfe.py` (layout da
SEFAZ, dados fictícios). O `pdf.js` vem de CDN e a bateria roda sem internet, então o teste usa
o texto **com a posição de cada pedaço** (`tests/tela/pdf/*.json`, extraído dos PDFs gerados) —
é o mesmo formato que o `pdf.js` entrega ao navegador. Para conferir a ponta a ponta, importe
`tests/tela/pdf/danfe-exemplo.pdf` no sistema aberto no navegador.

## O motorista não digita mais o km do painel (18/11/2026)

O cartão **"Km do painel"** saiu da página do motorista. Era a primeira coisa que ele via no link
e pedia duas digitações por rota (odômetro na saída e na chegada) mais duas fotos. Em rota com
dez entregas isso é trabalho que ninguém faz direito, e o número só servia para conferir o que o
GPS já mede sozinho.

O que saiu: o cartão, as duas validações (chegada menor que a saída, mais de 2.000 km), a foto do
painel e o `salvarHod`. O motorista agora abre o link e vê direto as paradas.

O que ficou: o escritório continua **lendo** `entregador/<código>/hodometro` e `fotos_hod` e
copiando para `rotas_confirmadas/<id>/km_painel`, então toda rota que já tem esse dado gravado
continua mostrando o km e as fotos na página Rotas, nos Relatórios e na planilha. Para rota nova
esses campos ficam vazios: o km rodado passa a vir só do **caminho pelo GPS**, que não depende de
ninguém digitar nada.

Testes: `tests/tela/t_km_realizado.js` (confere que o cartão sumiu da tela do motorista e que o
escritório continua lendo o dado das rotas antigas) e `tests/tela/t_motorista.js`.

## O painel só conta rota confirmada (16/11/2026)

Os cartões **ROTAS** e **KM DAS ROTAS** do painel mostravam a última roteirização *aberta na
tela*, confirmada ou não — e não saíam mais de lá. Quem só experimentou a roteirização via
"1 rota · 31,2 km" no painel sem ter mandado veículo nenhum para a rua. Pior: cada clique em
"Gerar Rota Agora" gravava essa prévia em `empresas/<eid>/rotas`, um nó que existia só para
alimentar esse cartão.

Agora:

- a prévia **não é gravada**. A rota montada fica só na tela até "Confirmar saída do veículo";
- os dois cartões contam as **rotas confirmadas que estão valendo** — exatamente a lista que a
  página Rotas mostra (`rotas_confirmadas` sem as devolvidas e as apagadas), pela função
  `_rotasAtivas()`;
- sem rota confirmada: **0** e **0 km**, com "nenhuma rota confirmada" / "confirme uma rota
  para ver". Não existe mais a estimativa "~N rotas" a partir dos pendentes, que era um chute;
- devolver ou apagar a rota devolve o painel a zero na hora.

O nó `rotas` continua sendo copiado na troca de empresa e limpo no "apagar tudo", para não
deixar lixo nas contas antigas. Testes: `tests/tela/t_painel_rotas.js`.

## Fim da rota: na última parada (versão 3.11)

A rota **não volta ao CD** por padrão: o motor escolhe a ordem sem contar a volta, e km, tempo,
jornada e desenho param na última parada. Em Roteirização, **"Voltar ao CD no fim da rota"** inclui
a volta (fica lembrado no aparelho). O servidor recebe `volta` em `/solve` e `/avaliar` e devolve
`volta` em cada rota; a rota confirmada guarda `volta`. Rota confirmada antes da 3.11 não tem o campo
e é desenhada com a volta, como foi calculada.

## Traçado pelas ruas (versão 3.10)

O km e o tempo sempre foram medidos pelas ruas (OSRM `/table`), mas o desenho da rota no mapa
ligava as paradas em linha reta. Agora o servidor pede ao OSRM o serviço `/route`, com as paradas
**na ordem da rota** (do CD ao CD), e devolve a linha pelas ruas em `tracado` (polyline6, a mesma
codificação do Google com 6 casas decimais). A tela desenha essa linha.

- **Onde aparece:** resultado da roteirização (`/solve` devolve um `tracado` por rota), rota
  ajustada ou otimizada (`/avaliar` devolve o da ordem nova), página Rotas e montagem no mapa.
- **Montagem no mapa:** enquanto a pessoa toca nos pontos, a linha é um rascunho reto e tracejado.
  Quando ela para por pouco mais de 1 segundo, a tela pede o caminho e a linha vira o trajeto.
  Sequência já pedida volta da memória, sem nova consulta. Desde 18/11/2026 o pedido é o
  `POST /avaliar` (km pelas ruas + traçado), não mais o `/tracado` (ver "Km pelas ruas já na
  montagem").
- **Guardado na rota confirmada** (`rotas_confirmadas/<id>/tracado`): a página Rotas desenha sem
  perguntar ao servidor. Rota confirmada antes desta versão pede o traçado uma vez, uma rota por
  vez, e guarda.
- **Sem traçado** (servidor de rotas fora, ou mais de 100 pontos no `/table`): linha reta
  **tracejada**, com o aviso "Linha reta entre as paradas" no canto do mapa. Enquanto mede uma
  ordem nova: "Buscando o caminho pelas ruas…".
- Rota com mais de `OSRM_ROUTE_MAX` pontos (padrão 50) é pedida em partes, emendadas no servidor.
- O servidor guarda na memória os últimos 500 traçados (mesma sequência não consulta de novo).
- No servidor público do OSRM: no máximo 1 consulta por segundo somando todos os usuários
  (`OSRM_INTERVALO`) e um User-Agent com o nome e o site da ROTAV3, como a política dele pede.
  Crédito "Rotas: OSRM" no canto do mapa.
- **Limite de uso:** o servidor público é para uso **não comercial**. Serve para desenvolvimento
  e demonstração. No primeiro cliente pagante, subir um OSRM próprio (recorte Sudeste ou SP da
  Geofabrik) e apontar `OSRM_URL` para ele: `/table` e `/route` saem do mesmo servidor.
- O traçado não sabe de ZMRC, rodízio nem restrição para caminhão (o perfil é de carro). Para
  navegar, o motorista continua usando Google Maps ou Waze pelos botões.

## Conta de demonstração e página Acessos

- **Acessos** (só o administrador, `ADMIN_UID` no `index.html` e nas regras): cria acesso de
  demonstração (nome e e-mail opcionais, validade de 3 a 30 dias, senha gerada) e monta a mensagem
  com link, e-mail e senha para mandar pelo WhatsApp; lista pedidos de acesso (quem entrou e não
  foi liberado) com "Liberar demonstração", "Liberar completo" e "Ignorar"; encerra demonstrações e
  tira acessos. O usuário novo é criado numa instância separada do login, então o administrador
  continua conectado.
- **Separação por empresa** (regras em `firebase/database.rules.json`): cada cliente grava em
  `empresas/<id>/` (`pedidos_rota`, `rotas`, `rotas_confirmadas`, `motoristas`, `config`) e só lê
  a própria área. Quem é de qual empresa fica em `membros/<uid>`, definido só pelo administrador
  na página Acessos ("Liberar completo", "Ligar à empresa", "Trocar empresa", "Virar cliente").
  A operação do administrador é `empresas/principal`: na primeira entrada dele com as regras novas,
  a tela copia o que estava na raiz para lá (a raiz fica como cópia de segurança, só para ele). Os
  links de motorista (`entregador/<token>`) guardam `eid`, e só a empresa dona lê as baixas.
  Com as regras antigas publicadas, a tela continua funcionando como antes (dados na raiz).
- **Conta de demonstração** (`acesso/<uid>` = `"demo"`, validade em `demos/<uid>`): começa com
  86 pedidos fictícios. Ao importar as próprias notas, elas substituem o exemplo e ficam salvas em
  `empresas/demo_<uid>`, só para essa pessoa, até a demonstração vencer ("Voltar aos dados de
  exemplo" apaga). Gerar rota (servidor real), confirmar, link do motorista de exemplo
  (`motorista.html#demo=…`, sem link real), veículo e baixas simulados, mapa e IA funcionam.
  "Virar cliente" leva as notas e rotas da demonstração para a empresa nova. Vencida, mostra
  "Seu acesso de demonstração terminou" com o WhatsApp.
- **Centro de distribuição** (versão 3.11): definido **só pelo administrador**, na página Acessos,
  card "Centro de distribuição de cada empresa", pelo CEP (ponto na rua) ou colando as coordenadas
  do Google Maps (ponto exato). Fica em `empresas/<id>/config/deposito`. O cliente vê "Saída das
  rotas: …" e não troca. Nas regras do banco, `config/locais` continua da empresa e
  `config/deposito` só o administrador grava (precisa publicar as regras de novo no console).
- No servidor, a demonstração só usa `/solve` e `/chat`, com limite (30 rotas e 40 perguntas por
  hora, motor com no máximo 10 s). `/pedidos`, `/upload-nf` e `/sync` leem e gravam direto em
  `empresas/principal` e são só do administrador (`ADMIN_UID`, `EMPRESA_PRINCIPAL` no Railway).
- `motorista.html#demo` abre uma rota de exemplo fixa em Guarulhos (usada na página de vendas).

## Localização ao vivo do motorista

- Na página do motorista, o cartão **Localização ao vivo** fica desligado até o motorista ligar
  (consentimento). Ligado, manda a posição a cada 45 s (ou antes, se andou 150 m) para
  `entregador/<código>/posicao`, enquanto a página estiver aberta. Desliga sozinho quando todas as
  paradas têm baixa ou o link é encerrado. Reabrindo a página, volta a compartilhar se a permissão
  já foi dada.
- No escritório: veículo no mapa da rota (página Rotas) e no Mapa, com "visto há N min" (cinza
  depois de 10 min sem atualizar).
- Não é o rastreador do veículo: com a tela apagada ou em outro app, o celular pode pausar o envio.
- O cartão "Sua frota ainda não tem rastreador?" da página Mapa foi **retirado em 19/11/2026**: a
  primeira transportadora da apresentação já tem rastreamento na frota, e a oferta de um rastreador
  "em implantação" ficava estranha. Só volta quando a integração com rastreador existir.

## Link do motorista (baixa pelo celular)

**Sem sinal (23/11/2026).** Cada baixa (com a foto e o GPS) é guardada no próprio celular
(IndexedDB, base `rv3-motorista`) **antes** de ir para o banco, e só sai de lá quando o banco
confirma. Sem sinal, com a página fechada ou o celular desligado, ela continua guardada e vai
sozinha quando a página abrir com sinal (ou quando o sinal voltar com ela aberta). A parada
mostra "Guardada no celular" e o progresso já conta a baixa. Corrigir sem sinal troca a baixa
guardada e mantém a foto. A hora gravada é a da baixa no celular (logo após a baixa, a do
servidor; se o servidor recusar a hora do celular, vai a do envio). Baixa recusada pelo banco
(link encerrado) sai da fila com aviso.

A página também **abre sem sinal** depois da primeira vez: a rota fica copiada no celular
(`localStorage`, `rv3_rota_<código>`) e o service worker `sw-motorista.js` guarda a página, o
código do Firebase e o logo. O escopo é só `./motorista` (não mexe no sistema). Em produção ele
só liga em https. Testes: `t_motorista_offline` (22) e `t_motorista_sw` (7).


1. Ao **confirmar a saída** de uma rota, o sistema cria um link só daquela rota
   (`motorista.html#<código>`, código aleatório de 24 caracteres) que vale **7 dias**.
2. Na página **Rotas**: **Enviar pelo WhatsApp** (abre o WhatsApp com a mensagem e o link),
   **Copiar link** e **Encerrar link**. Rotas antigas têm **Criar link do motorista**.
3. O motorista abre no celular, sem senha, e vê só aquela rota: sequência, endereço, previsão
   de chegada, horário marcado, botões para Google Maps e Waze, e dá baixa:
   - **Entregue / Coletado**: quem recebeu (opcional) e foto do canhoto (opcional).
   - **Não realizado**: motivo (cliente ausente, endereço não encontrado, recusado, fechado,
     avaria, sem tempo, outro) e observação.
   - O celular pode pedir a localização; ela fica guardada junto com a baixa.
   - Sem internet, a baixa fica guardada e é enviada quando a conexão volta (sem fechar a página).
4. O escritório vê o andamento na página Rotas (feitas / não realizadas, ver foto) e o sistema
   atualiza os pedidos: feito → `entregue` ou `coletado`; não realizado → volta para `pendente`
   com a ocorrência. Só mexe no pedido se ele ainda estiver naquela rota (`rota_atual`).
5. **Devolver** a rota volta só o que não teve baixa e encerra o link; **Apagar** também encerra.

Onde fica no banco: `entregador/<código>` com `info`, `paradas` (sem as chaves internas),
`expira`, `baixas/<n>` e `fotos/<n>`; desde a 3.12, também `trilha` e
`gps/<n>` (ver "Km rodado, tempo real e pinos aprendidos"). `hodometro` e `fotos_hod` continuam
sendo lidos nas rotas antigas, mas desde 18/11/2026 nada na tela do motorista escreve neles. As regras deixam ler esse nó só com o código e só até
`expira`; o motorista só grava baixa (campos validados) e foto (JPEG até ~280 KB) enquanto o link
vale. A foto fica no próprio banco (não precisa de plano pago); o plano gratuito do Firebase
guarda 1 GB, o que dá alguns milhares de fotos.

## Textos sobre o ponto no mapa (21/11/2026)

O sistema não fala mal de si mesmo. Saíram as faixas "X pedidos estão sem local exato", "ficaram
na rua certa, mas sem o número", "a ordem e os km são aproximados" e parecidas (Pedidos,
roteirização, resultado da rota, mapa e montagem no mapa), a pedido do Henrique ("tira toda a
credibilidade"). Ficou:
- **"confirmar ponto"**: etiqueta discreta só no pedido que ainda não tem pino próprio (só o
  bairro ou a cidade); toque e marque o ponto. No resultado da rota é um botão.
- Ponto na rua não ganha etiqueta nenhuma. Ao abrir o pedido: "Ponto na rua. Se quiser, arraste o
  pino até a porta."
- Origem do ponto no pedido: "Pelo número", "Pela rua", "Pelo bairro", "Pela cidade".
- Barra de localização: "N com ponto a confirmar" e "N para marcar no mapa"; falha do serviço de
  endereços não aparece para o cliente (os pontos antigos ficam como estão).

## Cubagem: m³ do baú e dos pedidos, plano de carga (24/11/2026)

A rota passa a respeitar o **volume** do baú além do peso. Pedido leve e grande (isopor, colchão,
caixa vazia) enche o baú antes de pesar; agora o sistema vê isso.

**Baú do veículo** (Motoristas → veículo): comprimento, largura e altura **por dentro**, em metros.
Ao escolher o tipo, entra a medida típica (Fiorino 1,87 × 1,29 × 1,25; VUC 4,2 × 2,05 × 2,1;
3/4 4,1 × 2,2 × 2,4; Toco 6,9 × 2,2 × 2,4; Bitruck 10,4 × 2,45 × 2,7; Carreta 13,6 × 2,46 × 2,7).
São médias de mercado, não do veículo do cliente: a tela marca "(típico)" até alguém medir com
trena e salvar. Medida típica não é gravada (o veículo segue a do tipo).

**m³ do pedido**, nesta ordem:
1. Do próprio pedido: digitado (há uma calculadora "medidas de um volume × volumes"), coluna
   "m³"/"Cubagem" da planilha, ou escrito na nota ("Cubagem: 1,25 m3", "M3: 0,8" nas informações
   complementares do XML ou do PDF; coluna M3/Cubagem da ordem de coleta). "Peso cubado" é kg e
   fica de fora.
   **Medidas de um volume escritas à mão** nas observações da ordem de coleta (e nas informações
   complementares da nota): "MED 50X50X50", "1,15X1,15X0,60CM", "0,58X0,49X0,49", "10*15*330 METROS",
   "120 CM (COMPRIMENTO) X 49 CM (LARGURA) X 23 CM (ALTURA)", "33CM DE COMPRIMENTO, 33CM DE LARGURA,
   69CM DE ALTURA", "60 CM . 30 CM . 5M 20CM". m³ = medida × volumes, origem "medidas", e o pedido
   guarda o texto da medida para conferir. A unidade escrita nem sempre bate: "1,15X1,15X0,60CM" é
   metro e "10*15*330 METROS" é cm; vale a que faz sentido para uma embalagem (lados de 1 cm a 14 m).
   Só o comprimento ("BARRAS DE 6 METROS", "6 MTS") não dá m³, mas vira o aviso de peça maior que o
   baú. Sem as três medidas ("PALETE 1 POR 1,20", "CHAPA 45*45") fica sem m³. Na ordem de coleta
   real de 24/11/2026 (17 ordens): 12 com m³, 2 com o comprimento, 3 sem medida. Os casos de teste
   (`tests/tela/xml/medidas-casos.json`) têm só o formato, sem os dados do cliente, e valem para a
   tela e para o servidor (`medidas_do_texto` em `backend/entrada.py`).
2. Das **medidas dos produtos** (menu Produtos): o XML traz código, descrição, quantidade e unidade
   de cada produto. A tela lista os produtos das notas pendentes sem medida (os que aparecem em
   mais pedidos primeiro); a pessoa digita C × L × A em cm de **1 unidade como vem na nota**. O
   produto é do **fornecedor** (CNPJ da chave de acesso; sem chave, o nome do remetente), porque o
   código "001" de um emitente não é o de outro. Grava em `empresas/<eid>/produtos`. O m³ do pedido é
   calculado na hora (quantidade × medida); o pedido não é regravado.
3. **Estimado pelo peso** (desligado de fábrica): na roteirização, "Pedido sem medida: estimar o m³
   pelo peso", com a densidade em kg por m³ (300 de partida). É conta aproximada e a tela diz isso.

Pedido sem nada disso **não ocupa volume** no cálculo. A tela mostra quantos estão assim. Foi
escolha: estimar sem a pessoa pedir mudaria a rota com um número inventado.

**Roteirização:** "Volume do baú (m³)" vem do veículo; "Usar até 85% do baú" (folga para arrumar a
carga, de 70% a 100%). O motor de rotas (`backend/vrp_solver.py`) recebe `capM3` e o `m3` de cada
pedido (em litros por dentro, arredondado para cima no pedido e para baixo no baú) e aplica a mesma
regra do peso: entregas e coletas cabem cada uma no baú. Veículo sem `capM3` não é limitado por
volume. Resultado, montagem no mapa e confirmação mostram peso e volume a bordo e avisam quando
passa. A rota confirmada guarda `cap_m3`, `bau_m3`, `m3_total` e o m³ de cada parada.

**Plano de carga** (resultado da rota e tela Rotas): desenho do baú de lado, a última entrega no
fundo (cabine) e a primeira na porta, cada parada com o comprimento proporcional ao m³ dela; a
ordem para carregar em tabela; coletas à parte. Botão Imprimir. O desenho é por volume: não sabe o
formato das caixas nem o que vai por cima, e diz isso. Volume com lado maior que o comprimento do
baú gera aviso.

**O que não faz (ainda):** medidas de produto no PDF da DANFE (só o XML traz a lista de produtos);
encaixe 3D de caixas; "40x30x25" solto no texto da nota (sem saber a quantidade, não dá para somar).

**Curto prazo da pesquisa de cubagem (24/11/2026):**
- **Confiança do m³.** Cada parada (resultado e plano de carga) mostra de onde veio o m³: nota,
  medidas da nota, planilha, produtos, digitado, CT-e, estimado, ou "sem medida". Com volume do baú,
  a rota avisa as paradas sem medida (o volume real pode ser maior: nunca é tratado como "cabe").
  Medida que dá menos de 10 ou mais de 3.000 kg por m³ com o peso do pedido pede conferência.
- **Peça maior que o baú.** O pedido cujo maior lado passa do comprimento do baú fica fora do
  cálculo (continua pendente) e o resultado diz qual e por quê. Por enquanto o filtro é na tela,
  porque cada cálculo usa um veículo só.
- **Carroceria** no cadastro do veículo e na roteirização: baú fechado, sider ou aberta. Na
  aberta, o volume e o comprimento do baú não limitam. A rota confirmada guarda `carroceria`.
- **Fator de cubagem** da empresa (Produtos → "Fator de cubagem", 300 de partida), em
  `config/cubagem/fator`. Peso cubado = m³ × fator; peso taxado = o maior entre o real e o cubado.
  Aparece no pedido e na janela "ver pedido". m³ estimado pelo peso não gera peso cubado.
- **Relatórios:** "Ocupação dos veículos" (peso e volume usados em média, viagens abaixo de 50%,
  em quantas o volume encheu antes do peso, % de paradas sem medida) e coluna "Ocupação" por
  rota; "Peso cubado acima do real" lista os pedidos das rotas do período em que o cubado passou
  do real, para conferir o frete. Só rotas confirmadas a partir de hoje têm o volume do baú.
- **m³ pelo XML do CT-e.** Importar o CT-e (mesmo botão da NF-e) não cria pedido: acha os
  pedidos pendentes pelas chaves das NF-e do CT-e e preenche o m³. Lê `infQ` com `cUnid` 00 (m³);
  sem ele, o peso com `tpMed` que fala em cubagem ("PESO CUBADO") ÷ fator da empresa; no CT-e
  simplificado, os códigos 00/01 (cubagem) e 04 (peso cubado). CT-e com várias notas divide o
  m³ pelo peso de cada pedido. Não troca m³ digitado nem pedido que já saiu. Reimportar a NF-e
  mantém o m³ do CT-e. Só na tela (a entrada por e-mail ainda não lê CT-e).
- **Fica para depois:** NOTFIS (EDI) quando um cliente mandar um arquivo de exemplo (cada
  empresa monta de um jeito); medida na coleta pelo celular; IA para observações; plano 2D.

**Para publicar:** além de subir os arquivos, publique as **regras novas do Firebase**
(`firebase/database.rules.json`, nós `produtos` e `config/cubagem`). Sem elas, o resto funciona,
mas salvar medida de produto ou o fator de cubagem dá "O banco recusou" e a tela explica o motivo.

## Máximo de paradas opcional e Mapa sem bolhas (28/11/2026)

- **Máximo de paradas:** o campo começa vazio, e vazio quer dizer sem limite. O motor recebe
  `SEM_LIMITE_PARADAS` (500), um número que nunca é alcançado. Quem fecha a viagem é a capacidade
  (kg e m³) e a jornada de 8 h do servidor (15 min por parada). Com um número, vale o número. O antigo
  teto de 20 caiu. Com mais de 439 pedidos e sem limite, o cálculo usa os 439 mais perto do CD
  (`LIMITE_RUAS`). Teste: `t_sem_limite_paradas.js`.
- **Mapa:** saíram as bolhas de cidade e as linhas tracejadas. O pedido ainda sem ponto exato não
  aparece no mapa. A linha embaixo do mapa conta quantos são e tem o botão "Ver quais"
  (`verSemPontoMapa`).
- Testes que falham **depois das 21h (horário de Brasília)**: `t_custo`, `t_custo_veiculo`,
  `t_reentrega` e `t_km_estimado`. A data em UTC vira o dia seguinte e as rotas de exemplo caem fora
  do período. Já falhavam antes destas mudanças. Rodar de dia, ou corrigir o fuso nesses testes.

## Planilha com medidas e pedidos de teste (28/11/2026)

- **Coluna de observação ou medidas na planilha** (Excel ou CSV), com cabeçalho "Observação", "Obs" ou
  "Medidas". O texto é lido como as observações da nota: "MED 50X40X30", "4 CX 60X40X30 / 3 CX 35X35X35",
  "2X 60X40X40 + 3X 30X30X30", "PALETE 1,20X1,00X1,20" (em metros). Vira o m³ (`m3Fonte:'medidas'`),
  o tamanho das caixas e o maior lado. Se a planilha já traz a coluna de m³, vale a do m³. Também
  aparece em "Conferir colunas".
- **Pedidos de teste:** `ferramentas/pedidos-teste/gerar_234.py` gera `pedidos-teste-234.xlsx`. São 234
  pedidos: 128 entregas e 106 coletas, em 40 cidades, da Grande SP até cerca de 150 km (Campinas,
  Sorocaba, Vale do Paraíba, Baixada). Clientes e notas são inventados. As ruas existem, os números são
  variados e o CEP fica em branco: o sistema acha o ponto pelo endereço. As cargas são cerca de 72%
  pequenas e cabem na Fiorino; o resto é carga média, palete, barras de 3 a 6 m e peça pesada.
  Cerca de 6% levam "FRÁGIL".
- Teste: `tests/tela/t_planilha_medidas.js`.

## Cubagem sem desenho e combustível de cada operação (28/11/2026)

Pedido do Henrique: o desenho das caixas no baú era um passo maior que a perna. Na doca, a equipe
olha a ordem e carrega. O m³ agora funciona como o peso e os volumes: uma barrinha que enche.

- **Saiu:** o 3D do plano de carga, o painel "Montagem no baú, em 3D" do montar no mapa, o desenho
  de lado do baú, a conferência "pelo formato das caixas" (e a nova divisão que ela pedia ao motor),
  o centro de gravidade e o "Empilhar". Foram ~740 linhas a menos. O arquivo caiu de 690 para 635 KB.
- **Ficou:** a barrinha do m³ no montar no mapa e no resultado, o limite de m³ no motor, a peça
  maior que o comprimento do baú, a leitura das medidas da nota (para o m³ e o tipo de carga), o
  aviso de produto perigoso e os cuidados lidos da nota (frágil, não empilhar).
- **Plano de carga:** barras de peso e volume (máximo a bordo) e a tabela "Ordem para carregar". A
  impressão também.
- **Custos:** a janela separa "Combustível que a operação paga" (posto próprio, parceiro ou bomba) da
  mão de obra. Enquanto a empresa não salva os números dela, a janela, o custo da rota e o relatório
  avisam que são valores de referência. Ao salvar, guarda a data (`config/custos/atualizado`, regra
  nova no `database.rules.json`) e a janela mostra "atualizados em".
- Testes: `tests/tela/t_carga_simples.js` (novo). `t_carga3d.js` e `t_manual3d.js` saíram;
  `t_frota_mista.js` e `t_cubagem.js` foram ajustados.

## Só o que cabe no veículo: limite de volumes por pedido (27/11/2026)

Com **um veículo só** (Gerar rota e Montar eu mesmo no mapa), fica fora da viagem o pedido que
sozinho não cabe nele. Ele continua pendente para a próxima viagem.

- **Mais peso** que a capacidade informada (kg).
- **Mais m³** do que o baú leva (só quando o volume do baú está preenchido).
- **Mais volumes** que o limite novo, "Volumes por pedido, no máximo", na tela da capacidade.
  Tem botões até 10, 20, 40, 60, 200 e sem limite, e pode ser digitado. Fica guardado **por tipo de
  veículo, neste aparelho** (`localStorage` `rotav3_volmax`, como as escolhas da cubagem): a
  Fiorino lembra o 200, o VUC começa sem limite.
- **Menos volumes** que "Volumes por pedido, a partir de" (`rotav3_volmin`): o caminhão leva só os
  pedidos grandes e deixa os pequenos para um veículo menor. O pedido sem volume na nota conta como 1
  e a lista diz isso. Mínimo maior que o máximo não deixa continuar. Pedido pequeno não "deixa de
  caber": os textos dizem "fica fora deste veículo".

Onde aparece:

- A nota embaixo do campo conta na hora quantos ficam fora. Também avisa quantos pedidos não trazem
  o volume na nota: eles contam como 1.
- A confirmação, o resultado da rota e o mapa de montar dizem quantos ficaram fora e por quê. O
  botão "Ver quais" abre a lista com o motivo de cada um e "Abrir pedido completo".
- O mapa de montar e o cálculo nem recebem esses pedidos. O ajuste da rota também não os oferece.
- O ponto do mapa de montar mostra os volumes junto com o peso.
- Se nenhum cabe, a tela avisa e não segue.

**Vários veículos:** o campo some. Limite por veículo dentro da frota precisa do servidor
(OR-Tools `SetAllowedVehiclesForIndex`) e fica para quando o Railway voltar a atualizar.

Teste: `tests/tela/t_cabe_veiculo.js`.

## Cópia do banco que restaura (25/12/2026)

- **As fotos do motorista entram na cópia**, num arquivo à parte com só as que ainda não foram copiadas
  (`backup.fazer_fotos`). Cada foto sai do banco uma vez, o que preserva a cota de 10 GB por mês do plano
  grátis. Escolha: ficar no Realtime Database com cópia, porque o Storage exige o plano pago e apagar
  cedo contraria o contrato (cláusula I.9). Com cliente pagante, o caminho é o Storage.
- **Falha avisa.** Cópia que falha, atrasa mais de 30 h ou está desligada vira alerta em Acessos e e-mail.
  O `/status` mostra `copia_do_banco`: "em dia", "falhou", "atrasada", "desligada" ou "aguardando a
  primeira". O 409 do Resend (o e-mail do dia já saiu) deixou de contar como falha.
- **Voltar uma empresa só** e **voltar as fotos** pela página Acessos (`backend/restauro.py`).
- **Ensaio de restauração** num projeto Firebase de teste, pelo botão em Acessos, e no computador com
  `ferramentas/backup/ensaio_local.py`.
- **Dependências:** `cryptography` declarada; um teste falha se um import do servidor não estiver no
  `requirements.txt`.

Passo a passo, limites e registro dos ensaios: `docs/restauracao.md`. Variáveis novas no Railway:
`ENSAIO_FIREBASE_URL` e `ENSAIO_FIREBASE_SECRET` (só para o ensaio). Testes: `backend/tests/test_restauro.py`
(com o banco local por HTTP de `backend/tests/rtdb_local.py`) e `tests/tela/t_restauro.js`.

## Segurança: 20 travas antes de lançar, cópia do banco e e-mail pelo Resend (14/12/2026)

Segunda lista ("20 travas de segurança pra pedir pro Claude antes de lançar seu app"). Já estavam
cobertos (pela revisão de 12/12 ou antes): chaves escondidas (só a identificação do Firebase e a chave
dos mapas ficam no código), Git sem segredo (os 263 commits varridos de novo), chave pública do banco
na tela e segredo só no Railway, regras do banco no lugar do RLS, login conferido no servidor,
registros só para o administrador, empresa A sem acesso à B, sem cookie de sessão (o login vai no
cabeçalho), senhas com hash no Firebase (o sistema nunca guarda senha), limite de tentativas, sem
SQL, texto do usuário escapado, cabeçalhos, HTTPS e dependências. O que mudou:

- **Cópia do banco (backup), `backend/backup.py`.** O plano grátis do Firebase não tem backup.
  - **Cópia diária automática** por e-mail, a partir das 3 h de Brasília (`BACKUP_HORA`), sem as
    fotos do motorista (desde 25/12 elas vão num arquivo à parte, veja a seção acima). O arquivo `.rv3` vai **trancado** com `BACKUP_SENHA` (AES-256-GCM, chave pela senha
    com PBKDF2-SHA256): quem só tiver o e-mail não lê os dados dos clientes. Sem `BACKUP_SENHA` o
    servidor não manda a cópia. Precisa também de `RESEND_API_KEY` e de `BACKUP_EMAIL_PARA` (ou
    `ALERTA_EMAIL_PARA`).
  - **Acessos → Cópia do banco:** mostra se a cópia diária está ligada (e o que falta), a última
    enviada e a última baixada; avisa se passar 7 dias sem cópia. **Baixar cópia agora** devolve o
    `.json` pronto para importar (e vira alerta de segurança). **Abrir cópia que chegou por e-mail**
    destranca o `.rv3` no próprio navegador com a senha e baixa o `.json`.
  - Para voltar: `docs/restauracao.md`.
- **E-mail pelo Resend (`backend/correio.py`).** O Railway no plano Hobby bloqueia SMTP (portas 25,
  465 e 587; só o plano Pro libera), então os alertas de 12/12 não chegariam por e-mail. O servidor
  agora envia pelo Resend, por HTTPS: `RESEND_API_KEY` no Railway. Sem domínio verificado, o Resend
  só entrega para o e-mail da própria conta do Resend (sai de `onboarding@resend.dev`), que é
  exatamente o caso dos alertas e da cópia. Sem a chave, tenta o SMTP do Gmail (funciona no plano Pro).
- **Valide toda entrada:** limites em todos os pedidos ao servidor (tempo do motor de rotas de 1 a
  60 s, até 10.000 pedidos por roteirização, coordenadas válidas, nomes até 120 caracteres, listas
  com teto). `backend/tests/test_validacao.py`.
- **Restrinja uploads:** além da extensão, o começo do arquivo tem de bater com o tipo (PDF, planilha,
  XML, CSV), e a planilha `.xlsx` (que é um zip) não pode passar de 200 MB aberta (zip-bomba).
- **Proteção contra robôs:** o login já tem o freio do Firebase, o servidor bloqueia quem erra muito
  e os formulários da página de vendas têm o campo-isca. A tela já deixa passar o reCAPTCHA do Google
  (CSP), para ligar a proteção contra robôs do Firebase (Identity Platform → reCAPTCHA, primeiro em
  modo de auditoria) sem mexer no código.

Variáveis novas no Railway: `RESEND_API_KEY`, `BACKUP_SENHA` (segredos: saem do log),
`BACKUP_EMAIL_PARA` (opcional), `RESEND_DE` (opcional), `BACKUP_HORA` (opcional).
Testes: `tests/tela/t_backup.js` (o `.rv3` do servidor é aberto no navegador),
`backend/tests/test_backup.py`, `backend/tests/test_validacao.py`.

## Segurança: os 20 pontos para ninguém invadir o sistema (12/12/2026)

Revisão pela lista "20 coisas pra pedir pro Claude pra nenhum hacker invadir o seu app". O que mudou:

- **Senha padrão acabou.** O acesso de demonstração não tem mais campo de senha nem senha lembrada no
  navegador (ela se repetia em todas as contas). O sistema gera uma senha provisória diferente
  (`rv3-` + 10 caracteres) e grava `senhas/<uid>.provisoria = true`. No primeiro login a pessoa vê
  "Crie a sua senha" (8+ caracteres, letras e números, diferente da provisória) e só entra depois.
  Na página Acessos, **Pedir nova senha** faz o mesmo numa conta que já existe (use nas demonstrações
  criadas antes de 12/12). Sem as regras novas coladas, a entrada não trava (só não pede a troca).
- **Duas etapas no administrador.** Login com senha + código de 6 números do aplicativo autenticador
  (TOTP). Liga em Acessos → "Entrar em duas etapas". Precisa antes: (1) no console do Firebase,
  Authentication → Configurações → **Fazer upgrade para o Identity Platform** (sem custo no plano
  Spark, limite de 3.000 usuários por dia); (2) ligar o TOTP no projeto, uma vez, pelo Cloud Shell:

  ```
  curl -X PATCH "https://identitytoolkit.googleapis.com/admin/v2/projects/slog-pedidos/config?updateMask=mfa" \
    -H "Authorization: Bearer $(gcloud auth print-access-token)" -H "X-Goog-User-Project: slog-pedidos" \
    -H "Content-Type: application/json" \
    -d '{"mfa":{"providerConfigs":[{"state":"ENABLED","totpProviderConfig":{"adjacentIntervals":5}}]}}'
  ```
  O Firebase exige o e-mail confirmado (a tela manda o link). Depois de ligado, a variável
  `ADMIN_EXIGE_2FA=1` no Railway faz o servidor recusar o administrador que entrou sem o código.
  **Guarde a chave do autenticador**: sem ela e sem o celular, a conta só volta pelo console do Google.
- **Bloqueio de quem erra muito** (`backend/seguranca.py`): 30 respostas 401 (token falso ou vencido,
  chave da API errada) de um IP em 10 minutos bloqueiam esse IP por 15 minutos (429). `/health` e
  `/status` ficam livres. O login com e-mail e senha já é travado pelo próprio Firebase.
- **Alerta de algo estranho:** o servidor grava em `seguranca/eventos/<AAAA-MM>/` (3 meses) cada IP
  bloqueado e cada entrada do administrador num navegador novo (cada navegador do administrador guarda
  um código aleatório; só o resumo dele vai para o banco). Aparecem em Acessos → "Alertas de
  segurança", com ponto vermelho no menu quando há alerta não visto. Com `ALERTA_EMAIL_PARA` no
  Railway e o envio de e-mail configurado, também chega por e-mail (no máximo um por tipo a cada
  10 minutos). **Correção de 14/12:** o Railway no plano Hobby bloqueia SMTP, então o envio passou
  para o Resend (`RESEND_API_KEY`, veja a seção de 14/12).
- **Cabeçalhos de segurança:** o servidor manda `Strict-Transport-Security` (só HTTPS por 1 ano),
  `Content-Security-Policy` (nada de página, script ou quadro), `Permissions-Policy`,
  `Cross-Origin-Opener-Policy`, além dos de antes. A tela (`index.html`) e a do motorista têm CSP com a
  lista dos sites que usam: script, conexão, imagem e estilo de qualquer outro site são recusados, e
  `eval` também (isso fecha de novo a falha CVE-2024-4367 do pdf.js 3.11). **Site novo que a tela
  precisar usar tem de entrar na CSP** (`tests/tela/t_csp.js` lista o que precisa passar).
- **Não abre dentro de outro site:** como o GitHub Pages não deixa pôr cabeçalho, um bloco
  "anti-quadro" esconde a página quando ela está dentro de um quadro. A rota de exemplo
  (`motorista.html#demo`) continua aparecendo na página de vendas; a rota de verdade, não.
- **Bibliotecas:** python-multipart 0.0.34 e python-dotenv 1.2.4. Conferidas as falhas publicadas:
  Firebase JS 10.12.0 (a única, CVE-2024-11023, foi corrigida na 10.9.0), starlette 1.7.0,
  pdfminer.six 20260107 (vem do pdfplumber) e h11. pdf.js 3.11.174 tem a CVE-2024-4367, travada por
  `isEvalSupported:false` e agora também pela CSP.
- **Corrigido junto:** a mensagem de erro da página Acessos ("Esse e-mail já tem cadastro" etc.) ia
  para um elemento escondido da tela de aceite, que tinha o mesmo `id="ac-msg"` desde 09/12.

Os outros pontos da lista já estavam cobertos: banco fechado por regras (raiz sem leitura nem
gravação), servidor sem SSH (Railway), sem site de teste aberto, documentação da API desligada
(`DOCS_PUBLICAS`), login com a mesma mensagem para e-mail inexistente e senha errada, link de senha do
Firebase com prazo e link do motorista que vence em 7 dias, assinatura do token conferida pelo Firebase,
administrador conferido no servidor e nas regras, limites por conta e tamanho máximo de envio, sem
redirecionamento e sem cupom ou pagamento no sistema.

**Para valer:** colar `firebase/database.rules.json` no console do Firebase (nós `senhas` e
`seguranca`); marcar "Enforce HTTPS" no GitHub Pages da página de vendas; no console do Firebase,
Authentication → Configurações → "Proteção contra enumeração de e-mails" ligada.
Testes: `tests/tela/t_seguranca.js`, `tests/tela/t_csp.js`, `backend/tests/test_seguranca_bloqueio.py`.

## Contrato, termo de uso, privacidade e aceite (09/12/2026)

**Documentos** (`legal/`): contrato de licença de uso (com o acordo de tratamento de dados, o nível de serviço e as regras de uso como anexos), termo de uso para usuários, aviso de privacidade do sistema, lista de suboperadores, aviso ao motorista e termo do piloto Cliente Fundador.
- O texto fica em `legal/fonte/*.md` e os dados da empresa em `legal/empresa.json` (razão social, CNPJ, endereço, e-mail, encarregado, horário do suporte, onde ficam os servidores).
- `python3 ferramentas/legal/gerar.py` gera `legal/<doc>.html`, `legal/index.html` e `legal/versoes.json` (versão e hash SHA-256 de cada página).
- Com `"provisorio": true` em `empresa.json`, as páginas mostram "Rascunho" e o sistema **não pede aceite** nem mostra o aviso ao motorista.
- **Em vigor desde 09/12/2026** (versão 1.0), com os dados do MEI atual (68.080.201 HENRIQUE G. S., CNPJ 68.080.201/0001-80, Guarulhos/SP). Cada versão fica guardada em `legal/v/`. Se o texto mudar sem aumentar a `versao` no cabeçalho do `.md`, o gerador para com erro, porque o aceite precisa apontar para um texto fixo.
- **Quando a empresa nova (SLU) tiver CNPJ:** troque razão social, CNPJ e endereço em `empresa.json`, aumente a `versao` dos documentos (por exemplo, 1.1), ponha a nova `"VIGENCIA"` e gere de novo. O aceite aparece de novo para todos, com o contratante novo.
- **Publique as regras novas do banco** (`firebase/database.rules.json`: nós `aceites`, `registros_acesso`, `empresas/<eid>/aceite_contrato` e `entregador/<token>/ciencia`). Sem elas, o aceite é recusado e o sistema deixa entrar sem pedir.

**Aceite no sistema** (tela antes do painel, só com documentos em vigor):
- **Contrato:** aceito uma vez por empresa, por quem responde por ela. Grava `empresas/<eid>/aceite_contrato/<versão>` e `aceites/<uid>/contrato_<versão>`.
- **Termo de uso:** cada usuário aceita. Grava `aceites/<uid>/usuario_<versão>`.
- **Quem não responde pela empresa** aceita só o termo e entra. O painel mostra uma faixa até o contrato ser aceito, com o botão "Sou o responsável: aceitar agora".
- **Conta de demonstração:** aceita só o termo.
- **O administrador** não aceita.
- **O que fica gravado:** versão, hash, hora do servidor (as regras do banco conferem), navegador, empresa e, no termo, se a pessoa disse que responde pela empresa. O registro não pode ser trocado nem apagado pela tela.
- **O IP** é completado pelo servidor de rotas (`POST /registro`, tipo `aceite`), porque o navegador não sabe o próprio IP.
- **Versão nova** de um documento faz o aceite aparecer de novo no próximo acesso.

**Registro de acesso** (Marco Civil, art. 15):
- A cada entrada no painel, `POST /registro` (tipo `acesso`) grava data e hora do servidor, IP, navegador, uid e papel em `registros_acesso/<AAAA-MM>/`.
- Os meses com mais de 6 meses saem a cada gravação.
- Só o administrador lê. A tela não grava nem lê esse nó.
- Funciona já, mesmo com os documentos em rascunho.

**Aviso ao motorista:**
- Com documentos em vigor, o link criado pelo painel leva `info.aviso` (versão e nome da transportadora).
- Na primeira abertura, o link mostra "Antes de começar": quem gerencia a rota, quando a localização é usada, o que vai na baixa e para quê. Depois vem o botão "Entendi, ver a rota".
- A ciência fica em `entregador/<token>/ciencia` (versão e hora do servidor, sem troca) e no celular. Sem sinal, é gravada quando a conexão voltar.
- Links antigos e da demonstração não mostram o aviso.

**Site de vendas:** termos e privacidade do site, versão 2.0, no ramo `legal-v2` do repositório da página. Esperam o CNPJ novo.

Testes:
- `tests/tela/t_aceite.js`: rascunho, responsável, segundo usuário, quem não responde pela empresa, faixa, demonstração, sair e aviso ao motorista;
- `tests/tela/t_regras_aceite.js`: regras do banco;
- `backend/tests/test_registros.py`: registro de acesso, apagar o que passa de 6 meses e IP do aceite.

No harness da tela, `legal/versoes.json` responde vazio por padrão, então as outras suítes não veem o aceite.

## Coleta no meio do dia: qual veículo na rua pode buscar (05/12/2026)

Chegou uma coleta com os veículos já na rua. O sistema mostra quem pode buscar: os 3 com menos tempo a mais, com quanto sobra de espaço, a hora que chega na coleta e a nova hora de volta. O operador escolhe e a parada entra na rota e no link do motorista, na ordem certa. Nada é encaixado sozinho.

**Onde aparece:**
- No painel, em Alertas: "Coletas pendentes com veículo na rua". Clicar abre a coleta (uma só) ou Pedidos com o filtro em Coletas.
- Aviso no canto da tela quando entra uma coleta nova (e-mail, API, planilha ou à mão) e há rota de hoje na rua. "Ver quem pode buscar" abre a coleta e já calcula.
- Na ficha da coleta pendente: "N veículos na rua hoje · Ver quem pode buscar".

**Quem entra no cálculo:** rotas confirmadas com a data de hoje, em rota. Para cada uma:
- **Onde está:** localização do celular de até 20 min; senão a última parada com baixa; senão o centro de distribuição (na hora da saída, se ainda não saiu). A tela diz qual foi usada.
- **O que está a bordo:** entregas sem baixa "feito" (a não realizada volta no baú) e coletas já feitas.
- **O que falta:** as paradas sem baixa, na ordem de visita.
- Rota com todas as baixas há mais de 1 h e sem localização fica de fora (já deve estar no CD).

**No servidor (`backend/encaixe.py`, `POST /sugerir-coleta`):** para cada veículo, testa a coleta em cada posição do que falta (inserção mais barata). Confere o peso e o m³ a bordo em cada trecho, o horário da coleta (se agendada para hoje) e a jornada de 10 h. Entre as posições que servem, prefere a que não atrasa parada com horário marcado e depois a de menor tempo a mais. Devolve as 3 melhores e quantos ficaram de fora por falta de espaço, horário ou jornada. Até 40 veículos e 120 paradas por veículo. Não grava nada.

**Ao encaixar (depois de confirmar):**
- A coleta vai para o **fim** da lista de paradas da rota e do link do motorista. As baixas do motorista são gravadas pelo número da parada, então nenhuma parada muda de número.
- O campo `ordem` diz a sequência de visita. Só as paradas que mudam de lugar ganham `ordem`; sem o campo, vale o número da parada (rotas antigas continuam iguais).
- A parada leva `encaixe: true` e a chegada prevista. A rota soma paradas, coletas, kg, m³, km e tempo, guarda o registro em `encaixes` e apaga o traçado (é medido de novo).
- O pedido passa a "despachado" nessa rota.
- Se a rota ganhou baixa ou parada desde o cálculo, ou o cálculo tem mais de 10 min, nada é gravado e a tela pede para calcular de novo.
- Depois aparece "Avisar o motorista pelo WhatsApp" com a NF, o endereço e o link.

**Ordem de visita no resto do sistema:** página Rotas (lista e mapa), clique na parada do mapa, plano de carga, ocupação e "fora da ordem" dos relatórios, medir pelas ruas, veículo simulado e link de exemplo da conta de demonstração. No planejado × realizado, o trecho que passa pela coleta encaixada não conta no tempo (a previsão das paradas seguintes não é refeita).

**Na tela do motorista:** a lista segue a ordem de visita e a coleta encaixada tem a etiqueta "Nova". Com a página aberta, a parada nova aparece sozinha, com o aviso "Nova parada na sua rota" e vibração.

**Conta de demonstração:** o encaixe fica só na tela; a posição é a do veículo simulado.

**Limites:**
- A previsão de chegada das paradas seguintes não é refeita; só a da coleta nova.
- A posição sem GPS é estimada pela última baixa.
- Distância pelo OSRM público; se ele não responder, em linha reta (a tela avisa).

Testes: `backend/tests/test_encaixe.py` (motor) e `tests/tela/t_encaixe.js` e `t_encaixe_demo.js` (tela, link do motorista e demonstração).

## Jornada de 10 horas (02/12/2026)

A rota automática fecha a viagem em 10 horas: 8 h de jornada + 2 h extras, por pedido do Henrique. Não há campo nem opção na tela. Antes era 8 h; por algumas horas do mesmo dia ficou sem limite, mas aí um caminhão grande com pedidos pequenos saía com centenas de paradas numa rota só.

**O que fecha a viagem:**
- a capacidade (peso e m³);
- o limite de paradas, se alguém preencher;
- as 10 h, contando trânsito, 15 min por parada e espera por horário marcado.

**No motor (`backend/vrp_solver.py`):**
- `JORNADA_S = 10 * 3600`.
- `solve_vrp` e `avaliar_sequencia` aceitam `jornada_s`. Vazio usa as 10 h; os testes passam 8 h explícitas para conferir o mecanismo.

**Na tela:** o texto do limite de paradas e o do resultado voltaram a falar da jornada, agora "de 10 horas".

## m³ na lista de pedidos e na ficha (02/12/2026)

A pesquisa de cubagem de 02/12 mostrou que o m³ existia no sistema, mas não aparecia onde se decide.

**Lista de Pedidos.** Cada nota mostra "kg · vol. · m³":
- "~" na frente quando o m³ foi estimado pelo peso;
- **sem m³** em laranja quando a nota não tem medida;
- ⚠ quando a medida não combina com o peso.

**Ficha do pedido** (aberta pelo mapa, pelas rotas e pelo "Ver quais"):
- o m³ e de onde veio (planilha, nota, CT-e, digitado, produtos, estimado);
- o **peso cubado**, quando passa do peso real, com o fator do frete;
- o aviso de medida estranha, com quantos kg por m³ ela dá.

**Correção no aviso de medida estranha.** Abaixo de 1 kg por m³, a conta arredondava para zero e o aviso sumia. Era o caso típico de alguém digitar 60 m³ no lugar de 0,06. Agora o aviso mostra uma casa decimal.

Teste: `tests/tela/t_cubagem_lista.js`.

## Relatórios reorganizados (02/12/2026)

Mudanças feitas a partir da pesquisa de relatórios de 02/12/2026. A tela agora começa pelo que precisa
de ação e pelas taxas, não por totais.

**Ordem da tela:**
1. **Precisa de atenção.** Só aparece quando há algo para resolver, e cada item tem "Ver quais":
   - paradas sem baixa em rotas de dias anteriores (as rotas de hoje ainda estão na rua);
   - entregas feitas sem foto do canhoto;
   - pedidos que esperam há mais de 1 dia a correção do endereço ou a instrução do embarcador.
2. **Cartões com taxa e comparação com o período anterior.** O período anterior tem o mesmo tamanho;
   em "Este mês" e "Mês passado", é o mês anterior.
   - **Sucesso nas entregas** e **sucesso nas coletas**, agora separados. O de coletas só aparece se
     houver coletas.
   - **Feitos na 1ª tentativa:** dos pedidos que passaram por uma rota do período, os feitos sem
     tentativa sem sucesso antes.
   - **Canhotos com foto:** das entregas feitas, as que têm foto. O cartão só aparece quando há dado.
   - **Custo por parada feita (≈).**
3. **Linha de volume:** rotas, paradas, feitas, não feitas, kg, km e custo estimado. Antes esses números
   eram cartões.
4. **Por que não foi feito:** cada motivo traz o responsável ("cliente" ou "transportadora"), pela mesma
   regra da reentrega. Quando há coletas, separa entregas e coletas.
5. **Reentregas:** igual a antes.
6. **Por cliente:**
   - Colunas: paradas, feitas, não feitas, sucesso, 1ª tentativa, peso, custo ≈ e custo por kg
     taxado.
   - Cliente é o destinatário; na coleta, o remetente.
   - Mostra os 15 clientes com mais paradas; a planilha traz todos.
   - Substitui a tabela "custo por cliente" que ficava dentro do custo.
7. **Por motorista:** ganhou a coluna 1ª tentativa.
8. **Rotas do período:**
   - Mostra 10 colunas.
   - Medida, km do painel, km do GPS, tempo real e fora da ordem aparecem em **"Mais colunas"**, na
     impressão e na planilha.
   - O km é inteiro, com ≈ quando foi estimado em linha reta.
9. **Eficiência da operação (recolhível):**
   - Junta planejado × realizado, ocupação, custo por veículo e peso cubado.
   - Começa fechada e lembra a escolha ao trocar de período.
   - Na impressão sai aberta.

**Barra:** "Custos dos veículos" e "Códigos do SSW" ficam em "Ajustes", porque são configuração.
"Baixas para o SSW" continua nas ações.

**Foto do canhoto na baixa do pedido:** ao aplicar a baixa do motorista, o pedido guarda `baixa.foto`
(true ou false). Se a foto chega depois, só esse campo muda. A regra do Firebase de `pedidos_rota` já
aceita o campo, então não há regra nova para publicar.
- Baixa antiga, sem o campo, só entra na conta enquanto o link do motorista ainda tiver a baixa
  (7 dias); depois disso fica fora.

**Planilha:** ganhou o resumo por tipo (entregas, coletas, 1ª tentativa e canhotos), os motivos com o
responsável e a parte por cliente completa (com peso taxado e custo do rateio). Por motorista ganhou a
1ª tentativa.

**Ainda não entrou, porque depende de dado novo:**
- prazo prometido por pedido (no prazo, OTD e OTIF);
- chegada e saída por parada (tempo no cliente);
- entrega parcial ou com avaria (o "in full");
- relatório para o embarcador. Precisa do remetente em cada pedido: o XML da NF-e traz, mas a
  planilha não;
- envio agendado por e-mail;
- controle de quais baixas já foram enviadas ao SSW.

Testes: `tests/tela/t_relatorios_acao.js` (novo); `t_relatorios`, `t_custo` e `t_km_realizado` foram
ajustados ao novo layout.

## Peso por pedido: só os leves ou só os pesados (02/12/2026)

Na mesma tela, logo abaixo dos volumes, **"Peso por pedido"**: a viagem leva só os pedidos de uma faixa
de peso. Botões: Qualquer peso, até 30 kg, até 100 kg, até 300 kg e a partir de 500 kg. Dois campos
para faixa própria: "A partir de (kg)" e "No máximo (kg)". Exemplo: a Fiorino sai com "até 300 kg" e o
toco com "a partir de 500 kg".

- **Regra:** "a partir de X" **inclui** X; "no máximo Y" **inclui** Y.
- **Formato:** aceita o jeito brasileiro: 1.500 é mil e quinhentos e 12,5 tem decimal.
- **Que peso vale:** o **peso real da nota**, o mesmo da barrinha. O m³ continua conferido à parte,
  contra o baú. O peso cubado não entra na faixa: ele é uma régua de cobrança de frete, e usá-lo
  aqui contaria o volume duas vezes. O fator 300 kg/m³ é convenção da NTC, não norma da ANTT.
- **Pedido sem peso na nota:** com uma faixa ligada, fica fora e a tela diz isso. Contar como 100 kg
  poderia mandar um palete para a Fiorino. Sem faixa, nada muda: ele continua contando como 100 kg
  na capacidade.
- **Fora da faixa:** o pedido fica fora desta viagem e continua pendente. Os textos dizem "fica fora
  deste veículo", não "não cabe".
- **Nota embaixo dos campos:** conta na hora quantos entram e com quantos kg, e quantos ficam fora,
  separando mais pesados, mais leves e sem peso.
- **Confirmação, resultado e mapa de montar:** mostram o motivo de cada pedido em "Ver quais", como
  nos volumes.
- **Onde fica guardado:** por tipo de veículo, neste aparelho (`localStorage` `rotav3_kgmin` e
  `rotav3_kgmax`).
- **Faixa inválida:** mínimo maior que o máximo, ou texto no lugar do número, não deixa continuar.
- **Vários veículos:** o campo some, como nos volumes.

A pesquisa de 02/12/2026 orientou os botões, a regra do "a partir de" e o caso do pedido sem peso.
O até 30 kg vem do limite de encomenda dos Correios, e as faixas de 10 a 200 kg, da planilha NTC de
carga fracionada.

Teste: `tests/tela/t_peso_pedido.js`.

## Clicar num ponto do mapa abre o pedido (27/11/2026)

Em qualquer mapa, clicar (notebook) ou tocar (celular) num ponto leva ao pedido. Segurar o dedo
continua mostrando o resumo rápido (a etiqueta do Leaflet).

| Mapa | O que acontece |
|---|---|
| Roteirização (resultado) | Parada de um pedido abre o pedido direto. Parada "2–3" (várias notas no mesmo endereço) abre uma lista curta para escolher. |
| Rotas (mini mapa de cada rota) | Abre a janela da parada: nota, endereço, peso, volumes, horário previsto, **baixa do motorista** (feita, não realizada com o motivo, ou aguardando) e **📷 Ver foto** do canhoto, quando houver. "Abrir pedido completo" aparece enquanto o pedido está na lista de pedidos; entregue, ele sai da lista e a janela mostra o que ficou guardado na rota. |
| Mapa (página) | Pino continua abrindo o pedido. A bolha da cidade (pedidos com ponto a confirmar) abre a lista desses pedidos, até 50, para abrir um e marcar o ponto. |
| Dashboard | A bolha da cidade leva ao Mapa já mostrando aquela cidade. |

- Janela nova: `#modal-parada` (`_mostrarParada`, `_itemParada`, `fecharParada`, `abrirPedidoDaParada`).
  Fica antes de `#modal-foto` no HTML para a foto abrir por cima. Esc fecha.
- A linha tracejada do CD até a bolha não recebe mais o clique (`interactive:false`), para não
  roubar o toque do centro da bolha.
- No mini mapa das Rotas o índice da parada é o da rota (`rota.paradas`), onde estão as baixas,
  mesmo quando alguma parada não tem ponto no mapa.
- Teste: `tests/tela/t_clique_mapa.js` (notebook e celular).

## Dias grandes, agregado por último e textos revisados (27/11/2026)

- **Limite de pedidos por cálculo: 439, não 450.** O OSRM público aceita 100 × 100 células por
  consulta e o servidor faz no máximo 20 consultas (`OSRM_LIMIT`, `OSRM_MAX_BLOCOS`): 439 pedidos
  + o CD = 440 pontos, 22 linhas por consulta, 20 consultas. Acima disso o km sai em linha reta.
- **Recorte automático:** quando há mais de 439 pedidos e as viagens enviadas não comportam mais
  que 439 paradas juntas (soma do máximo de paradas dos veículos), vão ao cálculo só os 439 mais
  perto do CD, com as reentregas e os agendados de hoje primeiro. O km sai pelas ruas e os outros
  ficam pendentes (o resumo conta todos e diz o recorte). Com vários veículos que juntos levam mais
  de 439, nada é cortado e a nota pede para escolher uma cidade ou separar entregas e coletas.
- **Agregado por último:** na frota do dia, o veículo cadastrado como agregado leva 20.000 a mais no
  custo fixo do motor (`CUSTO_AGREGADO`, em segundos de rota, abaixo da multa de 100.000 por pedido
  não atendido). O motor usa primeiro os próprios e chama o agregado quando eles não dão conta.
  Depende do servidor com o `custoFixo` (commit df65095); o servidor antigo ignora o campo.
- **Limites reais de uma viagem (não mudaram):** até 20 paradas por viagem (tela), 15 min por parada
  e jornada de 8 h no motor. Um veículo = uma viagem por cálculo; na frota do dia, até 40 veículos
  (10 por tipo).
- **Textos:** erro de rede vira "sem conexão agora; confira a internet" (antes "Failed to fetch"),
  erro 5xx vira "o cálculo não respondeu agora", "Mapa atualizado: 0 pedidos localizados" não
  aparece mais quando só houve conferência, e as mensagens de entrada automática, ajuste de tempo,
  mapa da rota e assistente ficaram sem falar de servidor.
- **Carga com 2.000 pedidos** (`tests/tela/carga_2000.js`, roda à mão: `node carga_2000.js 2000 20`):
  abrir o sistema ~0,9 s; Pedidos ~0,2 s; Mapa com 2.001 marcadores, Cubagem, Relatórios e
  Roteirização abaixo de 0,1 s; memória ~43 MB; sem erros (Chromium sem tela, notebook do teste).
  Testes: `tests/tela/t_limite_ruas.js` e `t_custo_veiculo.js`.

## Tela Cubagem (volume), reorganizada (26/11/2026)

A antiga "Medidas e cubagem" (menu "Produtos") misturava a regra de frete com o cadastro de
medidas e ficava vazia para quem importa planilha ou PDF. Agora (menu **Cubagem**), de cima para baixo:
1. **Pedidos pendentes:** quantos têm m³ (e o total em m³), quantos estão estimados pelo peso e
   quantos estão sem, com barra e legenda. Lista dos sem m³, do mais pesado para o mais leve (até
   15), com **Informar m³**, que abre o pedido. O pedido do XML diz quantos produtos faltam medir.
2. **De onde vem o m³:** cada forma com quantos pedidos usam e a ação: CT-e ou planilha do
   sistema de transporte (Importar arquivos), digitado no pedido, escrito na nota, medidas dos
   produtos (Medir produtos, só com nota em XML) e estimado pelo peso (liga e desliga aqui, com os
   kg em cada m³; é a mesma configuração da Roteirização, guardada no aparelho).
3. **Medidas dos produtos:** só aparece com pedido vindo do XML ou com produto já medido.
4. **Fator de cubagem (frete)**, no fim, explicado como regra de cobrança, com um exemplo que usa o
   fator salvo (10 caixas de 50 × 40 × 30 cm = 0,6 m³ = 180 kg cubados com 300 kg por m³).

Nada mudou na conta do m³ nem no banco. Teste: `tests/tela/t_cubagem_tela.js`.

## Km estimado: aviso neutro e "Medir pelas ruas" (26/11/2026)

Quando o cálculo pelas ruas não fica pronto na hora (o OSRM público não responde) ou junta mais de
100 paradas, o km e os horários saem estimados em linha reta. Os avisos agora dizem só isso, sem
falar de servidor fora do ar, e oferecem a correção:
- **Relatórios:** "📏 X dos Y km deste relatório (N rotas) estão estimados em linha reta. Pelas
  ruas, o km costuma ser maior." com o botão **Medir pelas ruas**. A coluna Medida e a planilha
  dizem "estimado (linha reta)" ou "estimado (mais de 100 paradas)".
- **Rotas:** selo neutro "km estimado" com "medir pelas ruas".
- **Roteirização (resultado):** o aviso da rota tem "Medir pelas ruas", que mede de novo a rota na
  ordem em que está.
- **Medir pelas ruas numa rota confirmada:** chama `/avaliar` com as paradas na mesma ordem, a saída
  e a volta da rota (uma rota por vez, 1,1 s entre elas, pelo limite do OSRM público). Só grava se
  vier pelas ruas: `km`, `tempo_min`, `fonte_dist: 'OSRM'`, o horário previsto de cada parada e o
  custo refeito com as mesmas taxas da rota (parte do km × km novo ÷ km antigo; parte das horas ×
  tempo novo ÷ tempo antigo; diária igual). Guarda `km_reta` (o km estimado) e `medida_ruas_em`.
  Rota com mais de 100 paradas ou parada sem ponto no mapa continua estimada, sem botão.
- A causa de fundo continua: o OSRM público não tem garantia. A solução definitiva é um OSRM
  próprio (ou o Google Routes) antes do primeiro cliente pagante.

Teste: `tests/tela/t_km_estimado.js` (e `t_relatorios.js`, `t_ajuste.js`, `t_manual.js`).

## Reentrega com prioridade e custo da rota em reais (26/11/2026)

**Reentrega.** Quando o motorista marca "não realizado", o pedido volta para os pendentes, a
tentativa é contada (`tentativas`) e ele ganha uma situação (`reentrega`) conforme o motivo:

| Motivo | Situação | Prioridade | Responsável |
|---|---|---|---|
| Cliente ausente, Estabelecimento fechado, Outro | volta na próxima rota | 2 | destinatário (outro) |
| Não deu tempo na rota | volta na próxima rota | 3 | transportadora |
| Endereço não encontrado | aguarda correção do endereço | 2 | destinatário |
| Recusado pelo cliente, Mercadoria com avaria | aguarda instrução do embarcador | 1 | destinatário / transportadora |

- Na 3ª tentativa sem sucesso, mesmo "cliente ausente" para e aguarda instrução (o mais comum no
  setor são até 3 tentativas). "Liberar para a próxima rota", no pedido, dá mais uma tentativa.
  Corrigir o endereço ou o ponto no mapa e salvar libera "aguarda endereço".
- Quem aguarda endereço ou instrução **não entra** na roteirização; a confirmação diz quantos ficaram
  de fora. Quem está na fila vai ao motor de rotas com `prioridade` (urgente vale 2): a penalidade de
  deixar o pedido de fora é multiplicada por 1 + 2 × prioridade. Quando não cabe tudo, o motor deixa
  para depois um pedido novo antes de uma reentrega.
- Pedidos e rota mostram "↻ 2ª tentativa", "Aguarda endereço" ou "Aguarda instrução". O pedido
  mostra quantas vezes falhou, a última ocorrência e o que fazer. Relatórios → "Reentregas": o que
  espera agora e as tentativas do período por responsável (as do destinatário ou do embarcador
  costumam ser cobradas como reentrega, se o contrato prevê). O sistema não calcula a taxa: não tem o frete.

**Custo da rota.** custo = km × R$/km + horas × R$/hora + diária.
- R$/km = preço do combustível ÷ consumo + pneus e manutenção; R$/hora = (salário do motorista +
  ajudantes × salário do ajudante) × (1 + encargos) ÷ 220 h; diária = custos fixos do veículo no dia.
- Valores de partida (Relatórios → **Custos dos veículos**, editáveis, `config/custos`):
  - combustíveis da ANP, síntese semanal nº 45/2026 (1 a 7/11), média Brasil: diesel S10 R$ 7,30,
    gasolina comum R$ 6,47 e etanol hidratado R$ 4,15 (a gasolina era R$ 6,67 do IPTL até 26/11;
    passou para a ANP para os três virem da mesma pesquisa);
  - salários = pisos de maio/2026 do SINDICARGAS Guarulhos e Arujá (SETCESP): motorista B
    R$ 2.660,40 (Fiorino), C e D R$ 2.956,92 (VUC, 3/4, Toco, Bitruck), carreta R$ 3.245,96,
    ajudante R$ 2.108,03;
  - consumo (km/l), estimativa de mercado para entrega urbana: Fiorino 10 (gasolina), VUC 6,5,
    3/4 6, Toco 4,5, Bitruck 3, Carreta 2,2;
  - encargos e benefícios: 70% (estimativa).
  - **Pneus e manutenção e a diária vêm zerados**: não há referência pública confiável por tipo de
    veículo; a tela avisa até a empresa preencher.
- O resultado da roteirização mostra o custo de cada rota, o total e o custo por parada. A rota
  confirmada guarda `veiculo_tipo` e `custo`. Relatórios: custo total, coluna por rota, custo por
  cliente (a rota é dividida pelo peso taxado, o maior entre o real e o cubado, como no frete-peso) e
  na planilha. Rotas antigas sem custo guardado são calculadas pelo nome do veículo.
- O custo ainda **não** decide a escolha dos veículos no motor de rotas (continua o custo de uso em
  segundos da frota mista). Próximo passo, depois de as empresas preencherem os custos reais.

**Regras novas do Firebase:** `config/custos`. Testes: `backend/tests/test_vrp_prioridade.py`,
`tests/tela/t_reentrega.js`, `t_custo.js` e `t_regras.js`.

**Custo de cada veículo do cadastro (26/11/2026).** Em Motoristas, cada veículo tem agora:
- **Vínculo:** próprio da empresa ou agregado/terceiro.
- **Próprio:** combustível conforme o tipo (Fiorino/utilitário: gasolina, etanol ou diesel de van;
  VUC para cima: só diesel) e o consumo da placa em km/l. Em branco, vale o consumo do tipo em
  Custos dos veículos; com etanol, 70% do que o tipo faz com gasolina. Salário, encargos,
  ajudantes, pneus e manutenção e diária continuam os do tipo.
- **Agregado:** valor por saída e/ou por km, o que a empresa paga a ele. Combustível e motorista
  são dele e não entram na conta. Sem nenhum dos dois valores, o cadastro não salva.
- Campos no veículo (`motoristas/<id>`): `comb`, `cons`, `vinculo: 'agregado'`, `ag_saida`, `ag_km`.
  Veículo sem esses campos continua como antes (o padrão do tipo).
- A rota usa o veículo dela (um só ou a frota do dia). O 💰 da rota diz o combustível ou
  "agregado", e a dica mostra o consumo usado. A nota do resultado separa próprio e agregado e
  avisa agregado sem valor. A rota confirmada guarda `custo.comb` ou `custo.agregado`.
- Relatórios → Custo das rotas: tabela **por veículo** (placa), com viagens, km planejado, km
  realizado (painel ou GPS, e em quantas viagens houve registro), custo e custo por km. Na planilha,
  a seção "Custo por veículo".
- Isto não é controle de frota: não registra abastecimento, manutenção, pneus nem documentos. O
  consumo é o que a empresa informa.

**Regras novas do Firebase:** `config/custos/etanol` e a validação de `comb`, `cons`, `vinculo`,
`ag_saida` e `ag_km` em `motoristas`. Teste: `tests/tela/t_custo_veiculo.js` (e `t_regras.js`).

## SSW: relatório da opção 081 na importação e baixas para o SSW (26/11/2026)

**Ida (SSW → RotaV3).** No SSW, a opção 081 exporta as entregas pendentes da unidade em CSV. Em
Pedidos → Importar notas, o CSV entra como qualquer planilha:
- **CSV de verdade:** campo entre aspas (com `;` ou quebra de linha dentro), separador `;`, `,` ou
  TAB, e o arquivo em UTF-8 ou Windows-1252 (relatório de sistema costuma sair assim; antes os
  acentos quebravam). Título antes do cabeçalho é pulado: o cabeçalho é a linha com mais nomes
  conhecidos entre as 15 primeiras. Vale também para Excel.
- **Colunas novas:** chave da NF-e (pelo nome ou pelo conteúdo: 44 números com dígito verificador
  certo), CT-e/CTRC, setor e peso cubado. Com a chave, o pedido fica na mesma chave do XML da nota
  (não duplica) e o número da nota sai de dentro da chave se não houver coluna de NF.
- **Remetente e destinatário na mesma linha:** na entrega valem as colunas do destinatário (nome,
  endereço, bairro, cidade, UF, CEP); na coleta, as do remetente. "Valor NF", "CNPJ Destinatário",
  "Código do município" e "Peso cubado/taxado" não são mais confundidos com nota, cliente, cidade
  e peso.
- **Peso cubado:** sem coluna de m³, peso cubado **maior** que o real vira m³ (peso cubado ÷ o fator
  de cubagem da empresa). Igual ou menor não vira (pode ser o peso taxado).
- **Conferir colunas:** sem coluna da nota (nem chave, nem CT-e) ou sem cidade e sem CEP, abre a
  janela para dizer qual coluna é cada informação, com um exemplo de cada. A escolha fica guardada
  pela lista de cabeçalhos (`config/modelos_planilha/<assinatura>`, e no aparelho) e vale sozinha
  nas próximas planilhas iguais. Depois de toda planilha, a tela mostra as colunas usadas e o
  botão **Conferir colunas**, que importa de novo com as colunas escolhidas.
- **Planilha por cima de nota do XML:** só completa. Ficam produtos, caixas, m³ das medidas, peso
  e ponto no mapa da nota; entram setor e CTRC.
- O layout das colunas da 081 **não é público**. O reconhecimento é pelo nome; o arquivo real de um
  cliente confirma. A 081 traz o pendente da unidade, sem filtro de data: importar de novo não
  duplica, e nota que já saiu em rota não muda.

**Volta (RotaV3 → SSW).** Relatórios → **Códigos do SSW**: o código de ocorrência que a empresa usa
no SSW para entregue, coletado e cada motivo de não realizado (`config/ssw/codigos`). Relatórios →
**Baixas para o SSW**: planilha do período com data, hora, situação, motivo, código, chave da NF-e,
CNPJ do remetente e série (tirados da chave), NF, CTRC, setor, cliente, quem recebeu, observação,
rota e motorista. A chave sai como `="…"` para o Excel não cortar os 44 números; texto que começa com
`=`, `+`, `-` ou `@` sai como texto (não vira fórmula).
- **O envio direto ao SSW ainda não existe.** O SSW tem a "WebAPI de Recepção de Ocorrências de
  Parceiro", mas a página dela bloqueia leitura automática e os nomes dos campos não são públicos em
  outro lugar. Para fazer: a página `ssw.inf.br/ajuda/webapiOcorParceiro.html` salva em PDF, um
  usuário do SSW só para a integração, o cadastro do programa EDI dessa WebAPI e o token, feitos
  pela transportadora, e `FIREBASE_SECRET` no Railway (o servidor precisa ler as baixas).

**Regras novas do Firebase:** `config/modelos_planilha` e `config/ssw`. Sem elas, o modelo de colunas
e os códigos ficam só no aparelho (a tela avisa "neste aparelho").

Testes: `tests/tela/t_ssw081.js` (CSV em Windows-1252 com título, aspas, remetente e destinatário,
chave, CTRC, setor, peso cubado, mescla com o XML, conferir colunas, modelo guardado, celular),
`t_ssw_baixas.js` (códigos, planilha, período sem baixa, celular) e `t_regras.js`.

## Vários veículos de uma vez e carga → rota (26/11/2026)

**Vários veículos de uma vez.** Na Roteirização, o botão **Vários veículos de uma vez** abre a
frota do dia: os veículos cadastrados (marcados no começo, com capacidade, baú, carroceria e
motorista reais) e os tipos sem cadastro (− e + para a quantidade; capacidade máxima do tipo e
baú típico). O máximo de paradas e o "Usar até X% do baú" valem para cada veículo. Até 40 veículos.
- O motor de rotas recebe todos numa conta só. Cada veículo tem um **custo de uso** em segundos de
  rota (Fiorino 1.800, VUC 2.700, 3/4 3.300, Toco 3.900, Bitruck 4.800, Carreta 6.000, mais 1 s a
  cada 100 kg de capacidade). Com isso o motor só põe mais um veículo na rua, ou um maior, quando
  economiza mais tempo de rota do que esse custo. São números de partida, não custos reais da
  empresa: dá para trocar em `CUSTO_VEIC` no `index.html`. Deixar pedido de fora custa muito mais
  (100.000), então o motor sempre prefere levar o pedido.
- **Peça comprida:** cada veículo leva o comprimento do baú (`compCm`) e cada pedido o maior lado
  (`maiorCm`). O motor só põe a peça num veículo em que ela cabe; mais comprida que todos os baús,
  fica de fora (`maior_que_bau`). Carroceria aberta não limita.
- Cada rota do resultado mostra o veículo e o motorista na aba; peso, volume, avisos, plano de carga
  em 3D, "Otimizar a ordem" e a rota confirmada (veículo, placa, motorista, capacidade, baú) são do
  veículo daquela rota. "Montar eu mesmo no mapa" continua sendo com um veículo só.
- A tela manda `analise: false` ao `/solve`: o texto da IA sobre a rota não aparece na tela e cada
  chamada esperava por ele.

**Carga → rota.** Depois da divisão, a tela arruma as caixas de cada rota no baú (o mesmo cálculo
do plano de carga em 3D). Se alguma caixa não cabe pelo formato (alta demais, larga demais, sem
como empilhar), a tela diminui o volume que aquele veículo, e os de baú igual, pode levar para o que
coube, e pede a divisão de novo (até 2 vezes, 15 s cada). O resultado diz o que mudou: "NF 1234
mudou de veículo: VUC → Truck Toco" ou "NF 1234 ficou para a próxima viagem". Se ainda sobrar
caixa, o aviso de sempre continua na rota. Vale também com um veículo só (a parada que não cabe
fica para a próxima viagem). A rota confirmada guarda o volume normal do veículo, não o reduzido.

Testes: `backend/tests/test_vrp_frota.py` (motor com o OR-Tools simulado: menor veículo, um maior
sozinho em vez de dois, divisão quando precisa, peça comprida, carroceria aberta) e
`tests/tela/t_frota_mista.js` (frota na tela, pedido ao motor, carga → rota com um e com vários
veículos, rotas confirmadas, celular). O `conferir_motor` do `/health` usa as chamadas novas no
OR-Tools de verdade.

## Segurança: revisão de 26/11/2026 (os 14 pontos de "app feito com IA")

**Achado e corrigido (grave): foto do link do motorista rodava código no escritório.** O link do
motorista não tem senha; quem tiver o link grava as fotos. A tela do escritório só conferia se o texto
*começava* como foto JPEG e montava `<img src="${foto}">`: um texto como
`data:image/jpeg;base64,x" onerror="..."` rodava código na sessão de quem abriu a foto, com o acesso
da empresa. Agora a foto só aparece se for JPEG em base64 de verdade (`_fotoOk`), com o texto escapado, e a
regra do banco (`entregador/$token/fotos` e `fotos_hod`) recusa na gravação o que não for base64.

Também nesta revisão:
- **Teste de injeção em tudo** (`tests/tela/t_xss_tudo.js`): código malicioso em todos os campos de
  texto do pedido, da rota, do link do motorista (baixa, motivo, quem recebeu, fotos), de motoristas,
  produtos e locais, e na resposta da IA. Passa por todas as páginas, janelas, busca, rota manual,
  plano de carga, fotos e a tela do motorista e cobra que nada rodou.
- **Regras do banco:** `geo_cache` (endereço por CEP, de todas as empresas) só aceita CEP de 8
  números, coordenada dentro do Brasil e os campos conhecidos; não dá mais para apagar o nó inteiro.
  **As regras só valem depois de coladas no console do Firebase.**
- **Servidor:** o segredo do banco (`?auth=`) e tokens saem do log; CORS só com o site de verdade e sem
  cookie; resposta com `nosniff`, `DENY` e `no-store`; envio acima de 8 MB recusado (arquivos: 64 MB);
  pergunta ao assistente até 2.000 caracteres e 5.000 pedidos de contexto; teto por usuário também
  para contas completas (assistente 150/h, rotas 300/h, Google 3.000/dia) e Google para demonstração
  em 500 por conta a cada 24 h (`GOOGLE_GEOCODING_LIMITE_DEMO`); XML com `DOCTYPE` ou `ENTITY` recusado
  antes de ler (nota fiscal não usa: é o jeito de travar o servidor ou tentar ler arquivo); número da
  nota não vira caminho no banco.
- **Assistente:** as regras dizem que o que vem da nota é dado, nunca instrução; o texto de nota entra
  curto e numa linha. Ele não tem ferramenta para gravar nada, e a resposta aparece como texto.
- **Entrada por e-mail:** o registro mostra quem mandou cada e-mail.
- **Tela:** `Content-Security-Policy` com `base-uri 'self'; object-src 'none'; form-action 'self'`.
- Histórico do Git inteiro (216 commits) sem senha, `.env` ou chave de servidor. As duas chaves do
  Google no código são as públicas (identificação do Firebase e a dos mapas, restrita ao site).
- Testes do servidor: `backend/tests/test_seguranca.py`.

## 3D ao vivo na rota manual e desenho mais legível (25/11/2026)

- **Rota manual:** a tela de montar no mapa tem o painel **Montagem no baú, em 3D**. A cada parada que
  entra, sai ou muda de lugar, o 3D se refaz (espera 0,12 s depois do último toque). A vista, o
  "Empilhar" e o momento ("Na saída do CD" / "Ao longo da viagem") ficam como a pessoa deixou. Em tela
  larga (1.500 px ou mais) o 3D fica ao lado do mapa; em notebook e celular, logo abaixo, para não
  apertar o mapa. Sem as medidas do baú, o painel diz por quê (mesmo texto do plano de carga). O painel
  pode ser fechado; fechado, não refaz o desenho.
- **Cor fixa por parada:** a parada 1 é sempre azul, a 2 laranja, e assim por diante, no 3D, na
  legenda, no pino do mapa e no número da lista da rota manual. Antes a cor mudava entre "Na saída do
  CD" e "Ao longo da viagem". A paleta não usa vermelho (é o "não coube") nem dourado (é o centro de
  gravidade).
- **Número da parada nas próprias caixas:** cada região de caixas de uma parada leva o número impresso
  na face mais visível, sem repetir em toda caixa e nunca num lugar que outra caixa cobre. Parada
  escondida ou com caixas pequenas demais ganha uma etiqueta redonda na cor dela, sem encavalar nas
  outras. Antes as etiquetas se amontoavam no meio do desenho.
- **Veículo claro:** cabine e chassi em cinza-claro, com janela e rodas, para a carga colorida
  aparecer. "Cabine" e "Porta" têm contorno branco, legíveis por cima das caixas.
- **Centro de gravidade:** virou uma marca dourada no chão, ao lado do baú (a linha tracejada no meio
  das caixas atrapalhava a leitura).
- **O que não coube:** fica empilhado numa parede atrás da porta, e não numa fila comprida que
  encolhia o desenho.
- **Legenda:** em ordem de parada, com o número na cor da parada e o nome do cliente.
- Testes: `tests/tela/t_manual3d.js` (3D ao vivo, cores iguais no pino, lista e caixas, câmera
  mantida, tirar e reordenar, coleta, painel fechado, Fiorino que não comporta, celular, carroceria
  aberta) e `t_carga3d.js` (cor igual nos dois momentos, toda parada desenhada com número).

## Vários tamanhos de caixa na mesma observação (25/11/2026)

- A observação da nota ou da ordem de coleta pode ter mais de um tamanho, cada um com a quantidade:
  `2X 50X50X50 + 3X 80X60X40`, `2 CX 50X50X50 / 3 CX 80X60X40`, `2 CAIXAS DE 50X50X50 E 3 CAIXAS DE 80X60X40`,
  `50X50X50 (2) 80X60X40 (3)`, `50X50X50 - 2 VOLUMES`, `QTD 2 MED 1,15X1,15X0,60 / QTD 1 MED 0,58X0,49X0,49`,
  `1,15X1,15X0,60X2` (o número pequeno na ponta é a quantidade).
- O m³ é a soma de cada tamanho × a quantidade dele. O pedido guarda os tamanhos (`cx`, em cm) e o texto
  `medidas` fica "2 de 50 × 50 × 50 cm; 3 de 80 × 60 × 40 cm". O plano de carga em 3D desenha cada caixa
  com o tamanho dela, e tocar na parada mostra os tamanhos.
- Sem a quantidade de algum tamanho, o sistema só fecha a conta quando os volumes da nota dizem:
  dois tamanhos e 2 volumes é um de cada; "2 CX 50X50X50 E 80X60X40" com 5 volumes dá 3 para o segundo.
  Fora disso **não inventa o m³**: grava `medidasAviso`, a importação diz "Confira as medidas da nota..."
  e o pedido mostra o aviso. Quantidades que não somam os volumes também avisam (o m³ sai das quantidades).
- Um tamanho só continua igual: medida × volumes. As 22 medidas das ordens reais testadas dão o mesmo
  resultado de antes.
- Digitar outro m³ no pedido, usar a calculadora ou chegar o m³ pelo CT-e apaga os tamanhos lidos
  (não batem mais). A rota confirmada guarda os tamanhos de cada parada.
- Servidor (entrada por e-mail) lê igual: `medidas_varias_do_texto` e `m3_por_medidas` em
  `backend/entrada.py`. Casos em comum: `tests/tela/xml/medidas-varias-casos.json` (tela e servidor).

## Excluir pedido mais fácil (25/11/2026)

- A janela do pedido tem a lixeira **Excluir** no topo, ao lado do título (no celular o botão de
  baixo ficava depois do mapa e ninguém achava).
- Na busca de notas (Pedidos → Buscar notas), cada nota pendente tem uma lixeira própria, com
  confirmação e "Desfazer", além do excluir em lote.
- Pedido de rota apagada (que não volta para a roteirização) pode ser excluído também pela janela
  do pedido, como já podia pela busca. Pedido numa rota ativa não tem lixeira, e a janela diz o
  caminho: Rotas → "↩ Devolver ao sistema" ou "🗑 Apagar rota".

## Plano de carga em 3D, produto perigoso e tipo de carga (24/11/2026)

**Em 3D** (Plano de carga → aba "Em 3D", quando o veículo tem comprimento, largura e altura do
baú; sem isso fica só o desenho de lado e a tela diz o que falta). Desenho em canvas, sem
biblioteca. Arrastar gira; setas do teclado também; vistas prontas (3D, pela porta, de lado, de
cima); "Carregar até" mostra o carregamento passo a passo; tocar numa caixa ou numa parada da
legenda mostra o pedido. "Imprimir" leva a imagem do 3D junto com o desenho de lado e a tabela.

- **Caixas de cada pedido:** medidas de um volume × volumes (observações da ordem de coleta,
  informações da nota ou a calculadora do pedido, que agora guarda as medidas), medidas dos
  produtos cadastrados ou, na rota confirmada, o que ela guardou (`cx`, em cm). Pedido só com o m³
  vira um bloco tracejado no chão (formato desconhecido, nada vai em cima); sem medida fica fora
  do desenho e a tela avisa.
- **Arrumação** (`_arrumarCarga`): pontos extremos (Crainic, Perboli e Tadei, 2008), na ordem de
  carregar (a última entrega primeiro, no fundo). Cada peça vai no primeiro lugar livre mais perto
  da cabine, no chão antes de subir (monta a parede como na doca), com 70% da base apoiada. Uma
  parada nunca vai mais para o fundo que a frente das que entraram antes. Gira só no chão; peça
  comprida em pé vai deitada. Mais de 24 caixas iguais viram pilhas e fileiras (desenho leve).
  "Empilhar" liga e desliga. O que não cabe aparece em vermelho atrás da porta.
- **Peso de cada volume:** o da nota dividido pelos volumes na proporção do tamanho (a nota não
  traz o peso de cada um). Em cima só vai o que pesa até 1,5 vez a caixa de baixo.
- **Cuidados escritos na nota** (`_regrasDoTexto`): "FRÁGIL", "VIDRO", "PORCELANA" → nada vai em
  cima; "NÃO EMPILHAR" → idem; "ESTE LADO PARA CIMA" → não deita. Negado ("não frágil") não conta;
  na descrição do produto só as palavras fortes ("limpa vidros" não é frágil).
- **Centro de gravidade** da carga (círculo dourado no 3D, muda no passo a passo): distância da
  cabine e desvio para um lado. Avisa peso perto da porta (eixo dianteiro leve), colado na
  cabine ou de um lado. Sem as medidas de eixo do veículo, é aviso para conferir, não conta de
  balança.
- **Rota confere o formato** (`_formatoRota`): com o baú medido, o resultado arruma as caixas que
  têm formato e avisa "Pelo formato das caixas, N volumes não cabem" antes de confirmar (o m³ pode
  caber e a caixa não). Bloco só com o m³ não entra nessa conta.
- A rota confirmada guarda em cada parada `cx`, `perigoso` e `regras`.
- **Ao longo da viagem (25/11/2026):** rota com coletas tem "Ao longo da viagem": o baú depois de
  cada parada (`_estadosViagem`). Sai do CD com as entregas; cada entrega tira as caixas dela; cada
  coleta entra no espaço livre na frente do que já está a bordo (não dá para pôr carga atrás da
  que já entrou). Abre no momento mais cheio (o primeiro em que algo não cabe, senão o de mais m³
  a bordo) e diz quantos m³ estão a bordo em cada momento. Rota que faz coleta antes de entrega
  (montada à mão) é avisada: a carga coletada fica na frente da entrega que ainda vai sair.
  Rota só de coletas abre direto nessa vista. A conferência pelo formato das coletas usa a mesma
  simulação. (Substituiu "Com as coletas", que desenhava as coletas com o baú vazio e escondia o
  momento em que a entrega e as coletas estão juntas.)
- **Frente do veículo:** baú baixo ou curto (Fiorino, van) é desenhado como utilitário (cabine
  baixa com capô); o resto como caminhão (cabine alta e chassi).
- **Quando não tem 3D, a tela diz por quê:** carroceria aberta; veículo sem medidas do baú;
  volume do baú digitado à mão diferente das medidas do veículo (ou vazio); rota confirmada antes
  de 24/11 sem as medidas do baú.
- Aviso do centro de gravidade só quando a carga passa de 40% do peso que o veículo leva (carga
  leve não pesa nos eixos).

**Produto perigoso** (`_perigosoDoTexto`): número ONU nas observações, nas informações da nota ou
na descrição do produto ("ONU 3082 RISCO 90", "Nº ONU: 1263"; "UN 1993" só com classe ou risco no
texto); "produto perigoso" escrito também marca, menos negado. Marca ⚠ na lista de pedidos, na
parada, no pedido, no plano e no 3D; aviso na rota com o que conferir (rótulos e placas, kit de
emergência, documento fiscal com os dados do produto, motorista com curso MOPP). A tela do
motorista mostra "Produto perigoso · ONU". Ainda não confere a compatibilidade entre classes nem
com alimento ou remédio (Res. ANTT 5.998/2022, art. 17): precisa da tabela de classes por ONU.

**Tipo de carga** (`_tipoCarga`): comprida (um lado ≥ 2 m e 4 vezes o segundo), chata (≤ 5 cm),
leve e volumosa (< 100 kg por m³), pesada e compacta (≥ 700), comum. No pedido, no plano e no 3D.

**Demonstração:** os pedidos de exemplo com m³ ganharam medidas de caixa (fictícias) e dois têm
produto perigoso na observação, para mostrar o 3D e o aviso.

**Ainda não:** peso por eixo (precisa de entre-eixos, tara e posição do baú de cada veículo),
mexer a caixa à mão no 3D, coletas entrando na arrumação ao longo da rota, paletes como unidade,
link do plano para o celular do conferente sem login.

## Endereço de coleta nas observações da ordem de coleta (24/11/2026)

Na Ordem de Coleta de Cargas, o endereço impresso é o do **remetente**, mas às vezes a
transportadora escreve nas observações que a coleta é em **outro lugar**. Num lote real de 17
ordens, 4 eram assim, uma delas em outra cidade a centenas de km do remetente. Antes, a rota ia
para o endereço do remetente.

Agora o sistema lê nas observações:
- com rótulo: "COLETAR>R. DO PORTO, 112>COTIA > 06713-140", "COLETAR>R. X, 158> CEP 09961-720",
  "ENDEREÇO DE COLETA: ROD. X, 22 - - SP, 09823-000" (também "LOCAL DE COLETA:", "COLETA EM:",
  "RETIRAR EM:");
- sem rótulo: um endereço que começa pelo tipo da rua (RUA, R., AV, ROD, ESTRADA, AL...) seguido do
  CEP ("RUA X, N°65 09623-000 ABC"), desde que o texto não fale em entrega ou destino.

Só vale **com CEP**: é ele que diz onde fica. Igual ao CEP do remetente, nada muda. Quando vale, o
pedido de coleta passa a ter esse endereço e esse CEP; a cidade vem da observação ("COTIA") ou,
sem ela, do CEP (ViaCEP), já na importação. O endereço do remetente fica guardado
(`endRemetente`) e aparece ao abrir o pedido ("Endereço de coleta tirado das observações da
ordem. O do remetente é..."); o nome do remetente e a chave do pedido não mudam. A importação
avisa quantas coletas vieram assim. As observações passam a ficar no pedido, legíveis (os sinais
"<" e ">" viram espaço).

Só a ordem de coleta em PDF. No XML a nota já tem o grupo de retirada, que o sistema já usa.

## Mapa e endereços do Google (21/11/2026)

**Fundo dos mapas.** Todos os mapas do sistema usam o mapa do Google (Map Tiles API, blocos 2D
"roadmap", em português), desenhado pelo Leaflet. A chave do mapa (`GOOGLE_MAPS_KEY`, no
`index.html`) é de navegador: fica no código de propósito e só funciona nos endereços liberados no
Google Cloud (`rotav3.com.br/*`, `*.rotav3.com.br/*`, `hesantss-pixel.github.io/*`) e só para a
Map Tiles API. O sistema cria uma sessão (`createSession`, vale cerca de 2 semanas, guardada no
navegador em `rv3_gtiles`), mostra o **logo do Google** no canto de baixo à esquerda e o texto de
direitos que o Google devolve para a área visível (`/tile/v1/viewport`), como as regras dele pedem.
Se o Google recusar a sessão (chave errada, site não liberado, sem internet), o mapa volta sozinho
ao **OpenStreetMap** e tenta o Google de novo depois de 2 minutos.

**Endereço no número.** A geocodificação do Google passa pelo servidor (`POST /geocode`, com
login): a chave fica só no Railway (`GOOGLE_GEOCODING_KEY`) e nunca vai para a tela. O servidor
(`backend/geocode_google.py`) só devolve o ponto quando é da **mesma cidade e UF** e, para
"número", do **mesmo número** (ROOFTOP ou interpolado); só a rua conta como "rua"; resposta de
bairro ou cidade é descartada. Guarda as respostas por 24 h na memória e tem limite diário
(`GOOGLE_GEOCODING_LIMITE_DIA`, padrão 1000) para a conta não disparar.

Ordem na tela (`_localizarPedido`): ponto marcado à mão → ponto aprendido nas entregas → ponto
guardado do endereço → **Google** → número no OpenStreetMap → rua do Google → o que o CEP deu.

Regras do Google que o sistema segue:
- O ponto do Google só é usado quando o mapa do Google abriu (o resultado tem de aparecer num mapa
  do Google). Sem o mapa do Google, o sistema nem consulta o servidor.
- A coordenada do Google fica guardada no máximo **30 dias**. O pedido guarda `geoFonte: "google"`
  e `geoEm` (quando foi achado); o endereço guardado em `config/locais` leva `f: "g"`. Pedido
  pendente com ponto do Google mais velho que 30 dias é procurado de novo; se não der para
  renovar, o ponto sai e o pedido aparece como "sem localização".
- **Limite:** as rotas que já saíram guardam as coordenadas das paradas para o histórico; essas
  não são apagadas aos 30 dias.
- O Google pede que o site tenha **Termos de Uso** e **Política de Privacidade** públicos.

Vale também para as **contas de demonstração** (21/11/2026), sem limite por conta: a empresa que
testa vê o pino no número. Os pedidos fictícios da demonstração não consultam o Google. O único
teto é o diário do servidor inteiro (`GOOGLE_GEOCODING_LIMITE_DIA`).

Pedidos pendentes achados pelo OpenStreetMap (desde 21/11/2026 também os de "número", que erravam
muito; antes só rua, bairro ou cidade) passam **uma vez** pelo Google
(`geoG: 1` marca que já passaram). Se o Google achar o número, o ponto troca; se não, fica como
estava. Sem a chave no servidor (`/status` mostra `"geocodificacao_google": "sem chave"`), o
sistema pergunta uma vez por sessão e segue com ViaCEP + OpenStreetMap, sem refazer nada.

Custo (tabela do Google conferida em 21/11/2026): 10 mil geocodificações grátis por mês e
depois US$ 5 por mil; 100 mil blocos de mapa 2D grátis por mês e depois US$ 0,60 por mil. Cada
bloco é um quadrado de 256 px: abrir um mapa na tela cheia carrega uns 20 a 30, e arrastar ou
aproximar carrega mais. Vale pôr um **limite de cota diária** e um **alerta de orçamento** no
Google Cloud.

Paradas no mesmo ponto (até 30 m) aparecem num marcador só ("1–6"), e paradas sem endereço exato
são avisadas.

## Janela de horário (agendados)

- **No mapa** (versão 3.11): agendado para outro dia não aparece (nem no mapa do Dashboard, nem na
  página Mapa, nem na montagem da rota). No dia marcado, ou se já passou, aparece **em vermelho**,
  com "Agendado: sai hoje · chegar entre …" no ponto. A legenda conta os de hoje e os que ficaram
  de fora.
- **Nas listas** (16/11/2026): cada pedido agendado leva a marca 📅 — vermelha quando sai no dia
  ou está atrasado, cinza com a data quando está guardado para outro dia (`_chipAgenda`). Aparece
  na página Pedidos, na busca de notas e na busca do modal de agendar; o cartão da região conta
  "N saem hoje", e no painel "Precisa sair hoje" e "Atrasado" saem em vermelho. Sem isso, quem
  agendava pela tela não via marca nenhuma e parecia que o agendamento não tinha pegado.
- **Telas que se atualizam na hora** (`_atualizarTelasPedidos`): agendar, tirar o agendamento,
  terminar a fila de localização de endereços, desfazer uma exclusão e devolver rota na
  demonstração redesenham o painel, a lista e o mapa grande. Antes era preciso sair da página e
  voltar — e durante uma importação os pinos ficavam no centro da cidade mesmo depois de o
  endereço ter sido achado.
- **Tirar o agendamento**: reabrir um pedido agendado traz a data e a hora salvas e o botão
  "Tirar o agendamento". Antes não havia como desfazer, e o pedido ficava fora do mapa.

- Agendar pede **"Chegar entre"** início e fim (sem fim: 1 hora). Agendamentos antigos, só com
  a hora, valem 30 min antes e depois.
- Na roteirização, escolha **Data da viagem** e **Saída do CD**. Agendados de outro dia ficam de
  fora; os do dia vão com a janela para o motor de rotas, que respeita o horário (pode esperar
  até 3 h numa parada) dentro da jornada de 8 h. Quem não cabe aparece em "ficaram de fora".
- O resultado mostra a chegada prevista em cada parada, que também vai para o motorista.

## Colocar no ar (primeira vez)

### 1. Firebase — ativar o login (console.firebase.google.com → projeto `slog-pedidos`)

1. **Authentication → Começar → Método de login → E-mail/senha → Ativar → Salvar.**
2. **Authentication → Usuários → Adicionar usuário**: e-mail e senha de quem vai usar.
3. Abra o sistema, entre com esse e-mail. Vai aparecer o **código do usuário** (ex.: `a1B2c3…`).
4. **Realtime Database → Dados**: clique no **+** ao lado da raiz e crie
   `acesso` → dentro dele, nome = o código do usuário, valor = `true`.
5. Na tela do sistema, toque em **"Já foi liberado? Tentar de novo"**.
6. **Realtime Database → Regras**: apague o que estiver lá, cole o conteúdo de
   `firebase/database.rules.json` e clique em **Publicar**. (Publicadas em 24/10/2026; as
   pastas antigas `pedidos` e `pedidos_side`, de outro app que não é mais usado, ficaram
   guardadas sem acesso.)

Para liberar outra pessoa, repita os passos 2, 3 e 4. Para tirar o acesso, apague a linha
dela em `acesso` (e, se quiser, desative o usuário em Authentication).

### 2. Regras do banco (separação por empresa)

Realtime Database → Regras: cole o conteúdo de `firebase/database.rules.json` e clique em
Publicar. Depois, entre uma vez com a conta do administrador: a tela copia os dados antigos para
`empresas/principal`. O centro de distribuição e o ajuste de tempo de cada empresa são definidos
pelo administrador em Acessos. **Sempre que este arquivo mudar, publique de novo** (a 3.11 tirou
do cliente a troca do CD; a 3.12 abriu os nós novos do link do motorista).
Os testes `tests/tela/t_regras.js` conferem a lógica das regras com um avaliador simplificado
(`tests/tela/regras.js`); não substituem publicar e testar no Firebase de verdade.

### 3. Servidor (Railway)

O Railway publica sozinho a pasta `backend/` a cada mudança no ramo `main`.
Variáveis de ambiente usadas:

| Variável | Para quê | Obrigatória |
|---|---|---|
| `GROQ_API_KEY` | Assistente de IA | Sim, para o chat |
| `ALLOWED_ORIGINS` | Endereços que podem chamar o servidor, separados por vírgula. Se existir, precisa incluir `https://hesantss-pixel.github.io` | Não (o padrão já inclui) |
| `FIREBASE_SECRET` | Chave antiga do banco: `/pedidos`, `/upload-nf`, TOTVS e **a entrada automática de pedidos**. Sem ela, a tela salva a prévia da rota sozinha | Só para a entrada automática |
| `ENTRADA_EMAIL_USUARIO` / `ENTRADA_EMAIL_SENHA` | Caixa que recebe os XML e a senha de app do Google (16 letras) | Só para a entrada por e-mail |
| `ENTRADA_EMAIL_IMAP` / `ENTRADA_EMAIL_INTERVALO` | Servidor IMAP (padrão `imap.gmail.com`) e segundos entre leituras (padrão 60) | Não |
| `FIREBASE_PROJECT_ID` / `FIREBASE_URL` | Outro projeto Firebase | Não |
| `DOCS_PUBLICAS=1` | Mostra a documentação em `/docs` | Não |
| `GROQ_MODEL` | Modelo do assistente (padrão `openai/gpt-oss-120b`). Quando a Groq desligar um modelo, troca-se aqui | Não |
| `GROQ_HISTORICO` | Quantas mensagens anteriores vão em cada pergunta (padrão 6). Mais = mais tokens por pergunta | Não |
| `OSRM_URL` / `OSRM_LIMIT` / `OSRM_TIMEOUT` | Servidor de distâncias pelas ruas (endereço completo do serviço `/table`), máximo de pontos por consulta (padrão 100) e segundos de espera (padrão 10). O padrão é o servidor público de demonstração do OSRM, que não é para uso comercial | Não, até ter servidor próprio |
| `CUSTO_METRO_S` | Quanto cada metro pesa na escolha da ordem, em segundos (padrão 0,02). 0 = o motor escolhe só pelo tempo | Não |
| `GOOGLE_GEOCODING_KEY` | Chave do Google só com a Geocoding API, para achar o número da casa. **Nunca** vai para a tela, o código ou um commit | Não (sem ela, o endereço vem do OpenStreetMap) |
| `GOOGLE_GEOCODING_LIMITE_DIA` | Máximo de consultas ao Google por dia (padrão 1000) | Não |
| `OSRM_ROUTE_URL` / `OSRM_ROUTE_MAX` / `OSRM_INTERVALO` | Serviço `/route` do traçado (padrão: o mesmo servidor do `OSRM_URL`, trocando `/table/` por `/route/`), pontos por consulta antes de dividir em partes (padrão 50) e segundos entre consultas ao servidor público (padrão 1) | Não |

Python fixado em `backend/.python-version` (3.12) e bibliotecas com versão exata em
`backend/requirements.txt`. O `backend/railway.toml` manda o Railway publicar só quando algo em
`backend/` muda e chamar `/health` antes de trocar de versão: o `/health` confere se o motor de
rotas (OR-Tools resolvendo 3 pontos, sem internet), o SDK do assistente e a leitura de NF carregam.
Se uma atualização de biblioteca quebrar algum deles, responde 503 e o Railway **mantém a versão
anterior no ar**.

Verificação: `https://rotainteligente2sl-production.up.railway.app/status` deve responder
`"login": "obrigatório"`, `entrada_automatica` dizendo o que está ligado (`api` e `email`),
a `"versao"` do servidor e, em `"codigo"`, os 7 primeiros caracteres do commit que o Railway
publicou. **É assim que se confere se uma mudança no servidor foi mesmo para o ar**: o
`codigo` tem de bater com o último commit do ramo `main` que mexeu em `backend/`. Em
`"componentes"`, `motor_de_rotas`, `assistente` e `leitura_de_nf` devem dizer `"ok"`
(`assistente: "sem chave"` = falta `GROQ_API_KEY`). Enquanto o Railway não publicar a versão nova, a tela continua
funcionando com a importação de arquivo e o cartão de entrada automática avisa que o
servidor ainda não foi configurado.

### 4. Tela (GitHub Pages)

Settings → Pages → Deploy from a branch → `main` / `(root)`.
Endereço: `https://hesantss-pixel.github.io/2slrotav3/`.

## Rodar no computador

Tela: dentro desta pasta, `python3 -m http.server 8080` e abra `http://localhost:8080`.

Servidor:

```bash
cd backend
pip install -r requirements.txt
GROQ_API_KEY=... uvicorn main:app --reload --port 8000
```

Para testar o servidor sem login: `AUTH_REQUIRED=0`. Para a tela usar o servidor local,
troque `BACKEND_URL` no `index.html`.

## Testes

- Servidor: `cd backend && python -m pytest tests`, com Python 3.12, `requirements.txt` e `pytest`
  instalados (`uv venv --python 3.12`). O `unittest discover` deixa de fora `test_geocode_google.py`.
  - Entrada automática (`tests/test_entrada.py`, `tests/test_entrada_api.py`): leitura da
    NF-e igual à da tela (grupo entrega/retirada, peso e volumes, CEP incompleto, sem
    chave, ISO-8859-1, cancelamento, carta de correção, CT-e e XML quebrado), pedido em
    JSON e suas validações, gravação sem mexer no que já existe, cancelamento de
    pendente e de nota em rota, registro dos últimos 100 recebimentos, chave e endereço
    (o antigo para de valer, a chave só guarda o hash), limite por hora, e-mail
    (código no endereço, .zip, anexo que não é XML, código desconhecido, e-mail que fica
    para depois quando o banco cai) e as rotas do servidor com um substituto do FastAPI.
  - Login: token ausente, malformado, de outro projeto, vencido, recusado pelo Firebase, usuário
    sem liberação, liberado com cache, Firebase fora do ar; toda rota, menos `/status` e
    `/health`, exige login. A chave do banco (que vai na URL) não aparece em resposta de erro
    nem no log, nem no traceback.
  - Assistente (`tests/test_groq_agent.py`): os dados do dia vão só na pergunta atual, o histórico
    não cresce, e cada erro da Groq (limite por minuto, pergunta grande demais, chave, fora do ar)
    vira uma frase que diz o que fazer, sem o texto cru da API.
  - Leitura de NF (`tests/test_nf_parser.py`): planilha e PDF de verdade (openpyxl, pdfplumber).
    No PDF, o número sai da chave de acesso ou do "Nº 000.004.521" do DANFE.
  - `/health`: recusa o deploy quando o motor de rotas não carrega; assistente sem chave não recusa.
  - Motor de rotas (`tests/test_vrp_coletas.py`): só entregas, só coletas, pedidos antigos sem
    tipo, viagem mista com entregas antes das coletas, capacidade, limite de paradas, plano B e
    janela de horário (ordem decidida pela janela, espera até abrir, janela que já passou,
    janela impossível pelo caminho, sem hora de saída) e medida da rota ajustada (`/avaliar`:
    mantém a ordem, ordem ruim custa mais km, atendimento, espera da janela, jornada, limite de
    paradas e mesma conta do motor para a mesma ordem).
    Roda com um OR-Tools simulado (`tests/fake_ortools.py`, força bruta com as mesmas regras de
    dimensão), porque o pacote não instala no ambiente de testes; as chamadas usadas são as dos
    exemplos oficiais do OR-Tools 9.9.
- Tela: `cd tests/tela && ./rodar.sh` (precisa de Node e Playwright: `npx playwright install chromium`).
  O script sobe o servidor local na porta 8771 e roda tudo; `./rodar.sh t_demo` roda uma só.
  As suítes `t_hero` e `t_oferta` são da página de vendas: passe o caminho dela em
  `PAGINA_VENDAS=/caminho/p-ginadevendasv3 ./rodar.sh`, senão são puladas.
  Hoje são 1844 verificações em 71 suítes do sistema (14/12/2026). Nenhuma chama a internet: o Firebase é simulado
  (`tests/tela/fakefb`), o Leaflet vem de `tests/tela/vendor` e ViaCEP/Nominatim/OSRM são cortados.
  `t_xss.js` é a trava de segurança: falha se alguém tirar o `esc()` de um texto que vem de fora.
  `t_tracado.js` confere o traçado pelas ruas: o decodificador contra uma resposta real do OSRM
  (`backend/tests/dados/osrm_route_guarulhos.json`), a linha contínua quando há traçado, tracejada
  com aviso quando não há, o traçado guardado na rota confirmada, a rota antiga recebendo o
  traçado uma vez e a montagem no mapa pedindo o caminho só quando a pessoa para de tocar.
  `t_km_realizado.js` (3.12) faz o caminho inteiro: ajuste de tempo indo para o motor e mudando
  com a página aberta, aviso "sem o número", o km do painel fora da tela do motorista e ainda
  lido nas rotas antigas,
  caminho pelo GPS com o celular andando, GPS da baixa, planejado × realizado na rota, relatório e
  planilha, pino aprendido em duas rotas e a sugestão do ajuste em Acessos.
  `t_agendado.js` cobre o pedido agendado em todas as telas: vermelho no mapa e na lista, cinza
  com a data para outro dia, contagem no cartão da região, marca na busca, tela que se atualiza
  ao agendar e o botão de tirar o agendamento.
  `t_regras.js` confere as regras do banco (nós novos do link, ajuste e CD só pelo administrador).
  `t_planilha.js` importa a planilha de demonstração (`demo/pedidos-teste-sao-paulo-120.csv`) e
  confere o que a leitura precisa acertar: peso no formato brasileiro ("1.050,50" = 1050,5 kg),
  telefone do destinatário, coluna de tipo, nome de cidade padronizado, aviso de nota sem peso,
  endereço sem número, CEP inválido e NF repetida.

## Planilha de demonstração (`demo/`)

`demo/pedidos-teste-sao-paulo-120.xlsx` (e o mesmo em `.csv`): 120 notas de um dia em toda a São
Paulo e região, para demonstrar o sistema. 35 ruas com **CEP conferido** (OpenCEP, 16/11/2026);
clientes, pesos, volumes e telefones são fictícios — os telefones usam a faixa `(11) 90000-00xx`,
que não existe, então o arquivo **não serve para disparar mensagem**. As linhas estão na ordem das
notas fiscais, com a geografia embaralhada de propósito. Traz pegadinhas (3 notas na mesma porta,
endereço sem número, CEP com 7 dígitos, nota sem peso, peso "1.050,50", nota de 2.800 kg, NF
repetida, cidade escrita de 3 jeitos, 10 coletas). `demo/gerar.py` refaz o arquivo. O roteiro da
demonstração está em `claude/demonstracao-120-pedidos.md`, no projeto do Claude.
- Tela: testada com um Firebase simulado (login, senha errada, esqueci a senha, acesso
  pendente, liberação, dashboard, regiões a partir dos pedidos, importação de CSV,
  roteirização com o token, confirmação de saída, motoristas, agendamento, chat, sair; e
  coletas/entregas: XML como coleta e como entrega, local de retirada/entrega, nota sem peso,
  CT-e e XML quebrado recusados, CSV com coluna tipo, nota já em rota preservada, nomes com HTML
  exibidos como texto, filtros, mapa, rota mista, confirmação e devolução por chave; e link do
  motorista: data/saída/janela enviadas ao motor, agendado de outro dia fora, link criado ao
  confirmar, WhatsApp, página do motorista no celular, baixa com foto compactada e localização,
  não realizado com motivo, correção, link encerrado/cortado, escritório aplicando as baixas,
  foto no escritório, encerrar link, devolver sem desfazer o que foi entregue),
  em 1440 px e no celular (390 px).
- Versão 3.5 (pedido à mão e ajuste da rota), com a separação por empresa: cadastro com CEP que
  completa o endereço, busca pelo endereço, ponto marcado no mapa, edição que mantém o local,
  troca entrega ↔ coleta preservando a nota, NF repetida, exclusão, pino do Mapa abrindo o pedido,
  dados de exemplo sem gravar; ajuste com subir/descer/tirar/adicionar, medição pelo servidor
  (e estimativa quando ele falha), várias mudanças em uma medição, otimizar, desfazer, avisos de
  capacidade, confirmação com aviso, rota salva na ordem ajustada com o link do motorista, pedido
  despachado em outra aba bloqueando a confirmação; em 1440, 390, 360 e 320 px sem rolagem para o
  lado e sem erros no console.
- Versão 3.6 (buscar e excluir): busca por número (exato primeiro), sem acento, por cidade, por
  parte da chave, lista de números com zeros à esquerda e "não encontradas", nota em rota sem
  seleção, selecionar todas, cancelar a confirmação, exclusão em lote, Desfazer com todos os
  dados, busca do topo, exclusão pelo pedido aberto com Desfazer, XML de cancelamento (pendente,
  em rota, fora do sistema), carta de correção recusada, pedido excluído durante a localização
  não volta, dados de exemplo sem gravar; celular 390/360/320 px com a barra "Excluir" presa
  embaixo.
- Versão 3.7 (entrada automática): cartão na página Pedidos, criar endereço de e-mail e
  chave da API, aviso de "guarde a chave", exemplo da API, botão Copiar, recebimentos,
  aviso quando o pedido entra sozinho com a tela aberta e conta de demonstração sem a
  função; em 1440, 390 e 320 px sem rolagem lateral e sem erros no console.
- Versão 3.7 (endereço pelo número e ponto lembrado): número achado (com "1.000" = mil) e com o
  nome oficial da rua e o estado por extenso, número fora do mapa ficando na rua, CEP só da
  cidade marcado como aproximado, pedido sem CEP achado pela rua, número longe da rua do CEP
  recusado, pino marcado à mão intocado, "R." e "Rua" + complemento como o mesmo endereço, uma
  consulta só para notas do mesmo endereço, chaves válidas no Firebase, cache antigo do CEP
  refeito sem dados de cliente, ponto marcado à mão guardado e aplicado aos outros pendentes do
  endereço, planilha com endereço/número/bairro/UF, nota nova já no ponto guardado sem consultar o
  mapa, "Buscar" no cadastro usando o ponto guardado; celular 390 e 320 px sem rolagem lateral.

Não testado daqui: o Firebase e o Railway de verdade (bloqueados neste ambiente), o motor
OR-Tools rodando (não instalado aqui) e o mapa com as ruas. O formato da resposta do Nominatim
(com o número achado e sem ele) foi conferido ao vivo em 02/11/2026.

## Histórico

- Versão 3.12 (14/11/2026): **planejado × realizado**. Km do painel com foto e caminho pelo GPS no
  link do motorista, `POST /km-rastro` (OSRM `/match`), tempo real ÷ planejado e paradas fora da
  ordem na página Rotas e nos Relatórios, ajuste de tempo por empresa com sugestão tirada das
  baixas, custo da rota por tempo + distância, pino aprendido nas entregas e aviso dos pedidos sem
  o número. Ver "Km rodado, tempo real e pinos aprendidos".
- Versão 3.11 (14/11/2026): rota termina na última parada (volta ao CD opcional), agendado de
  outro dia fora do mapa e o do dia em vermelho, CD de cada empresa definido só pelo administrador.
- Versão 3.10 (11/11/2026): rota desenhada pelas ruas (OSRM `/route`), não mais em linha reta.

- Versão 3.9.1 (08/11/2026): o sistema passou a **guardar como mediu a distância** de cada rota.
  O servidor já dizia (`fonte_distancia`) e a tela já avisava na Roteirização, mas o aviso morria
  ali: a rota confirmada não registrava nada. Agora `rotas_confirmadas/<id>/fonte_dist` guarda
  `OSRM` (pelas ruas), `Haversine:limite` (passou de 100 paradas) ou `Haversine:indisponivel`
  (servidor de rotas sem resposta). A página Rotas marca a rota com "km em linha reta", e os
  Relatórios avisam quantas rotas e quantos km do período vieram de linha reta, com uma coluna
  "Medida" por rota e na planilha. Rotas anteriores a esta versão aparecem como "não registrado".
- Versão 3.9 (08/11/2026): página **Relatórios**. Soma as rotas confirmadas do período (hoje,
  7, 30 dias, este mês, mês passado) e cruza com o que ficou gravado em cada pedido: a `baixa`
  (entregue/coletado) e a `ocorrencia` (não realizado, com motivo). Mostra rotas, paradas
  planejadas, feitas, não feitas, sem baixa, porcentagem de sucesso, km planejado e peso; os
  motivos das não realizadas; uma tabela por rota e outra por motorista. Exporta planilha CSV
  (separador `;` e BOM, para o Excel em português abrir com acento) e imprime em PDF com o
  layout limpo. Não depende do nó `entregador/<token>/baixas`, que expira em 7 dias.
- Versão 3.8 (04/11/2026): os cinco veículos da frota deixaram de ser emoji e passaram a ter
  desenho próprio (`assets/veic/*.svg`). Antes, toco, bitruck e carreta usavam o mesmo 🚛, o que
  não deixava diferenciar um do outro. Agora cada um aparece de perfil com os eixos de verdade
  (toco 2, bitruck 3, carreta cavalo trucado + 3 do semirreboque) e na mesma escala, então o
  tamanho do desenho mostra o porte. Aparecem na roteirização, no atalho dos motoristas fixos,
  na página Motoristas e no cadastro de motorista.
- Versão 3.7 (03/11/2026): entrada automática de pedidos por e-mail (XML da NF-e numa
  caixa lida a cada minuto) e por API com chave por empresa, pedidos aparecendo na tela
  sem recarregar, e XML lido no encoding que ele declara (acentos de notas antigas).
- Versão 3.7 (02/11/2026): endereço procurado pelo número antes do CEP, ponto marcado à mão
  guardado por endereço e usado nas próximas notas (e nos outros pendentes do mesmo endereço),
  precisão do ponto em cada pedido (pedidos só com o bairro ou a cidade aparecem como
  aproximados), pedido sem CEP localizado pela rua e planilha com colunas de endereço.
- Versão 3.6 (01/11/2026): buscar notas na página Pedidos (texto, chave, CEP ou lista de
  números), excluir várias de uma vez com Desfazer, XML de cancelamento da NF-e tirando a nota dos
  pendentes, e a fila de localização deixou de recriar pedido excluído.
- Versão 3.5 (01/11/2026): pedido à mão (cadastrar, editar, excluir), local corrigido no mapa
  (busca pelo endereço ou pino arrastado), aviso de pedidos sem local exato, ajuste manual da rota
  antes de confirmar (ordem, tirar, adicionar, mover entre viagens, otimizar, desfazer) com nova
  medição pelo servidor (`POST /avaliar`), avisos de capacidade/horário/jornada e cabeçalho sem
  rolagem lateral em celulares de 320 px.
- Versão 3.4 (31/10/2026): separação por empresa (`empresas/<id>`, `membros/<uid>`), operação do
  administrador em `empresas/principal` com cópia automática da raiz, demonstração com as notas do
  cliente salvas na própria área e "Virar cliente", CD pelo CEP por empresa, servidor sem acesso
  direto ao banco para clientes.
- Versão 3.3 (24/10/2026): conta de demonstração (dados fictícios, nada gravado), página Acessos
  para o administrador, localização ao vivo pelo celular do motorista, motorista de demonstração
  (`#demo`), regras do banco com administrador, pedidos de acesso e posição.
- Versão 3.2 (24/10/2026): banco fechado com as regras publicadas; link do motorista pelo
  WhatsApp com baixa (entregue/coletado/não realizado, foto do canhoto, localização) e
  acompanhamento no escritório; janela de horário no motor de rotas, data da viagem e hora de
  saída, previsão de chegada por parada; agendados de outro dia ficam fora da viagem.
- Versão 3.1 (24/10/2026): entregas e coletas — importação como entrega ou coleta (inclui XML da
  NF-e, vários arquivos de uma vez), filtro nas páginas Pedidos e Mapa, pinos diferentes,
  roteirização de entregas, coletas ou as duas na mesma viagem (entregas primeiro), chave única por
  nota, reimportação não mexe em nota já despachada, aviso de pedidos sem localização exata.
- Versão 3 (24/10/2026): identidade ROTAV3, login com e-mail e senha, liberação por usuário,
  regras do banco, servidor exigindo login, regiões montadas a partir dos próprios pedidos,
  centro de distribuição configurável, nomes de cidades padronizados na importação, cópias
  antigas removidas (a tela que vale é `index.html`; o servidor é `backend/`), correção de um
  erro de sintaxe que desligava a sincronização TOTVS.
- Versões anteriores: no histórico do Git.
