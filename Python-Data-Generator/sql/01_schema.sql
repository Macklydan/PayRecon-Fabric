/* SQL Server 2022. Safe to rerun. A new database, so version 0.1 data is left alone. */
IF DB_ID(N'PayReconSourceV3') IS NULL CREATE DATABASE PayReconSourceV3;
GO
USE PayReconSourceV3;
GO
IF OBJECT_ID(N'dbo.customers', N'U') IS NULL
CREATE TABLE dbo.customers (
    customer_id       varchar(20)  NOT NULL PRIMARY KEY,
    first_name        nvarchar(50) NOT NULL,
    last_name         nvarchar(50) NOT NULL,
    email             varchar(100) NOT NULL UNIQUE CHECK (email LIKE '%.test'),
    phone             varchar(30)  NOT NULL,
    customer_type     varchar(10)  NOT NULL CHECK (customer_type IN ('registered','guest')),
    registered_at_utc datetime2(0) NULL,
    customer_status   varchar(10)  NOT NULL
);
GO
IF OBJECT_ID(N'dbo.products', N'U') IS NULL
CREATE TABLE dbo.products (
    product_id         varchar(20)   NOT NULL PRIMARY KEY,
    sku                varchar(20)   NOT NULL UNIQUE,
    product_name       nvarchar(100) NOT NULL,
    category           varchar(30)   NOT NULL,
    brand              nvarchar(50)  NOT NULL,
    description        nvarchar(200) NOT NULL,
    unit_selling_price decimal(18,0) NOT NULL CHECK (unit_selling_price > 0),
    cost_price         decimal(18,0) NOT NULL CHECK (cost_price >= 0),
    product_status     varchar(10)   NOT NULL
);
GO
IF OBJECT_ID(N'dbo.provider_config', N'U') IS NULL
CREATE TABLE dbo.provider_config (
    merchant_id           varchar(20)  NOT NULL,
    provider_id           varchar(20)  NOT NULL,
    channel               varchar(20)  NOT NULL,
    currency              char(3)      NOT NULL CHECK (currency = 'XAF'),
    settlement_delay_days int          NOT NULL CHECK (settlement_delay_days >= 0),
    customer_fee_rate     decimal(9,6) NOT NULL CHECK (customer_fee_rate >= 0 AND customer_fee_rate < 1),
    customer_fee_settlement_treatment varchar(20) NOT NULL
        CHECK (customer_fee_settlement_treatment = 'PAYS_PROVIDER_FEE'),
    PRIMARY KEY (merchant_id, provider_id, channel)
);
GO
IF OBJECT_ID(N'dbo.sales_orders', N'U') IS NULL
CREATE TABLE dbo.sales_orders (
    order_id              varchar(30)  NOT NULL PRIMARY KEY,
    invoice_number        varchar(30)  NOT NULL UNIQUE,
    customer_id           varchar(20)  NULL REFERENCES dbo.customers (customer_id),
    merchant_id           varchar(20)  NOT NULL,
    order_timestamp_utc   datetime2(0) NOT NULL,
    currency              char(3)      NOT NULL CHECK (currency = 'XAF'),
    subtotal_amount       decimal(18,0) NOT NULL,
    discount_total_amount decimal(18,0) NOT NULL CHECK (discount_total_amount >= 0),
    amount_due            decimal(18,0) NOT NULL CHECK (amount_due > 0),
    order_status          varchar(20)  NOT NULL,
    CHECK (amount_due = subtotal_amount - discount_total_amount),
    INDEX ix_orders_customer (customer_id)
);
GO
IF OBJECT_ID(N'dbo.sales_order_items', N'U') IS NULL
CREATE TABLE dbo.sales_order_items (
    order_item_id        varchar(40)   NOT NULL PRIMARY KEY,
    order_id             varchar(30)   NOT NULL REFERENCES dbo.sales_orders (order_id),
    product_id           varchar(20)   NOT NULL REFERENCES dbo.products (product_id),
    sku_snapshot         varchar(20)   NOT NULL,
    description_snapshot nvarchar(100) NOT NULL,
    quantity             int           NOT NULL CHECK (quantity > 0),
    unit_selling_price   decimal(18,0) NOT NULL,
    discount_amount      decimal(18,0) NOT NULL CHECK (discount_amount >= 0),
    line_total           decimal(18,0) NOT NULL CHECK (line_total >= 0),
    CHECK (line_total = quantity * unit_selling_price - discount_amount),
    INDEX ix_items_order (order_id)
);
GO
IF OBJECT_ID(N'dbo.sales_ledger', N'U') IS NULL
CREATE TABLE dbo.sales_ledger (
    sale_id               varchar(30)  NOT NULL PRIMARY KEY,
    merchant_id           varchar(20)  NOT NULL,
    order_id              varchar(30)  NOT NULL UNIQUE REFERENCES dbo.sales_orders (order_id),
    merchant_reference    varchar(30)  NOT NULL UNIQUE,
    provider_id           varchar(20)  NOT NULL,
    channel               varchar(20)  NOT NULL,
    currency              char(3)      NOT NULL CHECK (currency = 'XAF'),
    sale_amount           decimal(18,0) NOT NULL CHECK (sale_amount > 0),
    customer_fee_amount   decimal(18,0) NOT NULL CHECK (customer_fee_amount >= 0),
    customer_total_amount decimal(18,0) NOT NULL,
    sale_timestamp_utc    datetime2(0) NOT NULL,
    source_status         varchar(20)  NOT NULL,
    payment_status        varchar(10)  NOT NULL CHECK (payment_status IN ('successful','pending','failed','reversed')),
    CHECK (customer_total_amount = sale_amount + customer_fee_amount),
    CONSTRAINT uq_ledger_money UNIQUE (sale_id, merchant_reference, currency, sale_amount,
        customer_fee_amount, customer_total_amount),
    FOREIGN KEY (merchant_id, provider_id, channel)
        REFERENCES dbo.provider_config (merchant_id, provider_id, channel),
    INDEX ix_ledger_time (sale_timestamp_utc)
);
GO
IF OBJECT_ID(N'dbo.payment_transactions', N'U') IS NULL
CREATE TABLE dbo.payment_transactions (
    payment_id            varchar(30)  NOT NULL PRIMARY KEY,
    sale_id               varchar(30)  NOT NULL UNIQUE,  -- one payment per sale in this slice
    merchant_reference    varchar(30)  NOT NULL UNIQUE,
    provider_id           varchar(20)  NOT NULL,
    channel               varchar(20)  NOT NULL,
    currency              char(3)      NOT NULL,
    sale_amount           decimal(18,0) NOT NULL,
    customer_fee_amount   decimal(18,0) NOT NULL,
    customer_total_amount decimal(18,0) NOT NULL,
    initiated_at_utc      datetime2(0) NOT NULL,
    completed_at_utc      datetime2(0) NULL,
    source_status         varchar(20)  NOT NULL,
    payment_status        varchar(10)  NOT NULL CHECK (payment_status IN ('successful','pending','failed','reversed')),
    provider_txn_id       varchar(30)  NULL,
    -- amounts must equal the ledger's
    FOREIGN KEY (sale_id, merchant_reference, currency, sale_amount, customer_fee_amount, customer_total_amount)
        REFERENCES dbo.sales_ledger (sale_id, merchant_reference, currency, sale_amount,
        customer_fee_amount, customer_total_amount),
    INDEX ix_payment_provider_txn (provider_txn_id)
);
GO
