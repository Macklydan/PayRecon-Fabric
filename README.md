# PayRecon Fabric
### Multi-Channel Payment Reconciliation & Financial Data Operations Platform

**Turning fragmented payment records into accurate, traceable financial information.**

---

## 1. Overview

PayRecon Fabric is a financial data engineering project designed to demonstrate how businesses can monitor, reconcile and account for payments received through multiple payment channels.

Businesses often receive payments through mobile money providers, banks and card processors. Each provider maintains its own transaction records, settlement schedules and fee structures. As a result, the amount a business expects to receive may differ from the amount that actually reaches its bank account.

PayRecon addresses this challenge by bringing these records together, comparing them, identifying discrepancies and producing reliable financial information.

The project uses **Microsoft Fabric** as its primary data platform, supported by Python and SQL Server.

> **Project status:** Initial development – first implementation milestone underway.

## 2. The Business Problem

Consider a business that processes hundreds of customer payments every day.

Its records might show:
- Customers successfully paid for their purchases.
- A payment provider processed those transactions.
- The provider combined multiple transactions into a settlement.
- The bank received a transfer from the provider.

However, the final bank credit may be lower than expected. Some payments may be delayed, duplicated, reversed or subject to provider fees.

Without a reliable reconciliation process, finance teams may struggle to determine:

- Whether all expected payments were received.
- Whether provider fees were correctly deducted.
- Which settlements are outstanding.
- Why financial records do not agree.
- Whether discrepancies have been investigated and resolved.

PayRecon aims to make these differences visible, explainable and traceable.

## 3. Project Objectives

The platform is designed to demonstrate how financial data can be:

1. **Collected:** Bring together records from different payment sources.
2. **Standardised:** Convert inconsistent records into a consistent structure.
3. **Validated:** Identify missing, invalid or duplicated information.
4. **Reconciled:** Compare expected payments against provider settlements and bank credits.
5. **Investigated:** Identify and classify financial discrepancies.
6. **Reported:** Produce meaningful financial summaries and operational insights.
7. **Audited:** Preserve the history behind reconciliation decisions.

## 4. How It Works

The intended processing journey is:

**Merchant Sales → Payment Provider → Settlement Batch → Bank Credit → Reconciliation**

Each stage contributes information needed to establish whether the expected money was actually received.

The platform follows a Medallion Architecture:

| Layer | Purpose |
|---|---|
| Bronze | Preserve incoming source records in their original form. |
| Silver | Clean, standardise and validate the records. |
| Gold | Produce trusted reconciliation results and financial reporting datasets. |

Microsoft Fabric provides the environment for processing and managing these data products.

## 5. Initial Project Scope

Development begins with a deliberately small end-to-end implementation.

The first version focuses on:

- One fictional merchant.
- One simulated mobile money provider.
- One currency: XAF.
- A merchant sales ledger.
- Provider transaction records.
- Settlement batches.
- Bank statement records.

The initial scenarios include:

- Successful payment reconciliation.
- Legitimate provider fee deductions.
- Missing settlements.
- Duplicate records and repeated file processing.
- Short settlement payouts.
- Payments that are still awaiting their expected settlement date.

The platform will expand to additional providers, payment channels and more advanced financial scenarios after the first implementation has been validated.

All generated financial and customer data will be synthetic.

## 6. Technology Stack

| Technology | Purpose |
|---|---|
| Microsoft Fabric | Primary data engineering and analytics platform. |
| OneLake | Centralised data storage. |
| Fabric Lakehouse | Data storage and processing across the Medallion layers. |
| Fabric Data Factory | Data ingestion and orchestration. |
| PySpark | Large-scale data transformation and processing. |
| Python | Synthetic data generation and supporting logic. |
| SQL Server 2022 | Simulated merchant source database. |
| SQL | Data querying and validation. |
| Power BI | Financial reporting and visualisation. |
| Git & GitHub | Version control and project documentation. |
| Pytest | Automated testing. |

## 7. Financial Accuracy and Data Integrity

Financial reconciliation requires more than comparing two amounts.

PayRecon is being designed around several important principles:

- **Traceability:** Every reconciliation result should be linked to its underlying source records.
- **Accuracy:** Financial calculations must follow documented rules.
- **Idempotency:** Reprocessing the same data must not create duplicate financial outcomes.
- **Transparency:** Discrepancies must be explained rather than silently ignored.
- **Historical integrity:** Previous reconciliation decisions must remain traceable.
- **Controlled processing:** Ambiguous transactions must not be forced into successful matches.

The project will also use independently calculated test cases to verify the financial logic.

## 8. Development Roadmap

The project will be developed incrementally:

| Phase | Focus |
|---|---|
| 1 | Business requirements and financial rules |
| 2 | Source systems and data modelling |
| 3 | Synthetic data generation |
| 4 | Microsoft Fabric foundation |
| 5 | Data ingestion |
| 6 | Data cleaning and standardisation |
| 7 | Reconciliation engine |
| 8 | Gold data products and reporting model |
| 9 | Financial close and controls |
| 10 | Power BI reporting |
| 11 | Testing and optimisation |
| 12 | Deployment and portfolio documentation |

Each stage will be reviewed and validated before the project expands into the next.

## 9. Repository Structure

The repository will progressively contain:

```text
payrecon-fabric/
├── docs/          # Project specifications and documentation
├── generator/     # Synthetic financial data generator
├── sql/           # SQL Server scripts and queries
├── data/          # Safe sample and generated datasets
├── fabric/        # Fabric notebooks and pipelines
├── powerbi/       # Reporting assets
├── tests/         # Automated tests
├── README.md
└── .gitignore
```

## 10. Project Goals

The ultimate goal is to deliver a working, documented and testable financial data platform that demonstrates practical data engineering capabilities.

The completed project should demonstrate:

- End-to-end data engineering.
- Relational database integration.
- Batch data ingestion and transformation.
- Financial reconciliation logic.
- Data quality and validation.
- Reliable processing and error handling.
- Auditability and historical traceability.
- Analytical data modelling and business reporting.

## 11. Important Notice

PayRecon Fabric is an independent portfolio and learning project.

It uses fictional business scenarios and synthetic financial data. It is not a production banking system, payment processor or financial service.

The project is intended to demonstrate data engineering concepts and financial data operations through a realistic, carefully tested implementation.

---

**Built with Microsoft Fabric, Python, SQL Server and Power BI.**
