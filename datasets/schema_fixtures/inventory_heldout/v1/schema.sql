CREATE TABLE products (product_id INTEGER PRIMARY KEY, sku TEXT UNIQUE NOT NULL);
CREATE TABLE warehouses (warehouse_id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE stock (product_id INTEGER NOT NULL REFERENCES products(product_id), warehouse_id INTEGER NOT NULL REFERENCES warehouses(warehouse_id), quantity INTEGER NOT NULL, PRIMARY KEY(product_id, warehouse_id));
CREATE TABLE orders (order_id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(product_id), quantity INTEGER NOT NULL);
