# Impress Systems

Aplicação para pesquisar modelos 3D prontos a imprimir em vários repositórios e
enviá-los para impressão. Projeto da **PAP 2026/2027** — Curso Profissional de
Técnico de Gestão e Programação de Sistemas Informáticos, AEPBS.

Esta é a **primeira fase**: o motor de pesquisa multi-repositório e a interface
de pesquisa. As restantes funções do anteprojeto estão no roadmap, no fim.

## Como correr

Requisitos: Python 3.10 ou superior.

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate      # Windows (Git Bash)
# source .venv/bin/activate # Linux/macOS

pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Abrir <http://localhost:8000>.

Sem qualquer chave configurada a pesquisa já funciona: **Printables** e
**MakerWorld** não exigem autenticação. Para ativar as restantes fontes, copiar
`.env.example` para `.env` e preencher as chaves.

## Chaves de API

| Fonte | Onde obter | Variável |
|---|---|---|
| Thingiverse | <https://www.thingiverse.com/apps/create> | `THINGIVERSE_TOKEN` |
| MyMiniFactory | <https://www.myminifactory.com/settings/developer/application> | `MYMINIFACTORY_TOKEN` |
| Cults3D | <https://cults3d.com/en/api/keys> | `CULTS3D_USERNAME`, `CULTS3D_KEY` |

O estudo de cada API (endpoints, autenticação, limites e implicações legais)
está em [`docs/APIs-repositorios-3D.md`](docs/APIs-repositorios-3D.md).

## API HTTP

| Método | Rota | Descrição |
|---|---|---|
| GET | `/api/health` | Estado do serviço |
| GET | `/api/sources` | Fontes disponíveis e se estão configuradas |
| GET | `/api/sources/{key}` | Detalhe de uma fonte |
| GET | `/api/search?q=&limit=&sources=` | Pesquisa agregada |

Exemplo:

```bash
curl "http://localhost:8000/api/search?q=suporte%20telemovel&limit=8"
```

Resposta (resumida):

```json
{
  "query": "suporte telemovel",
  "count": 16,
  "took_ms": 940,
  "results": [
    {
      "source": "makerworld",
      "id": "3742684",
      "title": "Phone Stand",
      "url": "https://makerworld.com/en/models/3742684-phone-stand",
      "image": "https://makerworld.bblmw.com/...",
      "author": "greg.stl",
      "license": null,
      "likes": 981,
      "downloads": 2370
    }
  ],
  "sources": [
    { "key": "printables", "status": "ok", "count": 8, "took_ms": 410, "error": null },
    { "key": "thingiverse", "status": "not_configured", "count": 0, "error": null }
  ]
}
```

O bloco `sources` é intencional: mostra ao utilizador (e ao júri) o que
respondeu, o que falhou e porquê. Uma fonte em baixo não impede as outras de
devolver resultados.

## Estrutura

```
impress-systems/
├── backend/
│   ├── app/
│   │   ├── main.py          # rotas FastAPI
│   │   ├── search.py        # pesquisa em paralelo + agregação
│   │   ├── models.py        # modelo normalizado (Model)
│   │   ├── config.py        # .env e definições
│   │   └── sources/         # um adaptador por repositório
│   │       ├── base.py      # interface + cliente HTTP
│   │       ├── printables.py
│   │       ├── makerworld.py
│   │       ├── thingiverse.py
│   │       ├── myminifactory.py
│   │       └── cults3d.py
│   └── requirements.txt
├── frontend/                # página servida pela própria API
├── docs/                    # investigação das APIs
└── .env.example
```

**Porque adaptadores separados:** cada repositório devolve campos diferentes e
pode falhar de forma diferente. Isolar cada um em `sources/` significa que mudar
de API (ou o MakerWorld mudar o endpoint interno) obriga a alterar um ficheiro
só, sem tocar na interface nem na pesquisa.

## Limitações conhecidas

- A Printables não expõe o URL das imagens no seu schema GraphQL, pelo que os
  cartões dessa fonte usam um marcador com as iniciais do modelo.
- Os endpoints do MakerWorld não são documentados e podem deixar de funcionar
  sem aviso.
- Thingiverse, MyMiniFactory e Cults3D estão implementados mas **não testados
  com chave válida** (não tenho credenciais).
- Descarregar ficheiros 3D não está implementado: depende de autenticação e da
  licença de cada modelo.

## Roadmap (a partir do anteprojeto)

1. Visualizador 3D de STL/3MF no browser.
2. Preparação de impressão: escolha de material, altura de camada, suportes.
3. Fatiamento com PrusaSlicer/CuraEngine em linha de comandos → G-code.
4. Envio para a impressora via OctoPrint/Moonraker.
5. Abrir a aplicação nativa do utilizador (`bambu://`, `prusaslicer://`).
6. Histórico de impressões e cálculo de filamento/tempo.
