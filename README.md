# Price Hunter — Monitoramento Inteligente de Preços

Aplicação em Python com arquitetura modular para coleta estruturada, validação monetária com precisão decimal e armazenamento histórico de preços em banco de dados local SQLite.

> **Aviso de escopo (`v0.1.0`):** Esta versão valida o fluxo completo de ponta a ponta — requisição HTTP, validação de dados, precisão monetária e persistência histórica em SQLite — utilizando a API pública **DummyJSON** (`https://dummyjson.com/products/1`), que fornece **dados fictícios para testes**. O projeto ainda não realiza monitoramento de lojas reais de e-commerce.

---

## 1. Objetivo do Projeto

Desenvolver uma base enxuta, organizada e de fácil manutenção para acompanhamento histórico de preços em Python, priorizando:

- separação clara de responsabilidades entre modelos de domínio, coleta HTTP, persistência e orquestração;
- representação de valores monetários com `decimal.Decimal`, evitando imprecisões de ponto flutuante (`float`);
- tratamento explícito de falhas de conexão, timeouts, erros HTTP e payloads inválidos;
- persistência histórica local sem sobrescrita de coletas anteriores;
- código verificado por testes automatizados (`pytest`) e análise estática (`ruff`).

---

## 2. Funcionamento Atual (`v0.1.0`)

A execução da versão `0.1.0` percorre quatro etapas integradas:

1. **Coleta HTTP (`collector.py`):** realiza uma requisição `GET` ao endpoint de testes da DummyJSON (`https://dummyjson.com/products/1`) com `requests`, tratando erros de rede, timeout e respostas HTTP inválidas.
2. **Validação e conversão monetária (`collector.py` + `models.py`):** valida a presença e os tipos dos campos esperados (`id`, `title`, `price` e `category`), converte o preço para `Decimal` sem uso de `float` e estrutura os dados nos modelos do domínio.
3. **Persistência histórica (`storage.py`):** inicializa automaticamente o banco de dados SQLite local (caso ainda não exista) e insere um novo registro da coleta com data/hora, preservando leituras anteriores do mesmo produto.
4. **Orquestração e saída (`main.py`):** coordena o fluxo entre coletor e armazenamento, apresentando no terminal os dados do produto consultado e o resultado da operação.

---

## 3. Arquitetura e Estrutura de Diretórios

O projeto utiliza o layout `src/` para isolar o pacote principal e manter baixo acoplamento entre a fonte externa de dados e a camada de persistência.

### Fluxo de Execução

```text
[main.py (Orquestração)]
   │
   ├──► 1. [collector.py] ──► HTTP GET (DummyJSON API)
   │            │
   │            ▼
   │       [models.py]    ──► Dados validados com Decimal
   │
   ├──► 2. [storage.py]   ──► Gravação incremental no SQLite
   │
   └──► 3. [Terminal]     ──► Exibição dos dados coletados e persistidos
```

### Estrutura de Diretórios

```text
price-hunter/
├── pyproject.toml
├── .gitignore
├── README.md
├── docs/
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

*(O arquivo local do banco SQLite é criado automaticamente em tempo de execução e ignorado pelo controle de versão conforme definido no `.gitignore`.)*

### Responsabilidade de Cada Componente

| Caminho | Responsabilidade |
| :--- | :--- |
| `pyproject.toml` | Metadados do projeto (`0.1.0`), versão mínima do Python (`>=3.11`), dependências declaradas e configuração das ferramentas (`pytest` e `ruff`). |
| `.gitignore` | Ignora ambiente virtual (`.venv/`), caches (`__pycache__/`, `.pytest_cache/`, `.ruff_cache/`) e artefatos locais como o banco SQLite. |
| `docs/` | Diretório dedicado à documentação arquitetural e decisões técnicas do projeto. |
| `src/price_hunter/__init__.py` | Inicialização do pacote `price_hunter`. |
| `src/price_hunter/models.py` | Estruturas de dados tipadas do domínio com uso de `Decimal` para valores monetários. |
| `src/price_hunter/collector.py` | Consulta HTTP via `requests`, tratamento de exceções de rede/HTTP, validação dos campos e conversão do preço para `Decimal`. |
| `src/price_hunter/storage.py` | Inicialização do banco SQLite, criação da estrutura de persistência e inserção incremental dos registros coletados. |
| `src/price_hunter/main.py` | Ponto de entrada da aplicação; integra a coleta na DummyJSON, a gravação no SQLite e a exibição do resultado no terminal. |
| `tests/test_collector.py` | Suíte de testes automatizados validando extração, regras de validação, precisão decimal e cenários de erro. |

---

## 4. Tecnologias Utilizadas

As dependências externas são mantidas no mínimo necessário, conforme especificações declaradas no `pyproject.toml`:

| Tecnologia | Escopo | Papel no Projeto |
| :--- | :--- | :--- |
| **Python (`>=3.11`)** | Runtime | Linguagem base, tipagem moderna e recursos nativos. |
| **Biblioteca padrão (`sqlite3`, `decimal`, `dataclasses`, `datetime`, `pathlib`, `json`, `unittest.mock`)** | Nativa | Persistência relacional local, precisão monetária, modelagem de dados, manipulação de caminhos/datas e isolamento de testes. |
| **`requests`** *(versão definida no `pyproject.toml`)* | Produção | Cliente HTTP responsável pelas requisições à API externa. |
| **`pytest`** *(versão definida no `pyproject.toml`)* | Desenvolvimento | Execução da suíte de testes automatizados. |
| **`ruff`** *(versão definida no `pyproject.toml`)* | Desenvolvimento | Linter e verificador de conformidade e estilo de código. |

---

## 5. Instalação e Execução

### Pré-requisitos

- **Python 3.11 ou superior**
- `pip`

### 1. Clonar o repositório e preparar o ambiente virtual

```bash
# Obtenha o código do repositório e entre na pasta price-hunter
cd price-hunter

python3 -m venv .venv
```

Ative o ambiente virtual:

- **Linux / macOS:**
  ```bash
  source .venv/bin/activate
  ```
- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  ```

### 2. Instalar o pacote e as dependências

Para desenvolvimento (inclui `pytest` e `ruff`):

```bash
pip install -e ".[dev]"
```

Para instalar somente o pacote e a dependência de produção (`requests`):

```bash
pip install -e .
```

### 3. Executar a aplicação

```bash
python -m price_hunter.main
```

### Comportamento e Dados Esperados na Execução

Ao consultar o endpoint padrão de testes (`https://dummyjson.com/products/1`), a aplicação obtém os dados fictícios do item retornado pela API, exibe as informações extraídas no terminal e grava um novo registro no SQLite:

- **ID do produto:** `1`
- **Título:** `Essence Mascara Lash Princess`
- **Categoria:** `beauty`
- **Preço validado (`Decimal`):** `9.99` *(dado fictício da DummyJSON)*
- **Persistência:** registro inserido no banco SQLite local; ao executar o comando novamente para o mesmo produto, um segundo registro é adicionado ao histórico sem sobrescrever o anterior.

*(Os valores do item `1` refletem o catálogo público de demonstração da DummyJSON e podem variar caso o provedor altere a massa de testes.)*

---

## 6. Testes Automatizados e Qualidade de Código

A versão `0.1.0` conta com **30 casos de teste automatizados aprovados**: 22 em `tests/test_collector.py` e 8 em `tests/test_storage.py`, cobrindo extração de campos válidos, conversão segura para `Decimal`, rejeição de entradas inválidas e tratamento de falhas HTTP e de conexão sem depender de rede externa.

### Executar a suíte de testes

```bash
pytest -v
```

### Executar a verificação estática com Ruff

```bash
ruff check .
```

Status validado na `v0.1.0`: `30 passed` no `pytest` e `ruff` sem apontamentos.

---

## 7. Armazenamento SQLite

A camada de persistência (`src/price_hunter/storage.py`) utiliza o módulo nativo `sqlite3` do Python, dispensando servidores externos ou ORMs:

- **Inicialização automática:** na primeira execução, o módulo cria automaticamente o arquivo de banco de dados local e a estrutura necessária caso ainda não existam.
- **Histórico incremental (sem sobrescrita):** cada execução realiza uma nova inserção associada ao instante da coleta, em vez de atualizar o produto in-place (`UPDATE`). Dessa forma, múltiplas consultas para o mesmo produto acumulam linhas distintas ao longo do tempo, formando a série histórica de preços.
- **Integridade monetária:** os preços validados como `Decimal` são persistidos preservando sua representação exata, sem conversão intermediária para `float`.
- **Isolamento de ambiente:** o banco gerado localmente permanece fora do versionamento Git por meio do `.gitignore`.

---

## 8. Limitações Conhecidas (`v0.1.0`)

- **Fonte de dados fictícia:** a coleta atual consulta a API de testes **DummyJSON**, não refletindo preços ou estoques de lojas reais.
- **Produto único por execução:** o fluxo processa um único produto por chamada, ainda sem leitura de lista/catálogo com múltiplos itens.
- **Sem análise de variação ou alertas:** embora os registros históricos já sejam acumulados no SQLite, esta versão ainda não calcula variações entre coletas, não compara valores com preço-alvo e não emite alertas.
- **Escopo atual dos testes unitários:** os 30 casos de teste automatizados cobrem as camadas de coleta (`test_collector.py`) e persistência SQLite (`test_storage.py`). O fluxo integrado de `main.py` ainda não possui testes automatizados próprios.
- **Execução manual via CLI:** não inclui agendador próprio nem interface web ou gráfica.

---

## 9. Roadmap

### Entregue na `v0.1.0`
- [x] Arquitetura modular em `src/price_hunter/` (`models.py`, `collector.py`, `storage.py`, `main.py`) e pasta `docs/`.
- [x] Consulta HTTP à API DummyJSON com `requests` e tratamento de erros de rede e HTTP.
- [x] Extração e validação de `id`, `title`, `price` e `category` com conversão monetária para `Decimal`.
- [x] Persistência histórica em SQLite (`storage.py`), armazenando múltiplas coletas do mesmo produto sem sobrescrever registros anteriores.
- [x] Validação de qualidade com 30 testes aprovados no `pytest` e verificação limpa no `ruff`.

### Próximas Etapas Planejadas
- [ ] Criação de testes automatizados para o fluxo integrado de `main.py`.
- [ ] Comando/função de consulta para listar e inspecionar pelo terminal o histórico já salvo no SQLite.
- [ ] Integração com uma API oficial e autorizada de ofertas reais, mantendo o desacoplamento entre coletores e persistência.
- [ ] Suporte ao monitoramento de múltiplos produtos a partir de configuração externa.
- [ ] Módulo de análise de preço-alvo e variação histórica entre coletas registradas.
