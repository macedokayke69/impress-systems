# APIs dos repositórios de modelos 3D

> Documento de apoio ao desenvolvimento do **Impress Systems** e à redação do
> relatório da PAP. Todos os testes referidos foram feitos a **7 de dezembro de
> 2026** a partir de um cliente HTTP simples (Python/curl), sem conta iniciada
> em nenhum dos serviços, exceto onde indicado.

---

## 1. Método

Para cada repositório procurou-se responder a quatro perguntas:

1. Existe API pública documentada?
2. Que tipo de API é (REST, GraphQL, endpoints internos)?
3. Que autenticação exige?
4. É possível **pesquisar** modelos programaticamente? E **descarregar** os ficheiros?

Os endpoints foram testados ao vivo. Quando o serviço respondia, registou-se o
formato da resposta para construir o adaptador correspondente.

---

## 2. Síntese comparativa

| Repositório | API | Autenticação | Pesquisa programática | Descarregar ficheiros | Situação no projeto |
|---|---|---|---|---|---|
| **Printables** | GraphQL pública (`api.printables.com/graphql/`) | Nenhuma para pesquisa | Sim | **Sim** (mutação `getDownloadLink`, sem conta nos modelos públicos) | **Implementado e a funcionar** |
| **MakerWorld** | Endpoints internos (`api.bambulab.com/v1/...`, `makerworld.com/api/v1/...`) | Nenhuma para pesquisar e ler | **Sim** (parâmetro `keyword`) | Token de conta Bambu Lab | **Implementado e a funcionar** (pesquisa e por ligação) |
| **Thingiverse** | REST v2 oficial (`api.thingiverse.com`) | OAuth2 / token pessoal | Sim | Sim (com token) | Implementado; exige chave |
| **MyMiniFactory** | REST v2 oficial (`myminifactory.com/api/v2`) | OAuth2 (client + token) | Sim | Sim (com token) | Implementado; exige chave |
| **Cults3D** | GraphQL oficial (`cults3d.com/graphql`) | HTTP Basic (nickname + chave) | Sim | **Não** (por decisão da Cults) | Implementado; exige chave |
| Thangs | Sem API pública estável | — | Não verificado | — | Não usado |
| Sketchfab | REST público | Chave de API | Sim (modelos, não impressão) | Requer conta | Não usado (fora do âmbito) |

**Conclusão prática:** sem qualquer registo, a **Printables** e a **MakerWorld**
permitem pesquisa por palavra-chave, e a MakerWorld ainda lê um modelo a partir
da ligação (título, autor, licença, peso e tempo de impressão por perfil).
As restantes são tecnicamente viáveis mas obrigam a criar conta de programador e
a pedir credenciais — o que está previsto no `.env` do projeto.

---

## 3. Printables

- **Endpoint:** `POST https://api.printables.com/graphql/`
- **Autenticação:** nenhuma, para consultas de pesquisa.
- **Tipo:** GraphQL (um único URL, só `POST`, o cliente escolhe os campos).

Consulta usada pelo projeto:

```graphql
query Pesquisar($q: String!, $limit: Int!, $offset: Int!) {
  searchPrints2(query: $q, limit: $limit, offset: $offset) {
    items {
      id
      name
      slug
      datePublished
      likesCount
      downloadCount
      ratingAvg
      category { name }
      license { name abbreviation }
      user { id handle }
    }
  }
}
```

Observações dos testes:

- A pesquisa funciona **sem token**. O resultado é paginado com `limit`/`offset`.
- A **introspeção do schema está desativada** (não é possível pedir `__type`),
  pelo que os campos tiveram de ser validados por tentativa. Os erros devolvidos
  pelo servidor ("Cannot query field ... on type ...") foram usados para corrigir
  os nomes.
- O `license` devolve, por exemplo, `CC-BY-NC`, o que permite mostrar a licença
  ao utilizador, como o anteprojeto exige.
- **Imagens:** `PrintImageType` expõe `id`, `name`, `order` e `filePath` (os
  outros nomes testados foram recusados). `filePath` é o caminho relativo ao CDN
  (`media/prints/{id}/images/{imageId}_{uuid}/{ficheiro}`), que se junta a
  `https://media.printables.com/`. Para o cartão usa-se a miniatura do CDN
  (`…/thumbs/cover/800x800/{ext}/{ficheiro}`, ~70 KB em vez de vários MB); o
  servidor só aceita tamanhos de uma lista fixa e recusa nomes `.jpeg` no
  caminho, por isso esses casos usam o ficheiro original.
- Os ficheiros STL aparecem em `stls { id name fileSize }`.

### 3.1 Descarregamento dos ficheiros

O tipo `STLType` tem `id`, `name` e `fileSize`, mas **nenhum campo com o URL do
ficheiro** (`downloadUrl`, `filePath`, `url`, `path`, `file` — todos recusados
pelo servidor). As ligações diretas em `files.printables.com` também não são
dedutíveis: as quatro combinações de `print id`/`stl id`/nome testadas devolveram
404, porque o nome inclui um UUID.

O URL real vem da **mutação que o próprio botão "Download all" do site usa**:

```graphql
query Ficheiros($id: ID!) {
  print(id: $id) { id name stls { id name fileSize } }
}

mutation Ligacao($printId: ID!, $ids: [ID!]!, $ft: DownloadFileTypeEnum!) {
  getDownloadLink(printId: $printId, source: model_detail,
                  files: [{fileType: $ft, ids: $ids}]) {
    ok
    output { link count ttl }
    errors { field messages code }
  }
}
```

Resultados dos testes (7/12/2026):

- `ok: true` **sem autenticação** e um URL assinado no CDN
  (`files.printables.com/media/prints/…/stls/…_uuid/nome.stl`), válido 24 h (`ttl: 86400`).
- Testado de ponta a ponta com o 3DBenchy (id 3161): 11 285 384 bytes,
  `Content-Type: application/sla`, 225 706 triângulos, 60 × 31 × 48 mm — aberto
  sem alterações no visualizador do projeto.
- Modelos privados devolvem erro no campo `errors` (`files_cannot_be_downloaded`);
  esse caso é mostrado ao utilizador em vez de falhar em silêncio.
- O URL é assinado e temporário: não se guarda em cache, resolve-se a cada
descarregamento.
- `print.stls` é a lista **de todos** os ficheiros do modelo, não só STL: o
  mesmo modelo pode trazer `.stl`, `.3mf`, `.blend`, `.step`, `.scad`, `.f3d` e
  G-code. O campo `fileType` da mutação é uma categoria grosseira (`stl`,
  `gcode`, `other`) — o valor `stl` resolve qualquer ficheiro do modelo, seja
  qual for a extensão. Por isso o projeto lê o tipo real do **nome do ficheiro**
  e só considera `stl`, `3mf` e `obj`; os restantes não são descarregados.

O descarregamento continua a respeitar a licença de cada modelo — a aplicação
transfere o ficheiro, não o redistribui.

---

## 4. MakerWorld (Bambu Lab)

- **Não existe API pública oficial.** Não há portal de programadores, chaves nem
  quotas documentadas; o acesso à API de parceiros é concedido caso a caso a
  empresas. O que se usa aqui são os **endpoints internos** que a aplicação web e
  a app Bambu Handy chamam.

```
GET https://api.bambulab.com/v1/search-service/search/design?keyword=…&limit=…&offset=…
GET https://makerworld.com/api/v1/design-service/design/{id}?handle=en
```

### 4.1 Pesquisa por palavra-chave — a descoberta

O primeiro caminho testado foi `makerworld.com/api/v1/search-service/select/design`.
Usaram-se dez nomes de parâmetro (`q`, `search`, `query`, `name`, `title`, `word`,
`k`, `kw`, `text`, `keyword`) com os valores `bench` e `vase`: a resposta foi
**igual em todos os casos** (`total: 10000`, mesmo primeiro resultado). Esse
endpoint devolve um catálogo genérico e ignora o termo.

O mesmo serviço existe no domínio da conta Bambu Lab — `api.bambulab.com`, que
serve o próprio site — e aí o caminho `/v1/search-service/search/design` com o
parâmetro **`keyword`** faz pesquisa real:

| Pedido | `total` | Primeiros resultados |
|---|---|---|
| `keyword=benchy` | 7 976 | "Benchy With Mini Benchy", "Long Benchy", "Benchy Original" |
| `keyword=chair` | 4 024 | "Patio chair grass pad", "Chair cap adapter", "Chair plugs" |
| `keyword=suporte telemóvel` | 3 096 | "Suporte multifunções para telemovel", "Phone Stand / Suporte Telemóvel" |
| `keyword=engrenagem` | 29 | "ENGRENAGEM HELICOIDAL - 40 DENTES", "Engrenagens" |

Notas dos testes:

- `limit` (até 30) e `offset` funcionam; `sort`, `orderBy` e `sortBy` são
  ignorados — a ordem é a relevância calculada pelo próprio serviço.
- Espaços e acentos funcionam desde que o termo vá codificado (`urllib.parse.quote`).
- Cada resultado traz `id`, `title`, `slug`, `cover`, `license`, `designCreator`,
  `likeCount`, `downloadCount`, `printCount`, `createTime`, `nsfw` e
  `is_printable` — tudo o que a interface mostra, sem pedidos adicionais.

### 4.2 O caminho que não é usado

A pesquisa do site é feita por `POST` com `{"keyword": …}` e responde
`403 {"error":"CSRF error: missing_cookie"}`; o único cookie emitido é `__cf_bm`
(Cloudflare). **Não se contorna essa proteção** — não é necessária para o que a
aplicação faz e violaria o espírito dos termos de utilização.

### 4.3 Detalhe e perfis de impressão (resolução por ligação)

```
GET https://makerworld.com/api/v1/design-service/design/{id}?handle=en
```

Devolve `title`, `coverUrl`, `designCreator`, `license`, contadores e
`instances[]` (perfis de impressão) com `weight` em gramas, `prediction` em
segundos, filamentos usados e `needAms`. É o que a aplicação mostra quando o
utilizador cola a ligação de um modelo — peso e tempo por perfil, dados
necessários à preparação da impressão.

### 4.4 Chave de API

A Bambu não emite chaves para a MakerWorld. O projeto guarda a chave em
`MAKERWORLD_API_KEY` e envia-a como `Authorization: Bearer` em todos os pedidos
à MakerWorld, para que, se o acesso de parceiro for concedido à conta, a
aplicação passe a usá-lo sem alterações de código. Verificou-se que, sem
autorização, o cabeçalho é **ignorado** pelo serviço (resultados idênticos com e
sem chave); a pesquisa funciona por isso de forma anónima.

Notas técnicas:
- As páginas HTML do site estão protegidas por Cloudflare (respostas `403`
  "Just a moment…" intermitentes), mas os endpoints JSON `/api/v1/...`
  respondem a clientes HTTP normais desde que se envie `Referer` e `Origin`
  do próprio site.
- O descarregamento dos ficheiros exige o **token de sessão de uma conta
  Bambu Lab**, o que não é adequado a uma aplicação escolar: deve remeter-se o
  utilizador para a página original.
- **Risco a assumir no relatório:** por serem não documentados, estes endpoints
  podem mudar ou ser bloqueados sem aviso. O Impress Systems trata qualquer falha
  como erro dessa fonte, sem afetar as restantes.

**Decisão para o projeto:** a MakerWorld entra como fonte de **pesquisa por
palavra-chave** e de **resolução por ligação**, com cache local. Não se contorna
a proteção CSRF, não se recolhe o catálogo e liga-se sempre à página original —
cumprindo o espírito dos termos de utilização e evitando uma dependência frágil.

---

## 5. Thingiverse

- **Endpoint:** `GET https://api.thingiverse.com/search/{termo}?per_page=20&page=1`
- **Autenticação:** obrigatória em todas as chamadas (`Authorization: Bearer <token>`).
- **Como obter a chave:** criar conta → <https://www.thingiverse.com/apps/create>
  → escolher "Web App" → aceitar os termos → copiar **App Token** para
  `THINGIVERSE_TOKEN`.
- **Limites:** 300 pedidos por cada 5 minutos; aplicações não aprovadas ficam
  limitadas a 10 utilizadores.
- **Teste sem token:** o servidor devolveu uma página HTML "Just a moment..."
  (desafio Cloudflare / 403), não um erro JSON. O adaptador deteta HTML e
  reporta "resposta anti-bot" em vez de tentar interpretar a página.
- Campos usados: `name`, `public_url`, `thumbnail`, `creator.name`,
  `license`, `like_count`, `download_count`, `added`.

---

## 6. MyMiniFactory

- **Endpoint:** `GET https://www.myminifactory.com/api/v2/search?q=…&per_page=…`
- **Autenticação:** OAuth2. Criar aplicação em
  <https://www.myminifactory.com/settings/developer/application>.
- **Teste sem token:** `401 Unauthorized — "Authentication required."` (JSON, ao
  contrário do Thingiverse).
- A documentação oficial está publicada em OpenAPI/Swagger
  (<https://www.myminifactory.com/api-doc/index.html>) e os exemplos de
  autenticação no GitHub da empresa.
- É a API mais "correta" das cinco em termos de contrato publicado, mas a menos
  prática para um projeto escolar por exigir fluxo OAuth completo.

---

## 7. Cults3D

- **Endpoint:** `POST https://cults3d.com/graphql`
- **Autenticação:** HTTP Basic — utilizador = *nickname* da conta, password =
  chave criada em <https://cults3d.com/en/api/keys>.
- **Teste sem credenciais:** `401 — HTTP Basic: Access denied.`
- **Limites:** dinâmicos, indicados nos cabeçalhos `x-ratelimit-limit`,
  `x-ratelimit-remaining` e `x-ratelimit-reset`.
- **Ponto importante para o relatório:** a Cults **não dá acesso aos ficheiros
  3D** pela API, por razões legais; só metadados, fotografias, descrições e
  ligações. O adaptador por isso só apresenta resultados e remete para o site.
- O schema só pode ser confirmado com uma chave válida (explorador GraphiQL em
  <https://cults3d.com/graphiql>); o adaptador tenta uma consulta completa e
  recorre a uma versão mínima se o schema divergir.

---

## 8. Questões legais e de licenciamento

Pontos a incluir no capítulo de fundamentação do relatório:

1. **Cada modelo tem autor e licença.** O Impress Systems mostra sempre a
   licença devolvida pela API e liga à página original; não redistribui ficheiros.
2. **Licenças Creative Commons com cláusula NC** (ex.: `CC-BY-NC`) proíbem uso
   comercial — a aplicação deve mostrar essa informação de forma clara.
3. **Termos de utilização.** A Printables e a Thangs proíbem extração
   automatizada de conteúdo; a MakerWorld não tem contrato público. Daí a
   decisão de fazer pedidos apenas por pesquisa do utilizador, com cache e sem
   varrer catálogos.
4. **Imagens.** As imagens de capa são carregadas diretamente do CDN do serviço
   de origem, com `referrerPolicy="no-referrer"`, sem as copiar para o servidor.

---

## 9. O que fica implementado nesta fase

| Objetivo do anteprojeto | Estado |
|---|---|
| Pesquisar modelos em vários websites | **Feito** (Printables e MakerWorld ativas; Thingiverse, MyMiniFactory e Cults3D prontas a ativar com chave) |
| Abrir um modelo pela ligação | **Feito** (MakerWorld: metadados, peso e tempo por perfil) |
| Apresentar origem, autor e licença | **Feito** |
| Interface simples e clara | **Feito** (aplicação desktop em Flet) |
| Visualizar o modelo 3D | **Feito** (STL, 3MF e OBJ, com rotação/zoom e render por software) |
| Escolher tipo de objeto e preparar impressão | A fazer (fatiamento) |
| Importar e transferir modelos | **Feito em parte** (STL da Printables, sem conta; MakerWorld e Cults3D exigem login/site) |
| Abrir aplicação nativa (Bambu Studio, Cura…) | A fazer (`impress://` / URI scheme) |
| Controlar a impressora | A fazer (OctoPrint / Moonraker) |

---

## 10. Webgrafia a acrescentar

- Printables API (GraphQL): <https://api.printables.com/graphql/> — consultado a 7/12/2026.
- MakerWorld: <https://makerworld.com> — endpoints internos observados a 7/12/2026.
- Thingiverse Developers: <https://www.thingiverse.com/developers> — consultado a 7/12/2026.
- Thingiverse API Terms of Service: <https://www.thingiverse.com/legal/api>.
- MyMiniFactory API: <https://www.myminifactory.com/api-doc/index.html>.
- MyMiniFactory — documentação de autenticação: <https://github.com/MyMiniFactory/api-documentation>.
- Cults API (GraphQL): <https://cults3d.com/en/pages/graphql>.
- Cults — chaves de API: <https://cults3d.com/en/api/keys>.
