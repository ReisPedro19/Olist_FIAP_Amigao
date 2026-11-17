-- Dataset Olist minúsculo e 100% sintético, para testes de SQL.
-- Mesmos nomes de tabelas e colunas do Database_Olist; nenhum dado real.
CREATE TABLE olist_customers_dataset (
    customer_id VARCHAR, customer_unique_id VARCHAR,
    customer_zip_code_prefix VARCHAR, customer_city VARCHAR, customer_state VARCHAR
);
CREATE TABLE olist_sellers_dataset (
    seller_id VARCHAR, seller_zip_code_prefix VARCHAR, seller_city VARCHAR, seller_state VARCHAR
);
CREATE TABLE olist_products_dataset (
    product_id VARCHAR, product_category_name VARCHAR, product_weight_g INTEGER,
    product_length_cm INTEGER, product_height_cm INTEGER, product_width_cm INTEGER
);
CREATE TABLE olist_orders_dataset (
    order_id VARCHAR, customer_id VARCHAR, order_status VARCHAR,
    order_purchase_timestamp TIMESTAMP, order_delivered_customer_date TIMESTAMP,
    order_estimated_delivery_date TIMESTAMP
);
CREATE TABLE olist_order_items_dataset (
    order_id VARCHAR, order_item_id INTEGER, product_id VARCHAR, seller_id VARCHAR,
    price DECIMAL(10, 2), freight_value DECIMAL(10, 2)
);

INSERT INTO olist_customers_dataset VALUES
    ('c1', 'u1', '01000', 'cidade_a', 'SP'),
    ('c2', 'u2', '20000', 'cidade_b', 'RJ'),
    ('c3', 'u3', '30000', 'cidade_c', 'MG');
INSERT INTO olist_sellers_dataset VALUES
    ('s1', '01100', 'cidade_a', 'SP'),
    ('s2', '80000', 'cidade_d', 'PR');
INSERT INTO olist_products_dataset VALUES
    ('p1', 'categoria_x', 500, 20, 10, 15),
    ('p2', 'categoria_x', 1200, 30, 20, 25),
    ('p3', 'categoria_y', 300, 10, 5, 10);
INSERT INTO olist_orders_dataset VALUES
    ('o1', 'c1', 'delivered', '2018-06-01 10:00:00', '2018-06-08 15:00:00', '2018-06-12 00:00:00'),
    ('o2', 'c2', 'delivered', '2018-07-15 09:30:00', '2018-07-30 11:00:00', '2018-07-25 00:00:00'),
    ('o3', 'c3', 'canceled',  '2018-08-29 08:00:00', NULL, '2018-09-10 00:00:00');
INSERT INTO olist_order_items_dataset VALUES
    ('o1', 1, 'p1', 's1', 10.50, 2.00),
    ('o2', 1, 'p2', 's2', 20.25, 5.00),
    ('o2', 2, 'p3', 's2', 7.00, 3.50),
    ('o3', 1, 'p1', 's1', 11.00, 2.00);
