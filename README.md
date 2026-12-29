# Price Hunter — Monitoramento Inteligente de Preços

Aplicação em Python com arquitetura modular para cadastro de produtos por URL, validação anti-SSRF, coleta estruturada, precisão monetária com `Decimal` e histórico local em SQLite.

> **Escopo atual (v0.2.0):** A CLI multi-produto e o banco relacional `v2` estão prontos. A fonte ativa de validação continua sendo a **DummyJSON** (dados fictícios), sem *scraping*. Integrações com APIs oficiais reais (como a Shopee Affiliate Open API) ficam para as próximas etapas.

## Funcionalidades da v0.2.0

- **Segurança e normalização de URLs (`urls.py`):** aceita apenas `https`, bloqueia credenciais embutidas, portas explícitas, *path traversal* (`..` e variantes codificadas), caracteres de controle e domínios fora da *allowlist*.
- **Banco SQLite relacional (`storage.py`):** tabelas `products` (`UNIQUE(source, external_id)`) e `price_history` (`FOREIGN KEY`), `PRAGMA foreign_keys = ON`, `PRAGMA user_version = 2`, `Decimal` salvo como `TEXT` e migração automática de bancos da `v0.1.0`.
- **CLI multi-produto (`main.py`):** subcomandos `add`, `list`, `collect`, `history`, `pause` e `resume`, com coleta em lote isolando falhas por produto.
- **Testes offline e lint:** 99 testes com `pytest` e verificação estática com `ruff`.

## Estrutura do Repositório

```text
price-hunter/
├── pyproject.toml
├── .gitignore
├── README.md
├── PROJECT_STATUS.md
├── docs/
│   └── architecture.md
├── src/
│   └── price_hunter/
│       ├── __init__.py
│       ├── models.py
│       ├── urls.py
│       ├── collector.py
│       ├── storage.py
│       └── main.py
└── tests/
    ├── test_collector.py
    ├── test_main.py
    ├── test_storage.py
    └── test_urls.py
