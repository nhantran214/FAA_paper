-- DDL generated from the Canon Pack (schema.json); target: PostgreSQL
CREATE TABLE cust (
  customer_id TEXT,
  name TEXT NOT NULL,
  rank TEXT,
  PRIMARY KEY (customer_id)
);
CREATE TABLE item (
  product_id TEXT,
  name TEXT NOT NULL,
  unit_price BIGINT,
  stock_qty INT,
  max_discount NUMERIC,
  PRIMARY KEY (product_id)
);
CREATE TABLE vend (
  supplier_id TEXT,
  name TEXT NOT NULL,
  quality_score INT,
  PRIMARY KEY (supplier_id)
);
CREATE TABLE cases (
  case_id TEXT,
  title TEXT,
  status TEXT,
  PRIMARY KEY (case_id)
);
CREATE TABLE so (
  so_id TEXT,
  customer_id TEXT NOT NULL,
  case_id TEXT NOT NULL,
  status TEXT,
  FOREIGN KEY (customer_id) REFERENCES cust(customer_id),
  FOREIGN KEY (case_id) REFERENCES cases(case_id),
  PRIMARY KEY (so_id)
);
CREATE TABLE soline (
  soline_id TEXT,
  so TEXT NOT NULL,
  product_id TEXT NOT NULL,
  qty INT NOT NULL,
  unit_price BIGINT,
  discount NUMERIC,
  in_stock BOOLEAN NOT NULL,
  FOREIGN KEY (so) REFERENCES so(so_id),
  FOREIGN KEY (product_id) REFERENCES item(product_id),
  PRIMARY KEY (soline_id)
);
CREATE TABLE inv (
  inv_id TEXT,
  customer_id TEXT NOT NULL,
  case_id TEXT,
  amount BIGINT,
  match_result TEXT,
  status TEXT,
  FOREIGN KEY (customer_id) REFERENCES cust(customer_id),
  FOREIGN KEY (case_id) REFERENCES cases(case_id),
  PRIMARY KEY (inv_id)
);
CREATE TABLE po (
  po_id TEXT,
  supplier_id TEXT NOT NULL,
  case_id TEXT NOT NULL,
  qty_ordered INT NOT NULL,
  unit_price BIGINT,
  status TEXT,
  FOREIGN KEY (supplier_id) REFERENCES vend(supplier_id),
  FOREIGN KEY (case_id) REFERENCES cases(case_id),
  PRIMARY KEY (po_id)
);
CREATE TABLE grn (
  grn_id TEXT,
  po TEXT NOT NULL,
  qty_received INT NOT NULL,
  FOREIGN KEY (po) REFERENCES po(po_id),
  PRIMARY KEY (grn_id)
);
CREATE TABLE insp (
  insp_id TEXT,
  grn TEXT NOT NULL,
  result TEXT,
  FOREIGN KEY (grn) REFERENCES grn(grn_id),
  PRIMARY KEY (insp_id)
);
CREATE TABLE ncr (
  ncr_id TEXT,
  insp TEXT NOT NULL,
  defect TEXT,
  severity TEXT,
  FOREIGN KEY (insp) REFERENCES insp(insp_id),
  PRIMARY KEY (ncr_id)
);
CREATE TABLE ship (
  ship_id TEXT,
  po TEXT NOT NULL,
  status TEXT,
  days_late INT,
  FOREIGN KEY (po) REFERENCES po(po_id),
  PRIMARY KEY (ship_id)
);
CREATE TABLE vinv (
  vinv_id TEXT,
  po TEXT NOT NULL,
  case_id TEXT,
  amount BIGINT,
  match_result TEXT,
  status TEXT,
  FOREIGN KEY (po) REFERENCES po(po_id),
  FOREIGN KEY (case_id) REFERENCES cases(case_id),
  PRIMARY KEY (vinv_id)
);
CREATE TABLE pay (
  pay_id TEXT,
  vinv_id TEXT NOT NULL,
  amount BIGINT,
  status TEXT,
  FOREIGN KEY (vinv_id) REFERENCES vinv(vinv_id),
  PRIMARY KEY (pay_id)
);
CREATE TABLE emp (
  employee_id TEXT,
  full_name TEXT NOT NULL,
  department TEXT,
  job_title TEXT,
  salary BIGINT,
  status TEXT,
  PRIMARY KEY (employee_id)
);
CREATE TABLE cand (
  cand_id TEXT,
  position TEXT,
  case_id TEXT,
  offer_amount BIGINT,
  band_max BIGINT,
  status TEXT,
  FOREIGN KEY (case_id) REFERENCES cases(case_id),
  PRIMARY KEY (cand_id)
);
CREATE TABLE att (
  att_id TEXT,
  employee_id TEXT NOT NULL,
  date DATE,
  type TEXT,
  days NUMERIC,
  FOREIGN KEY (employee_id) REFERENCES emp(employee_id),
  PRIMARY KEY (att_id)
);
CREATE TABLE esg (
  esg_id TEXT,
  indicator TEXT,
  period TEXT,
  value NUMERIC,
  status TEXT,
  PRIMARY KEY (esg_id)
);
CREATE TABLE apr (
  apr_id TEXT,
  type TEXT,
  content TEXT,
  case_id TEXT,
  case_ref TEXT,
  created_by TEXT,
  value BIGINT,
  autonomy_level TEXT,
  status TEXT,
  created_at TIMESTAMPTZ,
  FOREIGN KEY (case_id) REFERENCES cases(case_id),
  PRIMARY KEY (apr_id)
);
CREATE TABLE policy (
  threshold_id TEXT,
  subject TEXT,
  value NUMERIC,
  source TEXT,
  version INT,
  PRIMARY KEY (threshold_id, version)
);
CREATE TABLE evt (
  id BIGSERIAL,
  case_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  ref TEXT,
  actor TEXT,
  basis TEXT,
  at TIMESTAMPTZ,
  FOREIGN KEY (case_id) REFERENCES cases(case_id),
  PRIMARY KEY (id)
);
CREATE TABLE kb (
  kb_id TEXT,
  title TEXT,
  source TEXT,
  version INT,
  PRIMARY KEY (kb_id)
);
CREATE TABLE orc (
  orc_id TEXT,
  name TEXT,
  PRIMARY KEY (orc_id)
);
CREATE TABLE de (
  de_id TEXT,
  orc TEXT NOT NULL,
  role_name TEXT,
  FOREIGN KEY (orc) REFERENCES orc(orc_id),
  PRIMARY KEY (de_id)
);
CREATE TABLE app_user (
  user_id TEXT,
  full_name TEXT,
  role TEXT,
  permissions TEXT,
  PRIMARY KEY (user_id)
);
CREATE TABLE de_scope (
  de_id TEXT,
  tools TEXT,
  read_tables TEXT,
  draft_tables TEXT,
  create_apr TEXT,
  kb_domain TEXT,
  autonomy TEXT,
  budget_usd NUMERIC,
  send_email TEXT,
  FOREIGN KEY (de_id) REFERENCES de(de_id),
  PRIMARY KEY (de_id)
);
