## 1. Visão Geral da Arquitetura

O Price Hunter adota uma **arquitetura modular em camadas simples**, organizada sob o layout padrão `src/price_hunter/` e executada como aplicação de linha de comando (CLI) síncrona.

```text
[Variáveis de Ambiente: PRICE_HUNTER_LOG_LEVEL, PRICE_HUNTER_API_URL]
                                  │
                                  ▼
                            ┌───────────┐
                            │  main.py  │ ──► [Configuração de logging]
                            └─────┬─────┘
                                  │
       1. Solicita coleta         │ 2. Recebe Product
          ▼                       │
   ┌──────────────┐               │
   │ collector.py │ ──────────────┤
   └──────┬───────┘               │
          │                       │ 3. Envia Product para gravação
          │                       ▼
          │                 ┌────────────┐
          │                 │ storage.py │ ──► [SQLite: tabela price_history]
          │                 └─────┬──────┘
          │                       │
          │   (Utilizam modelo)   │
          └───────────┬───────────┘
                      ▼
               ┌─────────────┐
               │  models.py  │ (Product com Decimal)
               └─────────────┘
                                  │
       4. Apresenta resultado     ▼
                            [Saída via print no terminal]

```

### Princípios Estruturais

* **Separação de responsabilidades:** a camada de coleta (`collector.py`) realiza a comunicação HTTP e validação sem conhecer o banco de dados; a camada de persistência (`storage.py`) grava o objeto `Product` sem conhecer detalhes HTTP nem o formato bruto da API; o ponto de entrada (`main.py`) coordena o fluxo entre ambas e apresenta o resultado.
* **Contrato de dados centralizado:** `collector.py`, `storage.py` e `main.py` operam sobre o modelo `Product` definido em `models.py`, isolando o formato externo da DummyJSON na fronteira de entrada.
* **Simplicidade operacional:** utiliza recursos nativos da biblioteca padrão do Python (`sqlite3`, `decimal`, `dataclasses`, `logging`, `os`) para modelo, configuração, logs e banco de dados, restringindo as dependências externas de produção ao cliente HTTP `requests`.

### Estrutura de Diretórios da `v0.1.0`

```text
price-hunter/
├── pyproject.toml
├── .gitignore
├── README.md
├── docs/
│   └── architecture.md
├── src/
│   └── price_hunter/
│       ├── __init__.py
│       ├── models.py
│       ├── collector.py
│       ├── storage.py
│       └── main.py
└── tests/
    └── test_collector.py

```

---

## 2. Responsabilidade de Cada Módulo

| Módulo / Arquivo | Responsabilidade |
| --- | --- |
| `src/price_hunter/__init__.py` | Define o pacote `price_hunter` e expõe metadados básicos da versão (`0.1.0`). |
| `src/price_hunter/models.py` | Define o modelo de domínio `Product` como `dataclass` imutável e enxuta em memória (`@dataclass(frozen=True, slots=True)`), tipando `id` como `int` e `price` como `Decimal`. |
| `src/price_hunter/collector.py` | Executa a requisição HTTP `GET` com `requests` (timeout de 10 segundos e cabeçalho `Accept: application/json`), trata falhas de rede/HTTP, valida os campos do payload, converte o valor monetário para `Decimal` e retorna um `Product`. |
| `src/price_hunter/storage.py` | Gerencia a persistência local com `sqlite3`: cria automaticamente o banco e a tabela `price_history` quando ausentes e insere novos registros de forma incremental, com timestamp atribuído pelo SQLite. |
| `src/price_hunter/main.py` | Ponto de entrada da aplicação. Configura o `logging` via `PRICE_HUNTER_LOG_LEVEL`, lê o endpoint via `PRICE_HUNTER_API_URL`, chama `collector.py` para obter `Product`, aciona `storage.py` para persistir o registro, exibe os dados no terminal via `print` e trata erros conhecidos e inesperados. |
| `tests/test_collector.py` | Reúne os **22 testes automatizados** dedicados à camada de coleta e validação, executados offline com `pytest` e mocks (`unittest.mock`). |
| `tests/test_storage.py` | Reúne 8 casos de teste automatizados dedicados à persistência SQLite, incluindo criação da tabela, inserção de registros e preservação da precisão decimal. |

---

## 3. Fluxo Detalhado de Execução

A execução da aplicação (`python -m price_hunter.main`) percorre as seguintes etapas sequenciais:

1. **Inicialização e leitura de variáveis de ambiente (`main.py`):**
* Lê `PRICE_HUNTER_LOG_LEVEL` via `os.environ` para definir o nível do módulo `logging` (aplicando o nível padrão quando a variável não está definida).
* Lê `PRICE_HUNTER_API_URL` para determinar o endpoint a ser consultado (utilizando `[https://dummyjson.com/products/1](https://dummyjson.com/products/1)` como padrão).


2. **Requisição HTTP (`collector.py`):**
* `main.py` invoca a função de coleta passando a URL configurada.
* `collector.py` executa `requests.get` com timeout de `10` segundos e configura explicitamente apenas o cabeçalho `Accept: application/json` (sem definir `User-Agent` personalizado).
* Verifica o status da resposta HTTP por meio de `response.raise_for_status()`.


3. **Decodificação, validação e construção do `Product` (`collector.py` → `models.py`):**
* Decodifica o corpo JSON preservando valores fracionários como `Decimal` (`parse_float=Decimal`) para evitar conversão intermediária para `float`.
* Confirma que o payload raiz é um objeto (`dict`) contendo os campos obrigatórios (`id`, `title`, `price`, `category`).
* Valida `id` rejeitando booleanos e qualquer tipo que não seja `int` (sem aplicar restrição de positividade).
* Valida `title` e `category` como strings não vazias, removendo espaços excedentes nas extremidades.
* Valida e converte `price` em `_parse_decimal_price`: rejeita booleanos e `float`, converte os demais valores via `Decimal(str(value))` e rejeita entradas inválidas, não finitas ou negativas.
* Instancia e retorna o objeto `Product` definido em `models.py`.


4. **Persistência incremental (`storage.py`):**
* De posse da instância `Product`, `main.py` aciona `storage.py`.
* `storage.py` garante a criação do arquivo de banco SQLite local e a execução de `CREATE TABLE IF NOT EXISTS price_history (...)`.
* Executa um `INSERT` gravando `product.id` como inteiro, `str(product.price)` como texto e os demais atributos (`title`, `category`, `source`), deixando o SQLite preencher automaticamente a chave primária `id` e o timestamp `collected_at`.


5. **Apresentação do resultado (`main.py`):**
* Em uma execução bem-sucedida, `main.py` formata e exibe os dados do produto diretamente na saída padrão por meio de `print`, sem emitir mensagens de log em nível `INFO` para sinalizar sucesso.



---

## 4. Modelo de Dados `Product` e Uso de `Decimal`

O contrato central entre coleta, armazenamento e orquestração está definido em `src/price_hunter/models.py`:

```python
@dataclass(frozen=True, slots=True)
class Product:
    id: int
    title: str
    price: Decimal
    category: str
    source: str

```

### Características da Classe e Atributos

* **`frozen=True`**: torna as instâncias imutáveis após a criação, impedindo modificações acidentais nos dados validados durante a passagem entre `collector.py`, `main.py` e `storage.py`.
* **`slots=True`**: reduz o consumo de memória por instância e evita a criação dinâmica de atributos não declarados no modelo.

| Campo | Tipo Python | Descrição |
| --- | --- | --- |
| `id` | `int` | Identificador numérico inteiro do produto retornado pela fonte. |
| `title` | `str` | Nome/título do produto validado como texto não vazio. |
| `price` | `Decimal` | Valor monetário do produto representado com precisão decimal exata. |
| `category` | `str` | Categoria do produto informada pela fonte. |
| `source` | `str` | Identificador textual da fonte de origem dos dados coletados. |

### Por que `Decimal` em vez de `float`

O tipo `float` segue a representação binária de ponto flutuante (IEEE 754), na qual frações decimais corriqueiras em preços (como `9.99` ou `19.90`) sofrem aproximações binárias que podem introduzir resíduos em comparações e cálculos futuros de variação.

No Price Hunter, o tratamento monetário segue três salvaguardas complementares:

* na leitura do JSON HTTP, números com casas decimais são interpretados diretamente como `Decimal`;
* na função `_parse_decimal_price`, valores booleanos e `float` são explicitamente bloqueados, e os valores aceitos passam por `Decimal(str(value))`;
* após a conversão, valores que disparem erro de parsing (`InvalidOperation`), que não sejam finitos (`NaN`, `Infinity`) ou que sejam menores que zero são rejeitados com `CollectorValidationError`.

---

## 5. Estrutura da Tabela `price_history`

O módulo `src/price_hunter/storage.py` persiste cada leitura na tabela `price_history` do banco SQLite local.

```sql
CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    price TEXT NOT NULL,
    category TEXT NOT NULL,
    source TEXT NOT NULL,
    collected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)

```

### Dicionário de Colunas

| Coluna | Tipo e Restrições SQLite | Origem do Valor | Descrição |
| --- | --- | --- | --- |
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Gerado pelo SQLite | Identificador único sequencial de cada registro histórico gravado. |
| `product_id` | `INTEGER NOT NULL` | `product.id` | Identificador inteiro do produto na fonte consultada. |
| `title` | `TEXT NOT NULL` | `product.title` | Título do produto no momento da coleta. |
| `price` | `TEXT NOT NULL` | `str(product.price)` | Valor monetário serializado como texto exato a partir do `Decimal`. |
| `category` | `TEXT NOT NULL` | `product.category` | Categoria do produto registrada na coleta. |
| `source` | `TEXT NOT NULL` | `product.source` | Identificador da fonte que originou a leitura. |
| `collected_at` | `TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP` | Gerado pelo SQLite | Data e hora da inserção geradas automaticamente pelo SQLite por meio de CURRENT_TIMESTAMP (`YYYY-MM-DD HH:MM:SS`). |

### Comportamento de Persistência

* **Histórico incremental (append-only):** cada execução insere uma nova linha em `price_history` sem sobrescrever nem atualizar registros anteriores do mesmo `product_id`. Execuções repetidas para o mesmo item acumulam entradas cronológicas distintas.
* **Armazenamento textual do preço:** como o tipo numérico `REAL` do SQLite utiliza ponto flutuante binário de 64 bits, gravar `str(product.price)` em uma coluna `TEXT NOT NULL` preserva exatamente os dígitos decimais validados na coleta.

---

## 6. Estratégia de Tratamento de Erros

O tratamento de falhas separa erros previstos de coleta/validação na camada `collector.py` da captura final na camada de orquestração `main.py`.

### Exceções da Camada de Coleta (`collector.py`)

* **`CollectorError`**: exceção base de domínio para erros originados durante a coleta ou validação do produto.
* **`CollectorNetworkError(CollectorError)`**: sinaliza problemas de comunicação HTTP/rede:
* `requests.exceptions.Timeout`: tempo limite de 10 segundos atingido;
* `requests.exceptions.HTTPError`: quando `raise_for_status()` detecta resposta HTTP de erro, produzindo a mensagem genérica `A API retornou um erro HTTP.` (sem interpolar o código numérico de status na mensagem);
* `requests.exceptions.ConnectionError`: falha ao estabelecer conexão com o host;
* `requests.exceptions.RequestException`: captura residual para outras falhas da biblioteca `requests`.


* **`CollectorValidationError(CollectorError)`**: sinaliza inconsistências estruturais ou de domínio nos dados recebidos:
* resposta que não pode ser decodificada como JSON válido;
* estrutura JSON raiz diferente de `dict` ou com campos obrigatórios (`id`, `title`, `price`, `category`) ausentes;
* `id` booleano ou de tipo diferente de `int`;
* `title` ou `category` não textuais ou vazios após limpeza de espaços;
* `price` booleano, `float`, não conversível via `Decimal(str(value))`, não finito ou negativo.



### Captura e Registro na Orquestração (`main.py`)

O bloco principal em `main.py` estrutura o controle de exceções em dois níveis:

1. **`except CollectorError`**: captura falhas conhecidas de rede, protocolo HTTP ou validação levantadas por `collector.py`, registrando a mensagem controlada no log de erro e encerrando a execução de forma limpa.
2. **`except Exception`**: captura de forma genérica qualquer erro inesperado fora de `CollectorError` (o que inclui eventuais falhas de banco de dados ou de sistema de arquivos vindas de `storage.py`, já que não há bloco específico para `sqlite3.Error`) e registra o erro completo com *stack trace* utilizando `logger.exception`.

---

## 7. Estratégia de Testes Atual e Limitações

### Cobertura Implementada na `v0.1.0`

* **Ferramentas:** `pytest` para execução de testes unitários e `ruff` para inspeção estática de código e formatação.
* **Suíte de testes automatizados:** conta com 30 casos aprovados: 22 em `tests/test_collector.py`, cobrindo coleta e validação, e 8 em `tests/test_storage.py`, cobrindo persistência SQLite. Os testes de coleta utilizam mocks para evitar chamadas reais à rede externa.
* **Cenários verificados nos testes de `collector.py`:**
* requisição `GET` com timeout de 10 segundos e cabeçalho `Accept: application/json`;
* criação correta do objeto `Product` (`id` inteiro, `title`, `price` como `Decimal`, `category` e `source`);
* funcionamento de `_parse_decimal_price`: conversão via `Decimal(str(value))` para entradas válidas e rejeição de `bool`, `float`, strings inválidas, valores não finitos e números negativos;
* validação de `id` rejeitando booleanos e tipos não inteiros;
* validação de `title`, `category` e presença dos campos obrigatórios no payload;
* conversão de `Timeout`, `ConnectionError`, `HTTPError` (com a mensagem genérica `A API retornou um erro HTTP.`) e `RequestException` em `CollectorNetworkError`, além de JSON inválido em `CollectorValidationError`.



### Limitações da Suíte de Testes Atual

* **`storage.py` com testes automatizados próprios:** o arquivo `tests/test_storage.py` contém 8 casos de teste que verificam a criação do banco, o esquema de `price_history`, a inserção de registros, a precisão decimal e o isolamento dos caminhos de banco de dados.
* **`main.py` sem testes automatizados próprios:** o fluxo integrado entre CLI, variáveis de ambiente, `logging`, `print` e captura de exceções ainda não conta com testes unitários ou de integração automatizados.

---

## 8. Decisões Técnicas e Justificativas

| Decisão | Escolha na `v0.1.0` | Justificativa |
| --- | --- | --- |
| **Versão mínima da linguagem** | Python `>=3.11` | Compatibilidade com os recursos utilizados no projeto, incluindo `dataclasses` com `slots=True`, além de estabelecer uma versão mínima moderna e consistente para o ambiente de execução. |
| **Empacotamento e layout** | `pyproject.toml` + `src/price_hunter/` | Centraliza metadados e configuração de `pytest`/`ruff` no padrão PEP 621 e isola o pacote instalado do diretório de trabalho durante os testes. |
| **Cliente HTTP** | `requests` | Biblioteca estável e direta para requisições HTTP síncronas, mantendo baixa complexidade de implementação e leitura. |
| **Configuração por ambiente** | `os.environ` (`PRICE_HUNTER_LOG_LEVEL` e `PRICE_HUNTER_API_URL`) | Permite ajustar nível de log e endpoint usando apenas a biblioteca padrão, sem introduzir `python-dotenv` ou arquivos extras para apenas dois parâmetros. |
| **Representação monetária** | `Decimal` no domínio e `TEXT` no SQLite | Previne distorções binárias de `float` em Python e de `REAL` no SQLite, preservando o valor exato via `str(product.price)`. |
| **Banco de dados local** | `sqlite3` nativo | Dispensa infraestrutura de servidor e bibliotecas de ORM, atendendo ao registro histórico local com SQL simples e auditável. |
| **Saída de execução vs. logs** | `print` para resultado; `logging` para erros/diagnóstico | Mantém a saída padrão limpa na execução normal (sem ruído de logs `INFO` de sucesso), reservando o `logging` configurado para falhas tratadas e exceções inesperadas (`logger.exception`). |
| **Fonte de dados inicial** | DummyJSON (`products/1`) | Permite validar arquitetura, contratos de dados, tratamento de falhas e gravação histórica antes de acoplar credenciais e regras de uma API comercial real. |

---

## 9. Limitações Conhecidas da Versão `v0.1.0`

### Limitações da Implementação Atual

* **Fonte exclusivamente fictícia:** os dados provêm da API de testes DummyJSON e não representam preços, estoques ou ofertas de lojas reais.
* **Consulta de um único produto por execução:** a aplicação consulta apenas um endpoint por chamada, sem suporte a listas de produtos.
* **Ausência de leitura/consulta do histórico pela aplicação:** `storage.py` grava novos registros em `price_history`, mas ainda não expõe funções ou comandos CLI para listar ou comparar registros já armazenados.
* **Sem regras de análise ou alertas:** não há cálculo de variação de preço, definição de preço-alvo nem envio de notificações.
* **Tratamento genérico para falhas de persistência:** `storage.py` não define hierarquia própria de exceções; falhas do SQLite recaem na captura genérica `except Exception` de `main.py`.
* **Observabilidade silenciosa no caminho feliz:** como não há logs `INFO` na execução bem-sucedida nem persistência de logs em arquivo, o rastreamento de execuções sem erro depende da saída em tela (`print`) e dos registros gravados em `price_history`.
* **Cobertura parcial de testes automatizados:** `collector.py` e `storage.py` possuem testes automatizados. O fluxo de orquestração de `main.py` ainda permanece sem cobertura automatizada própria.
* **Execução estritamente manual:** não inclui agendamento interno nem interface gráfica ou web.

### Evoluções Futuras Possíveis (Não Implementadas na `v0.1.0`)

A separação atual entre `models.py`, `collector.py`, `storage.py` e `main.py` permite evoluir o projeto de forma incremental nas próximas versões para:

* adicionar testes automatizados dedicados para o fluxo de `main.py`;
* implementar consultas de leitura sobre `price_history` e camada de análise de variação de preços;
* introduzir coletores específicos para APIs oficiais e autorizadas de lojas ou programas de afiliados;
* expandir a configuração para monitorar múltiplos produtos e, futuramente, integrar execução agendada externa e notificações.
