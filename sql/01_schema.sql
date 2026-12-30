/* SQL Server 2022. Safe to run more than once. Synthetic data only. */
IF DB_ID(N'PayReconSource') IS NULL CREATE DATABASE PayReconSource;
GO
USE PayReconSource;
GO
IF OBJECT_ID(N'dbo.provider_config', N'U') IS NULL
CREATE TABLE dbo.provider_config (
    merchant_id           varchar(20)  NOT NULL,
    provider_id           varchar(20)  NOT NULL,
    currency              char(3)      NOT NULL CHECK (currency = 'XAF'),
    fee_rate              decimal(9,6) NOT NULL CHECK (fee_rate >= 0 AND fee_rate < 1),
    settlement_delay_days int          NOT NULL CHECK (settlement_delay_days >= 0),
    CONSTRAINT pk_provider_config PRIMARY KEY (merchant_id, provider_id)
);
GO
IF OBJECT_ID(N'dbo.sales_ledger', N'U') IS NULL
CREATE TABLE dbo.sales_ledger (
    sale_id            varchar(30)   NOT NULL CONSTRAINT pk_sales_ledger PRIMARY KEY,
    merchant_id        varchar(20)   NOT NULL,
    provider_id        varchar(20)   NOT NULL,
    merchant_reference varchar(30)   NOT NULL,
    currency           char(3)       NOT NULL CHECK (currency = 'XAF'),
    sale_timestamp_utc datetime2(0)  NOT NULL,
    gross_amount       decimal(18,0) NOT NULL CHECK (gross_amount > 0),
    payment_status     varchar(10)   NOT NULL
        CHECK (payment_status IN ('successful', 'pending', 'failed', 'reversed')),
    CONSTRAINT uq_sales_reference UNIQUE (provider_id, merchant_reference),
    CONSTRAINT fk_sales_config FOREIGN KEY (merchant_id, provider_id)
        REFERENCES dbo.provider_config (merchant_id, provider_id)
);
GO
