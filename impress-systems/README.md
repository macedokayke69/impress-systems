# Impress Systems

Aplicação para pesquisar modelos 3D prontos a imprimir em vários repositórios e
visualizá-los antes de imprimir. Projeto da **PAP 2026/2027** — Curso Profissional
de Técnico de Gestão e Programação de Sistemas Informáticos, AEPBS.

A interface é uma **aplicação desktop em Flet** com duas vistas:

- **Pesquisa** — procura modelos em vários repositórios ao mesmo tempo, mostra
  autor e licença e **descarrega os STL** para o computador. Aceita também a
  **ligação** de um modelo da MakerWorld e apresenta os seus perfis de impressão
  (peso e tempo estimado).
- **Visualizador 3D** — abre um ficheiro STL, roda e amplia a peça, com as
  dimensões, o volume e o número de triângulos. Os modelos descarregados abrem
  aqui automaticamente.

## Como correr

Requisitos: Python 3.10 ou superior.

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate      # Windows (Git Bash)
# source .venv/bin/activate # Linux/macOS

pip install -r requirements.txt
python run.py
```

`python run.py` é o arranque recomendado: se o Flet só estiver instalado no
ambiente virtual da pasta, ele repete o arranque com esse Python. Em alternativa:
`python -m app.ui.app`.

Sem qualquer chave a pesquisa já funciona sobre a **Printables** e a
**MakerWorld**. Para ativar as outras fontes, copiar `.env.example` para `.env` e
preencher as chaves.

A API HTTP é opcional e serve para testes e para uma futura versão móvel (não se
abre com `python app/main.py`; é um módulo FastAPI):

```bash
uvicorn app.main:app --port 8000
```

## Funcionalidades

### Pesquisa

Pesquisa em paralelo em todos os repositórios. Um serviço em baixo não impede os
outros de responder; cada fonte aparece com o seu estado:

| Estado | Significado |
|---|---|
| `ok` | respondeu, com contagem e tempo |
| `limited` | fonte que só permite resolução por ligação (nenhuma nesta versão) |
| `not_configured` | falta a chave de API no `.env` |
| `error` | falhou, com a mensagem respetiva |

As pesquisas ficam em cache durante `IMPRESS_CACHE_SECONDS` (300 s por omissão):
repetir uma pesquisa é instantâneo e poupa os limites de cada serviço. O tempo
mostrado é o do pedido real.

### Abrir um modelo pela ligação

Com a ligação de um modelo da MakerWorld (`…/en/models/1717122-…`) a aplicação lê
o título, o autor, a licença, a descrição e **todos os perfis de impressão**, com
peso de filamento em gramas e tempo estimado — a informação que faltava para
planear a impressão. Sem chave; com a chave `MAKERWORLD_API_KEY` os pedidos
seguem autenticados, caso a Bambu autorize o acesso.

### Descarregar ficheiros

Cada cartão tem um botão de descarregamento. A aplicação pede ao adaptador da
fonte as ligações reais dos ficheiros e transfere-as para
`~/Downloads/Impress Systems` (ou para a pasta definida em `IMPRESS_DOWNLOADS`),
mostrando o progresso. Se o ficheiro for STL, abre logo no visualizador.

| Fonte | Descarregamento |
|---|---|
| Printables | **Sim, sem conta** — mutação `getDownloadLink` (URL assinado, 24 h) |
| Thingiverse / MyMiniFactory | Sim, com o token no `.env` |
| MakerWorld | Não: o endpoint responde `403 Please log in to download models` |
| Cults3D | Não: a API só expõe metadados |

O botão aparece desativado, com a razão no tooltip, quando a fonte não permite o
descarregamento — nesse caso a página do modelo abre no browser.

### Visualizador 3D

O desenho é feito por **software próprio**, sem GPU nem bibliotecas 3D
(`pillow` para rasterizar):

1. leitura do STL (binário e ASCII);
2. normalização dos vértices para a origem;
3. medição da peça para a enquadrar na vista;
4. rotação (arrasto) e zoom (roda do rato ou cursor), com projeção em perspetiva;
5. ordenação dos triângulos por profundidade (algoritmo do pintor);
6. sombreado plano com luz difusa e desenho dos polígonos.

Durante o arrasto usa-se uma pré-visualização rápida (~15 ms para 4 800
triângulos); ao largar, redesenta-se em resolução dupla com suavização.
Medições feitas: 120 000 triângulos → ~75 ms em modo rápido, ~426 ms em modo final.

## Chaves de API

| Fonte | Onde obter | Variável |
|---|---|---|
| Thingiverse | <https://www.thingiverse.com/apps/create> | `THINGIVERSE_TOKEN` |
| MyMiniFactory | <https://www.myminifactory.com/settings/developer/application> | `MYMINIFACTORY_TOKEN` |
| Cults3D | <https://cults3d.com/en/api/keys> | `CULTS3D_USERNAME`, `CULTS3D_KEY` |
| MakerWorld | A Bambu não emite chaves públicas | `MAKERWORLD_API_KEY` (opcional) |

O estudo de cada API (endpoints, autenticação, limites e implicações legais)
está em [`docs/APIs-repositorios-3D.md`](docs/APIs-repositorios-3D.md).

## API HTTP (opcional)

| Método | Rota | Descrição |
|---|---|---|
| GET | `/api/health` | Estado do serviço |
| GET | `/api/sources` | Fontes disponíveis e se estão configuradas |
| GET | `/api/sources/{key}` | Detalhe de uma fonte |
| GET | `/api/search?q=&limit=&sources=` | Pesquisa agregada |
| GET | `/api/model?url=` | Modelo a partir da ligação (MakerWorld) |

```bash
curl "http://localhost:8000/api/search?q=suporte%20telemovel&limit=8"
curl "http://localhost:8000/api/model?url=https://makerworld.com/en/models/1717122-statue-of-liberty"
```

## Estrutura

```
impress-systems/
├── backend/
│   ├── run.py             # arranque num comando (python run.py)
│   ├── app/
│   │   ├── ui/app.py        # aplicação Flet (pesquisa + visualizador)
│   │   ├── viewer/          # leitura de STL e renderizador 3D
│   │   │   ├── stl.py
│   │   │   └── render.py
│   │   ├── main.py          # API HTTP opcional
│   │   ├── search.py        # pesquisa em paralelo + agregação + ficheiros
│   │   ├── downloads.py     # transferência dos ficheiros para o disco
│   │   ├── models.py        # modelo normalizado (Model)
│   │   ├── config.py        # .env e definições
│   │   └── sources/         # um adaptador por repositório
│   │       ├── base.py      # interface, cliente HTTP e estados
│   │       ├── printables.py
│   │       ├── makerworld.py
│   │       ├── thingiverse.py
│   │       ├── myminifactory.py
│   │       └── cults3d.py
│   └── requirements.txt
├── docs/                    # investigação das APIs
└── .env.example
```

**Porque adaptadores separados:** cada repositório devolve campos diferentes e
pode falhar de forma diferente. Isolar cada um em `sources/` significa que mudar
de API (ou o MakerWorld mudar o endpoint interno) obriga a alterar um ficheiro
só, sem tocar na interface nem na pesquisa.

## Limitações conhecidas

- **A MakerWorld usa endpoints internos, não documentados** (pesquisa por
  palavra-chave e por ligação). Podem mudar sem aviso; uma falha fica isolada
  nessa fonte (ver o documento das APIs).
- A chave `MAKERWORLD_API_KEY` segue como `Bearer`, mas sem autorização da Bambu
  o serviço **ignora-a**: a pesquisa funciona de forma anónima.
- A Printables não expõe o URL das imagens no schema GraphQL, pelo que os
  cartões dessa fonte usam um marcador com as iniciais do modelo.
- Thingiverse, MyMiniFactory e Cults3D estão implementados mas **não testados
  com chave válida**.
- O visualizador lê apenas **STL**. 3MF e OBJ ainda não são suportados.
- O renderizador é por software: modelos com centenas de milhares de triângulos
  ficam lentos ao arrastar (a pré-visualização usa uma amostra dos triângulos).
- O descarregamento direto só funciona sem conta na **Printables**. A MakerWorld
  exige sessão iniciada e a Cults3D não expõe ficheiros pela API.
- O visualizador abre STL escolhidos no disco com caminho **ou** apenas com o
  conteúdo devolvido pelo seletor nativo (`load_stl_bytes`).

## Roadmap (a partir do anteprojeto)

1. Abrir 3MF e OBJ no visualizador.
2. Preparação de impressão: material, altura de camada, suportes.
3. Fatiamento com PrusaSlicer/CuraEngine em linha de comandos → G-code.
4. Envio para a impressora via OctoPrint/Moonraker.
5. Abrir a aplicação nativa do utilizador (`bambu://`, `prusaslicer://`).
6. Histórico de impressões e cálculo de filamento/tempo.
