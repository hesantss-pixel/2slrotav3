# Cópia do banco: como voltar e como ensaiar

O servidor manda duas cópias por dia para o e-mail do administrador, a partir das 3 h de Brasília,
trancadas com `BACKUP_SENHA`:

| Arquivo | O que tem | Guardar |
|---|---|---|
| `rotav3-backup-AAAA-MM-DD.rv3` | O banco inteiro, menos as fotos | Os últimos 30 dias |
| `rotav3-fotos-AAAA-MM-DD-N.rv3` | As fotos do motorista (canhoto e painel) que ainda não tinham sido copiadas | Todos: cada foto vai uma vez só |

Sem a `BACKUP_SENHA` nenhum dos dois abre. Guarde-a fora do Railway. Se trocar a senha, guarde a
antiga também: ela ainda abre as cópias antigas.

## Voltar uma empresa só

Serve para pedido apagado por engano, importação errada ou conta mal usada.

1. Acessos → Cópia do banco → **Voltar os dados de uma empresa ou as fotos**.
2. Escolha o `.rv3` do dia e toque em **Conferir a cópia**. A tela mostra cada empresa: o que ela tem na
   cópia e o que tem hoje.
3. Toque em **Voltar esta empresa** e confirme. O sistema baixa antes um `rotav3-antes-….rv3` com a
   empresa como está agora. Para desfazer, volte esse arquivo do mesmo jeito.

O que muda e o que não muda:

- Os dados da empresa ficam como estavam na cópia. O que ela fez depois da cópia sai do sistema.
- A gravação é uma só: ou entra tudo, ou nada. As outras empresas não são tocadas.
- Link de motorista que ainda existe fica como está. Link que sumiu volta, sem as fotos.
- Ninguém recupera acesso sozinho. A tela diz quantas pessoas tinham acesso e hoje não têm.
- Não dá para voltar só um pedido: a menor parte é a empresa.

## Voltar as fotos

O mesmo lugar, com o arquivo `rotav3-fotos-…`. Voltam só as fotos que faltam, nos links que existem.

## Voltar o banco inteiro

Só se o banco inteiro se perdeu.

1. Acessos → **Abrir cópia que chegou por e-mail** → baixe o `.json`. Se o sistema não abre porque o
   banco sumiu, use `backend/backup.py` (função `destrancar`) num computador.
2. Console do Firebase → Realtime Database → ⋮ → **Importar JSON**, com a raiz selecionada. Isto troca o
   banco inteiro, inclusive as fotos.
3. Volte os arquivos de fotos, do mais antigo para o mais novo.
4. Se for um projeto novo do Firebase: publique `firebase/database.rules.json` antes de abrir o sistema.
   Os usuários e as senhas ficam no Firebase Authentication e **não** estão nesta cópia.

## Limites

- A cópia é diária: uma perda às 2 h da manhã custa o dia anterior inteiro.
- O login (Firebase Authentication) não entra na cópia. Se o projeto do Firebase for apagado, cada
  usuário precisa ser criado de novo.
- O arquivo dos dados tem de caber em 28 MB trancado. Passou disso, a cópia falha e o aviso chega.
- O aviso de falha sai pelo mesmo Resend da cópia. Se o Resend estiver fora do ar, o e-mail não chega;
  o alerta aparece em Acessos e o `/status` mostra `copia_do_banco`.

## Ensaio

### No Firebase de teste

Acessos → Cópia do banco → **Fazer ensaio agora**. O servidor copia o banco, tranca, abre, grava num
projeto Firebase de teste, lê de volta, compara campo a campo, estraga e volta uma empresa, repõe até 10
fotos e apaga tudo do projeto de teste. O resultado, com data e duração, fica na mesma página.

Precisa, uma vez só:

1. Criar um projeto novo no Firebase, com Realtime Database em **modo bloqueado** (locked mode). Não
   use para mais nada: o ensaio recusa um projeto que já tenha dados.
2. No Railway: `ENSAIO_FIREBASE_URL` (o endereço do Realtime Database de teste) e
   `ENSAIO_FIREBASE_SECRET` (Configurações do projeto → Contas de serviço → Segredos do banco de dados).

O ensaio recusa rodar se o projeto de teste for o de produção. Durante o ensaio, os dados de verdade
ficam no projeto de teste por alguns segundos ou minutos, e são apagados no fim.

### Neste computador, sem internet

`python ferramentas/backup/ensaio_local.py` faz o mesmo com dados de demonstração e um banco local.

### Registro

| Data | Onde | Volume | Resultado | Duração |
|---|---|---|---|---|
| 25/12/2026 | Local, dados de demonstração | 3 empresas, 6.000 pedidos, 300 links, 300 fotos | Igual ao original: banco inteiro, uma empresa só e fotos | 13 s o ensaio completo; 2 s para refazer o banco inteiro |
| | Firebase de teste | | Pendente: falta criar o projeto de teste | |
