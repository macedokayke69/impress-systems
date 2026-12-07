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
| **Printables** | GraphQL pública (`api.printables.com/graphql/`) | Nenhuma para pesquisa | Sim | Só com conta / mutação própria | **Implementado e a funcionar** |
| **MakerWorld** | Endpoints internos (`makerworld.com/api/v1/...`) | Nenhuma (anónimo) | Sim | Token de conta Bambu Lab | **Implementado e a funcionar** |
| **Thingiverse** | REST v2 oficial (`api.thingiverse.com`) | OAuth2 / token pessoal | Sim | Sim (com token) | Implementado; exige chave |
| **MyMiniFactory** | REST v2 oficial (`myminifactory.com/api/v2`) | OAuth2 (client + token) | Sim | Sim (com token) | Implementado; exige chave |
| **Cults3D** | GraphQL oficial (`cults3d.com/graphql`) | HTTP Basic (nickname + chave) | Sim | **Não** (por decisão da Cults) | Implementado; exige chave |
| Thangs | Sem API pública estável | — | Não verificado | — | Não usado |
| Sketchfab | REST público | Chave de API | Sim (modelos, não impressão) | Requer conta | Não usado (fora do âmbito) |

**Conclusão prática:** só dois repositórios permitem pesquisa imediata sem
registo. Os restantes são tecnicamente viáveis mas obrigam a criar conta de
programador e a pedir credenciais — o que está previsto no `.env` do projeto.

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
- **Limitação encontrada:** o tipo `PrintImageType` expõe apenas `id`, `name` e
  `order` — **não expõe o URL da imagem**. Não foi possível derivar o endereço
  das imagens por tentativa (todas as combinações testadas devolveram 404). Por
  isso a interface mostra uma miniatura com as iniciais do modelo.
- Os ficheiros STL aparecem em `stls { id name }`, mas o descarregamento exige
  autenticação e respeita a licença de cada modelo.

---

## 4. MakerWorld (Bambu Lab)

- **Não existe API pública oficial.** Não há portal de programadores, chaves nem
  quotas documentadas. A própria empresa não publica contrato de utilização para
  terceiros.
- O que existe são os **endpoints internos** que a aplicação web usa:

```
GET https://makerworld.com/api/v1/search-service/select/design?q=bench&page=1&limit=20
GET https://makerworld.com/api/v1/design-service/design/{id}?handle=en
GET https://makerworld.com/api/v1/design-service/favorites/{collectionId}?handle=en
```

Teste efetuado: a pesquisa com `?q=` devolveu `total: 10000` e uma lista `hits[]`.
Cada `hit` inclui `id`, `title`, `slug`, `cover`, `likeCount`, `downloadCount`,
`printCount`, `designCreator { name, handle, avatar }`, `createTime` e `nsfw`.

Notas técnicas:

- O parâmetro correto é **`q`**. Com `keyword` a resposta vem vazia
  (`total: 0`) — erro fácil de cometer.
- Pedidos `POST` são recusados com `403 CSRF error: missing_cookie`.
- As páginas HTML do site estão atrás de Cloudflare, mas os endpoints JSON
  `/api/v1/...` respondem a clientes normais.
- O descarregamento dos ficheiros exige o **token de sessão de uma conta
  Bambu Lab**, o que não é adequado a uma aplicação escolar: deve remeter-se o
  utilizador para a página original.
- **Risco a assumir no relatório:** por serem não documentados, estes endpoints
  podem mudar ou ser bloqueados sem aviso. O Impress Systems trata qualquer falha
  como erro dessa fonte, sem afetar as restantes.

**Decisão para o projeto:** usar a pesquisa do MakerWorld apenas por ação do
utilizador, com pedidos espaçados, sem recolha em massa de catálogo, e ligar
sempre à página original — cumprindo o espírito dos termos de utilização.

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
| Pesquisar modelos em vários websites | **Feito** (Printables + MakerWorld; 3 fontes prontas a ativar com chave) |
| Apresentar origem, autor e licença | **Feito** |
| Interface simples e clara | **Feito** (página web) |
| Visualizar o modelo 3D | A fazer (visualizador STL/3MF) |
| Escolher tipo de objeto e preparar impressão | A fazer (fatiamento) |
| Importar e transferir modelos | A fazer (requer chaves e respeito pela licença) |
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
